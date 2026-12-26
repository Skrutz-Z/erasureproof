"""Local simulated stores. Each one owns its table and its own way of forgetting."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from erasureproof.connectors.base import (
    ApplyContext,
    ApplyResult,
    ResurrectionBlockedError,
    StoreConnector,
    StoredItem,
)
from erasureproof.crypto.keyring import HOLD_KEY_ID, KeyRing
from erasureproof.domain.models import Action, Record, StoreType
from erasureproof.semantics.embedding import embed
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog


class LocalConnector(StoreConnector):
    def __init__(self, db: Database) -> None:
        self.db = db
        self.catalog = Catalog(db)
        self.keyring = KeyRing(db)

    @property
    def table(self) -> str:
        return f"store_{self.store.value}"

    # reads ----------------------------------------------------------------------------
    def _item(self, row: Any) -> StoredItem:
        text, state = row["body"], row["state"]
        if row["cipher"] is not None and state != "sealed":
            text = self.keyring.decrypt(row["key_id"], row["record_id"], row["cipher"])
            if text is None:
                state = "unreadable"
        return StoredItem(
            record_id=row["record_id"],
            user_id=row["user_id"],
            store=self.store,
            state=state,
            text=text,
            meta=json.loads(row["meta"]),
            key_id=row["key_id"],
        )

    def items(self, user_id: str | None = None) -> list[StoredItem]:
        where, params = ("WHERE user_id=?", (user_id,)) if user_id else ("", ())
        rows = self.db.all(f"SELECT * FROM {self.table} {where} ORDER BY rowid", params)
        return [self._item(r) for r in rows]

    def get(self, record_id: str) -> StoredItem | None:
        row = self.db.one(f"SELECT * FROM {self.table} WHERE record_id=?", (record_id,))
        return self._item(row) if row else None

    # writes ---------------------------------------------------------------------------
    def put(
        self,
        record_id: str,
        user_id: str,
        text: str,
        *,
        meta: dict[str, Any] | None = None,
        key_id: str | None = None,
        keyring: KeyRing | None = None,
    ) -> None:
        if self.catalog.is_tombstoned(record_id):
            raise ResurrectionBlockedError(record_id)
        ring = keyring or self.keyring
        cipher = ring.encrypt(key_id, record_id, text) if key_id else None
        self.db.execute(
            f"INSERT OR REPLACE INTO {self.table} VALUES (?,?,?,?,?,'live',?)",
            (record_id, user_id, None if key_id else text, cipher, key_id, json.dumps(meta or {})),
        )

    def raw_delete(self, record_id: str) -> bool:
        return self.db.execute(f"DELETE FROM {self.table} WHERE record_id=?", (record_id,)) > 0

    def apply(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        if action is Action.LEGAL_HOLD:
            return self._seal(record, ctx)
        if action is Action.CRYPTO_SHRED:
            return self._shred(record, ctx)
        if action not in self.actions:
            raise ValueError(f"{self.store} does not support {action}")
        result = self._perform(action, record, ctx)
        if action not in (Action.REGENERATE_SUMMARY, Action.REINDEX_VECTOR, Action.RETAIN_SHARED):
            ctx.catalog.add_tombstone(record.record_id, record.user_id, ctx.request_id)
        return result

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        gone = self.raw_delete(record.record_id)
        return ApplyResult(gone, "Row deleted" if gone else "Already gone")

    def _shred(self, record: Record, ctx: ApplyContext) -> ApplyResult:
        if not record.key_id:
            raise ValueError(f"{record.record_id} is not encrypted, so it cannot be shredded")
        destroyed = ctx.keyring.destroy(record.key_id)
        ctx.catalog.add_tombstone(record.record_id, record.user_id, ctx.request_id)
        item = self.get(record.record_id)
        if item is not None and item.text is not None:
            raise RuntimeError(f"{record.record_id} still decrypts after its key was destroyed")
        if destroyed:
            return ApplyResult(True, f"Key {record.key_id} destroyed; ciphertext no longer opens")
        return ApplyResult(False, "Key already destroyed; confirmed ciphertext does not open")

    def _seal(self, record: Record, ctx: ApplyContext) -> ApplyResult:
        """Move a held record out of reach without destroying it.

        It is re-encrypted under the hold vault's key, so shredding the person's own key
        later cannot destroy evidence the company is obliged to keep.
        """
        item = self.get(record.record_id)
        if item is None:
            raise RuntimeError(f"Held record {record.record_id} is missing")
        if item.state == "sealed":
            return ApplyResult(False, "Already sealed in the hold vault")
        if item.text is None:
            raise RuntimeError(f"Held record {record.record_id} cannot be read, so not sealed")
        ctx.keyring.ensure(HOLD_KEY_ID, "legal", "hold")
        cipher = ctx.keyring.encrypt(HOLD_KEY_ID, record.record_id, item.text)
        self.db.execute(
            f"UPDATE {self.table} SET body=NULL, cipher=?, key_id=?, state='sealed' "
            "WHERE record_id=?",
            (cipher, HOLD_KEY_ID, record.record_id),
        )
        return ApplyResult(True, "Sealed in the hold vault; not deleted, not readable by the agent")


class ConversationConnector(LocalConnector):
    store = StoreType.CONVERSATION
    title = "Conversation history"
    purpose = "What the person actually typed."
    real_systems = ("PostgreSQL", "DynamoDB")
    agent_readable = True
    actions = (Action.HARD_DELETE,)


class MemoryConnector(LocalConnector):
    store = StoreType.MEMORY
    title = "Long-term memory"
    purpose = "Facts the assistant extracted and kept."
    real_systems = ("Agent memory service", "Redis")
    agent_readable = True
    actions = (Action.HARD_DELETE,)


class ProfileConnector(LocalConnector):
    store = StoreType.PROFILE
    title = "User profile"
    purpose = "Structured fields filled in from conversations."
    real_systems = ("Customer data platform", "Salesforce")
    agent_readable = True
    actions = (Action.TOMBSTONE,)

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        # Keep an empty, marked field: an upstream sync that saw no field would refill it.
        changed = self.db.execute(
            f"UPDATE {self.table} SET body=NULL, meta='{{}}', state='tombstoned' "
            "WHERE record_id=? AND state!='tombstoned'",
            (record.record_id,),
        )
        return ApplyResult(
            changed > 0, "Value cleared and field tombstoned" if changed else "Already tombstoned"
        )


class SummaryConnector(LocalConnector):
    store = StoreType.SUMMARY
    title = "Conversation summaries"
    purpose = "Rolling digests that blend many statements together."
    real_systems = ("PostgreSQL", "Object storage")
    agent_readable = True
    actions = (Action.REGENERATE_SUMMARY, Action.HARD_DELETE)

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        if action is Action.HARD_DELETE:
            return super()._perform(action, record, ctx)
        # Rebuild from surviving sources instead of editing the old text, so nothing that
        # was blended in can be left behind.
        conversations = ConversationConnector(self.db)
        gists = []
        for parent_id in record.parent_ids:
            source = conversations.get(parent_id)
            if source and source.state == "live" and parent_id not in ctx.erased_sources:
                gists.append(source.meta["gist"])
        rebuilt = " ".join(gists)
        current = self.get(record.record_id)
        if not rebuilt:
            gone = self.raw_delete(record.record_id)
            return ApplyResult(gone, "No sources left; summary removed")
        if current and current.text == rebuilt:
            return ApplyResult(False, "Already rebuilt from surviving sources")
        self.put(record.record_id, record.user_id, rebuilt)
        return ApplyResult(True, f"Rebuilt from {len(gists)} surviving statements")


class DocumentConnector(LocalConnector):
    store = StoreType.DOCUMENT
    title = "Document chunks"
    purpose = "Passages cut from files for retrieval."
    real_systems = ("S3", "Elasticsearch")
    agent_readable = True
    actions = (Action.HARD_DELETE,)


class VectorConnector(LocalConnector):
    """Rows (id + payload) and the search index are separate, as in a real vector database.

    An ordinary delete drops the row but leaves the vector in the index until the next
    compaction, and that vector alone can confirm what the text said.
    """

    store = StoreType.VECTOR
    title = "Vector index"
    purpose = "Embeddings, with a copy of the text beside each one."
    real_systems = ("Pinecone", "pgvector", "Weaviate")
    agent_readable = True
    actions = (Action.VECTOR_DELETE, Action.REINDEX_VECTOR)

    def put(
        self,
        record_id: str,
        user_id: str,
        text: str,
        *,
        meta: dict[str, Any] | None = None,
        key_id: str | None = None,
        keyring: KeyRing | None = None,
    ) -> None:
        super().put(record_id, user_id, text, meta=meta)
        self.db.execute(
            "INSERT OR REPLACE INTO vector_index VALUES (?,?,?,1)",
            (record_id, user_id, embed(text).tobytes()),
        )

    def raw_delete(self, record_id: str) -> bool:
        self.db.execute("UPDATE vector_index SET live=0 WHERE record_id=?", (record_id,))
        return super().raw_delete(record_id)

    def items(self, user_id: str | None = None) -> list[StoredItem]:
        rows = {i.record_id: i for i in super().items(user_id)}
        where, params = ("WHERE user_id=?", (user_id,)) if user_id else ("", ())
        out = []
        for entry in self.db.all(f"SELECT * FROM vector_index {where} ORDER BY rowid", params):
            item = rows.pop(entry["record_id"], None) or StoredItem(
                entry["record_id"], entry["user_id"], self.store, "ghost"
            )
            item.vector = np.frombuffer(entry["vec"], dtype=np.float32)
            out.append(item)
        return out + list(rows.values())

    def get(self, record_id: str) -> StoredItem | None:
        item = super().get(record_id)
        entry = self.db.one("SELECT * FROM vector_index WHERE record_id=?", (record_id,))
        if entry is None:
            return item
        item = item or StoredItem(record_id, entry["user_id"], self.store, "ghost")
        item.vector = np.frombuffer(entry["vec"], dtype=np.float32)
        return item

    def _purge(self, record_id: str) -> bool:
        row = self.raw_delete(record_id)
        entry = self.db.execute("DELETE FROM vector_index WHERE record_id=?", (record_id,)) > 0
        if self.get(record_id) is not None:
            raise RuntimeError(f"{record_id} is still in the vector index after compaction")
        return row or entry

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        if action is Action.VECTOR_DELETE:
            gone = self._purge(record.record_id)
            return ApplyResult(
                gone, "Row deleted, index compacted, absence confirmed" if gone else "Already gone"
            )
        parent = SummaryConnector(self.db).get(record.parent_ids[0])
        if parent is None or parent.text is None:
            return ApplyResult(self._purge(record.record_id), "Parent summary gone; vector removed")
        current = self.get(record.record_id)
        if current and current.text == parent.text:
            return ApplyResult(False, "Already embedded from the rebuilt summary")
        self._purge(record.record_id)
        self.put(record.record_id, record.user_id, parent.text)
        return ApplyResult(True, "Re-embedded from the rebuilt summary")


class GraphConnector(LocalConnector):
    store = StoreType.GRAPH
    title = "Knowledge graph"
    purpose = "People, places and things, and how they connect."
    real_systems = ("Neo4j", "Amazon Neptune")
    agent_readable = True
    actions = (Action.GRAPH_REMOVE, Action.RETAIN_SHARED)

    def edges_touching(self, node_id: str) -> list[str]:
        return [
            i.record_id
            for i in self.items()
            if i.meta.get("type") == "edge" and node_id in (i.meta["src"], i.meta["dst"])
        ]

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        if action is Action.RETAIN_SHARED:
            return ApplyResult(False, "Kept: another statement still refers to this node")
        item = self.get(record.record_id)
        if item and item.meta.get("type") == "node" and self.edges_touching(record.record_id):
            raise RuntimeError(f"{record.record_id} still has relationships attached")
        gone = self.raw_delete(record.record_id)
        return ApplyResult(gone, f"{record.kind.capitalize()} removed" if gone else "Already gone")


class CacheConnector(LocalConnector):
    store = StoreType.CACHE
    title = "Response cache"
    purpose = "Saved answers, replayed without calling the model."
    real_systems = ("Redis", "Cloudflare KV")
    agent_readable = True
    actions = (Action.CACHE_PURGE,)


class LogConnector(LocalConnector):
    store = StoreType.LOG
    title = "Logs and traces"
    purpose = "Prompts and tool calls kept for debugging."
    real_systems = ("Datadog", "OpenTelemetry", "Splunk")
    actions = (Action.REDACT_LOG, Action.CRYPTO_SHRED, Action.LEGAL_HOLD)

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        changed = self.db.execute(
            f"UPDATE {self.table} SET body='[erased]', state='redacted' "
            "WHERE record_id=? AND state='live'",
            (record.record_id,),
        )
        return ApplyResult(
            changed > 0, "Message body redacted; log line kept" if changed else "Already redacted"
        )


class AnalyticsConnector(LocalConnector):
    store = StoreType.ANALYTICS
    title = "Analytics exports"
    purpose = "Rows shipped to the warehouse and to marketing."
    real_systems = ("Snowflake", "BigQuery")
    actions = (Action.SUPPRESS_EXPORT, Action.LEGAL_HOLD)

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        gone = self.raw_delete(record.record_id)
        for source_id in ctx.erased_sources:
            ctx.catalog.suppress(source_id, record.user_id)
        return ApplyResult(
            gone,
            "Row removed and source suppressed from future exports" if gone else "Already gone",
        )

    def next_export(self, user_id: str) -> list[StoredItem]:
        """What tonight's export job would produce, honouring the suppression list."""
        suppressed = self.catalog.suppressed_sources()
        return [
            StoredItem(f"next_export:{i.record_id}", user_id, self.store, "live", i.text)
            for i in ProfileConnector(self.db).items(user_id)
            if i.text and i.meta.get("source_id") not in suppressed
        ]


