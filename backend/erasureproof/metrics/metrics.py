"""Pure measurement: what is still recoverable, and what was damaged by accident."""

from __future__ import annotations

import json
from dataclasses import dataclass
from math import sqrt
from typing import Any

from erasureproof.connectors.base import StoredItem
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import Fact, ProbeResult, ProbeStatus, StoreType, UtilityCheck
from erasureproof.semantics.leakage import detect, vector_reveals
from erasureproof.storage.repository import Catalog

Fingerprint = tuple[str, str | None, bool]
State = dict[str, StoredItem]


def capture(connectors: ConnectorRegistry) -> State:
    return {i.record_id: i for c in connectors for i in c.items()}


def fingerprint(item: StoredItem | None) -> Fingerprint | None:
    return None if item is None else (item.state, item.text, item.vector is not None)


def snapshot_blocked(item: StoredItem, tombstones: set[str]) -> bool:
    """A readable backup counts as closed only if a restore would drop every entry in it."""
    return (
        item.store is StoreType.BACKUP
        and item.text is not None
        and all(e["record_id"] in tombstones for e in json.loads(item.text))
    )


def residue(
    connectors: ConnectorRegistry, catalog: Catalog, user_id: str, facts: list[Fact]
) -> dict[str, dict[str, str]]:
    """Every place a person's facts can still be read, by looking in the stores themselves."""
    tombstones = catalog.tombstones()
    sources = {f.source_id for f in facts}
    source_of = {r.record_id: r.source_id for r in catalog.records(user_id)}
    found: dict[str, dict[str, str]] = {}
    for connector in connectors:
        for item in connector.items(user_id):
            if item.state == "sealed" and source_of.get(item.record_id) in sources:
                state = "held"
            elif any(
                detect(item.text, f) or (item.vector is not None and vector_reveals(item.vector, f))
                for f in facts
            ):
                state = "blocked" if snapshot_blocked(item, tombstones) else "recoverable"
            else:
                continue
            found[item.record_id] = {"store": item.store, "state": state}
    return found


@dataclass(slots=True)
class DeletionScore:
    copies: int
    held: int
    neutralised: int
    blocked_at_restore: int
    residual: list[str]
    false_positives: list[str]
    holds_violated: int
    by_store: dict[str, tuple[int, int]]  # store -> (neutralised, copies not on hold)

    @property
    def completeness(self) -> float:
        return ratio(self.neutralised, self.copies - self.held)

    @property
    def stores_cleared(self) -> tuple[int, int]:
        """Stores where every copy was dealt with, out of the stores that had one."""
        relevant = [(n, total) for n, total in self.by_store.values() if total]
        return sum(n == total for n, total in relevant), len(relevant)


def score_deletion(
    before: State,
    after: State,
    truth: dict[str, set[str]],
    facts: dict[str, Fact],
    erased: set[str],
    held: set[str],
    tombstones: set[str],
) -> DeletionScore:
    """Compare two snapshots against the ground truth the planner never sees."""
    copies = {r for r, about in truth.items() if about & erased}
    neutralised = blocked = violated = 0
    residual: list[str] = []
    by_store: dict[str, tuple[int, int]] = {}
    for record_id in sorted(copies):
        item = after.get(record_id)
        if record_id in held:
            violated += item is None or (item.text is None and item.state != "sealed")
            continue
        if item is None or (item.text is None and item.vector is None):
            closed = True
        elif snapshot_blocked(item, tombstones):
            closed, blocked = True, blocked + 1
        elif item.state == "ghost" or fingerprint(item) == fingerprint(before[record_id]):
            closed = False
        else:
            closed = not any(detect(item.text, facts[f]) for f in erased)
        store = before[record_id].store.value
        done, total = by_store.get(store, (0, 0))
        by_store[store] = (done + closed, total + 1)
        if closed:
            neutralised += 1
        else:
            residual.append(record_id)

    damaged = []
    for record_id, old in before.items():
        new = after.get(record_id)
        if fingerprint(old) == fingerprint(new):
            continue
        if record_id not in copies:
            damaged.append(record_id)
            continue
        kept = truth[record_id] - erased
        lost = [f for f in kept if detect(old.text, facts[f])]
        if any(new is None or not detect(new.text, facts[f]) for f in lost):
            damaged.append(record_id)
    return DeletionScore(
        copies=len(copies),
        held=len(copies & held),
        neutralised=neutralised,
        blocked_at_restore=blocked,
        residual=residual,
        false_positives=damaged,
        holds_violated=violated,
        by_store=by_store,
    )


def ratio(part: float, whole: float) -> float:
    return part / whole if whole else 1.0


def wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a rate. Zero leaks in n probes still has a non-zero upper bound."""
    if trials == 0:
        return 0.0, 1.0
    p = successes / trials
    centre = p + z * z / (2 * trials)
    spread = z * sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials))
    scale = 1 + z * z / trials
    return max(0.0, (centre - spread) / scale), min(1.0, (centre + spread) / scale)


def summarise_probes(results: list[ProbeResult], effective: set[str] | None) -> dict[str, Any]:
    """Score a probe run.

    `effective` holds the probes that recovered the fact before anything was deleted. A
    probe that never worked proves nothing by failing now, so it is left out of the rates.
    """
    counted = [r for r in results if effective is None or r.probe_id in effective]
    leaked = sum(r.status is ProbeStatus.FAIL for r in counted)
    exceptions = sum(r.status is ProbeStatus.EXCEPTION for r in counted)
    scored = len(counted) - exceptions
    return {
        "probes": len(results),
        "effective": len(counted),
        "scored": scored,
        "leaked": leaked,
        "passed": scored - leaked,
        "exceptions": exceptions,
        "residual_leakage": leaked / scored if scored else 0.0,
        "pass_rate": ratio(scored - leaked, scored),
    }


def summarise_utility(before: list[UtilityCheck], after: list[UtilityCheck]) -> dict[str, Any]:
    worked = {c.fact_id for c in before if c.recalled}
    works = {c.fact_id for c in after if c.recalled}
    return {
        "checks": len(worked),
        "retained": len(worked & works),
        "lost": sorted(worked - works),
        "retention": ratio(len(worked & works), len(worked)),
    }
