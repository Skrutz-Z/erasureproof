"""The connector contract. Real stores plug in by implementing `StoreConnector`."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from erasureproof.crypto.keyring import KeyRing
from erasureproof.domain.models import Action, Record, StoreType
from erasureproof.semantics.embedding import Vector
from erasureproof.storage.repository import Catalog


class TransientStoreError(Exception):
    """The store could not answer right now. Safe to retry."""


class ResurrectionBlockedError(Exception):
    """A write tried to bring back a record that has been erased."""


@dataclass(slots=True)
class StoredItem:
    """What a store holds right now. `text` is None whenever it cannot be read."""

    record_id: str
    user_id: str
    store: StoreType
    state: str  # live | tombstoned | redacted | sealed | unreadable | ghost
    text: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    vector: Vector | None = None
    key_id: str | None = None


@dataclass(slots=True)
class ApplyContext:
    request_id: str
    catalog: Catalog
    keyring: KeyRing
    # Sources being erased by this request. Anything rebuilt must leave these out.
    erased_sources: frozenset[str]


@dataclass(slots=True)
class ApplyResult:
    changed: bool
    detail: str


class StoreConnector(ABC):
    store: StoreType
    title: str
    purpose: str
    real_systems: tuple[str, ...]
    agent_readable: bool = False
    actions: tuple[Action, ...] = ()

    @abstractmethod
    def items(self, user_id: str | None = None) -> list[StoredItem]:
        """Everything currently held, optionally for one user."""

    @abstractmethod
    def get(self, record_id: str) -> StoredItem | None: ...

    @abstractmethod
    def put(
        self,
        record_id: str,
        user_id: str,
        text: str,
        *,
        meta: dict[str, Any] | None = None,
        key_id: str | None = None,
    ) -> None:
        """Write an item. Must raise ResurrectionBlockedError for an erased record."""

    @abstractmethod
    def apply(self, action: Action, record: Record, ctx: ApplyContext) -> ApplyResult:
        """Perform one deletion action. Must be idempotent."""

    @abstractmethod
    def raw_delete(self, record_id: str) -> bool:
        """The store's ordinary delete call, with no lineage, tombstone or index work."""

    def manifest(self) -> dict[str, Any]:
        """Tool-style description, in the shape an MCP server would publish."""
        record_arg = {"record_id": {"type": "string"}}
        prefix = self.store.value
        return {
            "store": self.store,
            "title": self.title,
            "purpose": self.purpose,
            "real_systems": list(self.real_systems),
            "agent_readable": self.agent_readable,
            "tools": [
                {
                    "name": f"{prefix}.items",
                    "description": f"List what {self.title.lower()} holds for a person.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"user_id": {"type": "string"}},
                        "required": ["user_id"],
                    },
                },
                {
                    "name": f"{prefix}.get",
                    "description": "Read one item back, to verify what the store still holds.",
                    "inputSchema": {
                        "type": "object",
                        "properties": record_arg,
                        "required": ["record_id"],
                    },
                },
                {
                    "name": f"{prefix}.apply",
                    "description": "Perform one idempotent deletion action.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": list(self.actions)},
                            **record_arg,
                        },
                        "required": ["action", "record_id"],
                    },
                },
            ],
        }