class EvalConnector(LocalConnector):
    store = StoreType.EVAL
    title = "Evaluation datasets"
    purpose = "Real exchanges saved as test cases for the next model."
    real_systems = ("Git", "Evaluation platform")
    actions = (Action.REMOVE_EVAL, Action.LEGAL_HOLD)


class BackupConnector(LocalConnector):
    store = StoreType.BACKUP
    title = "Backups and snapshots"
    purpose = "Immutable copies that a restore would bring back."
    real_systems = ("S3 Object Lock", "Snapshots")
    actions = (Action.CRYPTO_SHRED, Action.RESTORE_TOMBSTONE, Action.LEGAL_HOLD)

    def _perform(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        # Immutable media: the bytes stay until the snapshot expires. Every record inside
        # goes on the tombstone ledger, which the restore path consults.
        item = self.get(record.record_id)
        if item is None or item.text is None:
            return ApplyResult(False, "Snapshot entry is no longer readable")
        before = ctx.catalog.is_tombstoned(record.record_id)
        for entry in json.loads(item.text):
            ctx.catalog.add_tombstone(entry["record_id"], record.user_id, ctx.request_id)
        return ApplyResult(
            not before,
            "Restore block already recorded" if before else "Restore block recorded on the ledger",
        )

    def restore(self, target: Database, user_id: str) -> tuple[int, int]:
        """Restore a person's snapshots into `target`. Returns (written, blocked)."""
        stores: dict[str, LocalConnector] = {
            StoreType.CONVERSATION: ConversationConnector(target),
            StoreType.MEMORY: MemoryConnector(target),
        }
        written = blocked = 0
        for item in self.items(user_id):
            if item.text is None:
                blocked += 1
                continue
            for entry in json.loads(item.text):
                try:
                    stores[entry["store"]].put(
                        entry["record_id"], user_id, entry["text"], meta=entry["meta"]
                    )
                    written += 1
                except ResurrectionBlockedError:
                    blocked += 1
        return written, blocked
