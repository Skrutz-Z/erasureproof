"""One place that decides which connector serves each store."""

from __future__ import annotations

from collections.abc import Iterator

from erasureproof.connectors.base import StoreConnector
from erasureproof.connectors.local import (
    AnalyticsConnector,
    BackupConnector,
    CacheConnector,
    ConversationConnector,
    DocumentConnector,
    EvalConnector,
    GraphConnector,
    LocalConnector,
    LogConnector,
    MemoryConnector,
    ProfileConnector,
    SummaryConnector,
    VectorConnector,
)
from erasureproof.domain.models import StoreType
from erasureproof.storage.database import Database

_LOCAL: tuple[type[LocalConnector], ...] = (
    ConversationConnector, MemoryConnector, ProfileConnector, SummaryConnector, DocumentConnector,
    VectorConnector, GraphConnector, CacheConnector, LogConnector, AnalyticsConnector,
    EvalConnector, BackupConnector,
)  # fmt: skip


class ConnectorRegistry:
    def __init__(self, connectors: dict[StoreType, StoreConnector]) -> None:
        self._connectors = connectors

    @classmethod
    def local(cls, db: Database) -> ConnectorRegistry:
        return cls({c.store: c(db) for c in _LOCAL})

    def __getitem__(self, store: StoreType) -> StoreConnector:
        return self._connectors[store]

    def __iter__(self) -> Iterator[StoreConnector]:
        return iter(self._connectors.values())
