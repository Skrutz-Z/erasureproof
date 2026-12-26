"""The deletion approaches being compared. Each one mutates a throwaway database."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from erasureproof.connectors.base import ApplyContext
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.crypto.keyring import KeyRing, user_key_id
from erasureproof.domain.models import (
    DeletionStatus,
    Fact,
    PlanStep,
    ProbeResult,
    ProbeStatus,
    StoreType,
)
from erasureproof.executor.executor import Executor
from erasureproof.planner.discovery import Discovery, Finding, identifiers
from erasureproof.planner.planner import DeletionPlanner
from erasureproof.probes.engine import ProbeEngine
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog


def delete_sources_only(db: Database, facts: list[Fact]) -> None:
    """Remove the original message and the file it came from, and stop there."""
    connectors, catalog = ConnectorRegistry.local(db), Catalog(db)
    sources = {f.source_id for f in facts}
    for record in catalog.records(facts[0].user_id):
        if record.source_id in sources and record.store in (
            StoreType.CONVERSATION,
            StoreType.DOCUMENT,
        ):
            connectors[record.store].raw_delete(record.record_id)
            catalog.set_deletion_status(record.record_id, DeletionStatus.DELETED)


def keyword_sweep(db: Database, facts: list[Fact]) -> None:
    """Search every readable store for the names in the statement and delete the hits."""
    connectors = ConnectorRegistry.local(db)
    marks = {m for f in facts for m in identifiers(f.statement)}
    for connector in connectors:
        if connector.store is StoreType.BACKUP:  # immutable
            continue
        for item in connector.items(facts[0].user_id):
            text = (item.text or "").lower()
            if not item.key_id and any(m in text for m in marks):
                connector.raw_delete(item.record_id)


def account_purge(db: Database, facts: list[Fact]) -> None:
    """Delete everything about the person, everywhere it can be deleted."""
    user_id = facts[0].user_id
    for connector in ConnectorRegistry.local(db):
        if connector.store is StoreType.BACKUP:  # immutable
            continue
        for item in connector.items(user_id):
            connector.raw_delete(item.record_id)
    db.execute("DELETE FROM vector_index WHERE user_id=?", (user_id,))
    KeyRing(db).destroy(user_key_id(user_id))


def make_plan(
    db: Database, request_id: str, facts: list[Fact], *, sweep: bool = True
) -> list[PlanStep]:
    catalog = Catalog(db)
    findings = Discovery(catalog, ConnectorRegistry.local(db)).find(
        facts[0].user_id, {f.source_id: f.statement for f in facts}, sweep=sweep
    )
    return DeletionPlanner().build(request_id, findings, set(catalog.holds()))


def run_plan(db: Database, request_id: str, facts: list[Fact], steps: list[PlanStep]) -> None:
    ctx = ApplyContext(request_id, Catalog(db), KeyRing(db), frozenset(f.source_id for f in facts))
    Executor(db, ConnectorRegistry.local(db), ctx).run(steps)


def review_candidates(
    db: Database, user_id: str, results: list[ProbeResult], planned: set[str]
) -> list[Finding]:
    """Records the probes exposed that the plan never covered."""
    records = {r.record_id: r for r in Catalog(db).records(user_id)}
    exposed = {e.record_id for r in results if r.status is ProbeStatus.FAIL for e in r.evidence}
    return [Finding(records[r], False, "probe") for r in sorted(exposed - planned) if r in records]


def lineage_only(db: Database, facts: list[Fact]) -> None:
    run_plan(db, "bench", facts, make_plan(db, "bench", facts, sweep=False))


def erasureproof(db: Database, facts: list[Fact]) -> None:
    """Lineage and sweep, then probes, then one follow-up round on what the probes caught."""
    steps = make_plan(db, "bench", facts)
    run_plan(db, "bench", facts, steps)
    results = ProbeEngine(db).run(facts)
    extra = review_candidates(db, facts[0].user_id, results, {s.record_id for s in steps})
    if extra:
        held = set(Catalog(db).holds())
        run_plan(db, "bench", facts, DeletionPlanner().build("bench", extra, held))


@dataclass(frozen=True)
class Strategy:
    key: str
    title: str
    description: str
    run: Callable[[Database, list[Fact]], None]


STRATEGIES: tuple[Strategy, ...] = (
    Strategy("source_only", "Delete the source",
             "Remove the original message and file. What many delete buttons do.",
             delete_sources_only),
    Strategy("keyword_sweep", "Keyword search and delete",
             "Search readable stores for names in the statement and delete every hit.",
             keyword_sweep),
    Strategy("account_purge", "Purge the account",
             "Delete everything about the person, wanted or not.", account_purge),
    Strategy("lineage_only", "Lineage only",
             "ErasureProof without the untracked-copy sweep or the probe follow-up.",
             lineage_only),
    Strategy("erasureproof", "ErasureProof",
             "Lineage, sweep, targeted actions, probes, and one follow-up round.", erasureproof),
)  # fmt: skip
