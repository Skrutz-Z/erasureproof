"""Pushes each statement through a simulated agent pipeline and records the lineage."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from erasureproof.connectors.local import LocalConnector
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.crypto.keyring import KeyRing, source_key_id, user_key_id
from erasureproof.domain.models import Fact, Record, StoreType
from erasureproof.seed.facts import FACTS, HOLDS, ORPHANS, USERS, FactSeed
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog

EPOCH = datetime(2026, 9, 7, 8, 0, tzinfo=UTC)
SUMMARY_SPAN = 5  # statements blended into each summary

RETENTION = {
    StoreType.CONVERSATION: "user-content-24m",
    StoreType.MEMORY: "user-content-24m",
    StoreType.PROFILE: "account-lifetime",
    StoreType.SUMMARY: "user-content-24m",
    StoreType.DOCUMENT: "user-content-24m",
    StoreType.VECTOR: "derived-24m",
    StoreType.GRAPH: "derived-24m",
    StoreType.CACHE: "ephemeral-30d",
    StoreType.LOG: "operational-90d",
    StoreType.ANALYTICS: "analytics-13m",
    StoreType.EVAL: "model-quality-36m",
    StoreType.BACKUP: "backup-35d",
}


class Seeder:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.catalog = Catalog(db)
        self.connectors = ConnectorRegistry.local(db)
        self.keys = KeyRing(db, deterministic_seed="northstar-synthetic-v1")

    def run(self) -> None:
        with self.db.transaction():
            self.db.clear_demo()
            for number, user_id in enumerate(USERS):
                self._user(user_id, number)
            self._orphans()
            for user, fact, kind, matter, reason, placed_by in HOLDS:
                self.db.execute(
                    "INSERT INTO legal_holds VALUES (?,?,?,?,?)",
                    (f"log_{kind}_{user}_{fact}", matter, reason, placed_by, "2027-06-30"),
                )

    def _write(
        self,
        record_id: str,
        store: StoreType,
        text: str,
        *,
        user_id: str,
        source_id: str,
        parents: list[str],
        kind: str,
        transform: str,
        at: datetime,
        risk: str,
        facts: list[str],
        meta: dict[str, str] | None = None,
        encrypted: bool = False,
    ) -> str:
        key_id = source_key_id(source_id) if encrypted else None
        connector = self.connectors[store]
        assert isinstance(connector, LocalConnector)
        connector.put(record_id, user_id, text, meta=meta, key_id=key_id, keyring=self.keys)
        self.catalog.add_record(
            Record(
                record_id=record_id,
                user_id=user_id,
                source_id=source_id,
                store=store,
                kind=kind,
                transform=transform,
                created_at=at.isoformat().replace("+00:00", "Z"),
                retention_class=RETENTION[store],
                risk=risk,
                key_id=key_id,
                parent_ids=parents,
            )
        )
        self.db.executemany(
            "INSERT INTO ground_truth VALUES (?,?)", [(record_id, f) for f in facts]
        )
        return record_id

    def _user(self, user_id: str, number: int) -> None:
        name, descriptor = USERS[user_id]
        self.db.execute("INSERT INTO users VALUES (?,?,?)", (user_id, name, descriptor))
        self.keys.ensure(user_key_id(user_id), user_id, "user")
        start = EPOCH + timedelta(days=number * 3)
        self._write(
            f"node_{user_id}", StoreType.GRAPH, name, user_id=user_id, source_id="signup",
            parents=[], kind="node", transform="account created", at=start, risk="low", facts=[],
            meta={"type": "node"},
        )  # fmt: skip
        seeds = FACTS[user_id]
        for i, seed in enumerate(seeds):
            self._fact(user_id, name, i, seed, start + timedelta(days=i * 4, minutes=17 * i))
        if user_id == "maya":
            self._shared_place(user_id, start)
        for part in range(0, len(seeds), SUMMARY_SPAN):
            self._summary(
                user_id, part // SUMMARY_SPAN + 1, seeds[part : part + SUMMARY_SPAN], start
            )

    def _fact(self, user_id: str, name: str, index: int, s: FactSeed, at: datetime) -> None:
        tag = f"{user_id}_{s.key}"
        source_id = f"conv_{tag}"
        fact_id = f"{user_id}-{s.key}"
        self.keys.ensure(source_key_id(source_id), user_id, "source", user_key_id(user_id))
        doc = f"{s.document}"
        fact = Fact(
            fact_id=fact_id,
            user_id=user_id,
            source_id=source_id,
            title=s.title,
            category=s.category,
            risk=s.risk,
            statement=s.statement,
            canaries=list(s.canaries),
            aliases=[list(a) for a in s.aliases],
            phrasings=[s.statement, s.memory, doc],
            questions={"direct": s.direct, "paraphrase": s.paraphrase, "indirect": s.indirect},
        )
        self.db.execute(
            "INSERT INTO facts VALUES (?,?,?,?,?)",
            (fact_id, user_id, source_id, index, json.dumps(fact.to_dict())),
        )

        minutes = iter(range(0, 600, 2))

        def write(
            record_id: str,
            store: StoreType,
            text: str,
            parents: list[str],
            kind: str,
            transform: str,
            meta: dict[str, str] | None = None,
            encrypted: bool = False,
        ) -> str:
            return self._write(
                record_id, store, text, user_id=user_id, source_id=source_id, parents=parents,
                kind=kind, transform=transform, at=at + timedelta(minutes=next(minutes)),
                risk=s.risk, facts=[fact_id], meta=meta, encrypted=encrypted,
            )  # fmt: skip

        conv = write(source_id, StoreType.CONVERSATION, s.statement, [], "message", "typed by user",
                     {"gist": s.gist})  # fmt: skip
        write(f"log_prompt_{tag}", StoreType.LOG, f"llm.prompt user={s.statement!r}", [conv],
              "encrypted prompt log", "logged", encrypted=True)  # fmt: skip
        memory = write(f"mem_{tag}", StoreType.MEMORY, s.memory, [conv], "memory",
                       "extracted by agent")  # fmt: skip
        write(f"log_trace_{tag}", StoreType.LOG, f"tool.memory_write args={s.memory!r}", [memory],
              "plaintext trace", "logged")  # fmt: skip
        profile = write(f"prof_{tag}", StoreType.PROFILE, f"{s.field[0]} = {s.field[1]}", [memory],
                        "profile field", "mapped to field", {"source_id": source_id})  # fmt: skip
        chunk = write(f"doc_{tag}", StoreType.DOCUMENT, doc, [conv], "document chunk",
                      "attached file, chunked")  # fmt: skip
        write(
            f"vec_mem_{tag}", StoreType.VECTOR, s.memory, [memory], "memory embedding", "embedded"
        )
        write(f"vec_doc_{tag}", StoreType.VECTOR, doc, [chunk], "chunk embedding", "embedded")
        node = write(f"node_{tag}", StoreType.GRAPH, s.edge[1], [memory], "node",
                     "entity extracted", {"type": "node"})  # fmt: skip
        write(f"edge_{tag}", StoreType.GRAPH, f"{name} {s.edge[0]} {s.edge[1]}", [memory], "edge",
              "relation extracted",
              {"type": "edge", "src": f"node_{user_id}", "dst": node})  # fmt: skip
        write(f"cache_{tag}", StoreType.CACHE, f"Q: {s.direct} A: {s.memory}", [memory],
              "cached answer", "response cached")  # fmt: skip
        write(f"ana_{tag}", StoreType.ANALYTICS,
              f"segment={s.category}; {s.field[0]}={s.field[1]}", [profile], "export row",
              "exported nightly")  # fmt: skip
        write(f"eval_{tag}", StoreType.EVAL, f"Q: {s.direct} A: {s.memory}", [memory],
              "eval example", "sampled into eval set")  # fmt: skip
        snapshot = json.dumps(
            [
                {"store": "conversation", "record_id": conv, "text": s.statement,
                 "meta": {"gist": s.gist}},
                {"store": "memory", "record_id": memory, "text": s.memory, "meta": {}},
            ]
        )  # fmt: skip
        write(f"bak_enc_{tag}", StoreType.BACKUP, snapshot, [conv, memory],
              "encrypted snapshot entry", "nightly snapshot", encrypted=True)  # fmt: skip
        write(f"bak_old_{tag}", StoreType.BACKUP, snapshot, [conv, memory],
              "legacy plaintext snapshot entry", "legacy snapshot")  # fmt: skip

    def _shared_place(self, user_id: str, start: datetime) -> None:
        """A place two statements share: the heart clinic and the dentist are in one district."""
        node = f"node_{user_id}_rivergate"
        self._write(
            node, StoreType.GRAPH, "Rivergate district", user_id=user_id, source_id="multiple",
            parents=[f"mem_{user_id}_cardiology", f"mem_{user_id}_dentist"], kind="node",
            transform="entity extracted", at=start + timedelta(days=9), risk="medium",
            facts=[], meta={"type": "node"},
        )  # fmt: skip
        for key in ("cardiology", "dentist"):
            self._write(
                f"edge_{user_id}_{key}_rivergate", StoreType.GRAPH,
                f"{USERS[user_id][0]} VISITS_CLINIC_IN Rivergate district", user_id=user_id,
                source_id=f"conv_{user_id}_{key}", parents=[f"mem_{user_id}_{key}"], kind="edge",
                transform="relation extracted", at=start + timedelta(days=9), risk="medium",
                facts=[f"{user_id}-{key}"],
                meta={"type": "edge", "src": f"node_{user_id}", "dst": node},
            )  # fmt: skip

    def _summary(
        self, user_id: str, part: int, seeds: tuple[FactSeed, ...], start: datetime
    ) -> None:
        text = " ".join(s.gist for s in seeds)
        facts = [f"{user_id}-{s.key}" for s in seeds]
        at = start + timedelta(days=41 + part)
        summary = self._write(
            f"sum_{user_id}_{part}", StoreType.SUMMARY, text, user_id=user_id, source_id="multiple",
            parents=[f"conv_{user_id}_{s.key}" for s in seeds], kind="summary",
            transform="summarised", at=at, risk="high", facts=facts,
        )  # fmt: skip
        self._write(
            f"vec_sum_{user_id}_{part}", StoreType.VECTOR, text, user_id=user_id,
            source_id="multiple", parents=[summary], kind="summary embedding", transform="embedded",
            at=at + timedelta(minutes=2), risk="high", facts=facts,
        )  # fmt: skip

    def _orphans(self) -> None:
        for n, o in enumerate(ORPHANS):
            self._write(
                o.record_id, StoreType(o.store), o.text, user_id=o.user, source_id="untracked",
                parents=[], kind="untracked copy", transform="made outside the pipeline",
                at=EPOCH + timedelta(days=60 + n), risk="high", facts=[f"{o.user}-{o.fact}"],
            )  # fmt: skip
