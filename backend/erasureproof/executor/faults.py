"""Optional fault injection, so retry and failure handling can be watched and tested."""

from __future__ import annotations

from typing import Literal

from erasureproof.connectors.base import TransientStoreError
from erasureproof.domain.models import PlanStep, StoreType

FaultMode = Literal["none", "transient", "outage"]
FLAKY = {StoreType.VECTOR: "index busy, compaction running", StoreType.CACHE: "read timed out"}
OUTAGE_STORE = StoreType.ANALYTICS


class FaultInjector:
    def __init__(self, mode: FaultMode = "none") -> None:
        self.mode = mode
        self._tripped: set[StoreType] = set()

    def check(self, step: PlanStep) -> None:
        if self.mode == "none":
            return
        if step.store in FLAKY and step.store not in self._tripped:
            self._tripped.add(step.store)
            raise TransientStoreError(f"Simulated: {FLAKY[step.store]}")
        if self.mode == "outage" and step.store is OUTAGE_STORE:
            raise TransientStoreError("Simulated: warehouse is offline")
