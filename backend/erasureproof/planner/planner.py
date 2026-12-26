"""Turns findings into an ordered, dependency-aware plan with one action per record."""

from __future__ import annotations

from erasureproof.domain.models import Action, PlanStep, StoreType
from erasureproof.planner.discovery import Finding

PHASES = (
    "Protect held records",
    "Delete sources and memories",
    "Remove derivatives",
    "Rebuild shared content",
    "Purge caches and exports",
    "Close off backups",
    "Destroy keys",
)

_BY_STORE: dict[StoreType, tuple[Action, str, int]] = {
    StoreType.CONVERSATION: (Action.HARD_DELETE, "The original statement", 1),
    StoreType.MEMORY: (Action.HARD_DELETE, "The agent recalls directly from here", 1),
    StoreType.PROFILE: (Action.TOMBSTONE, "An emptied field stops upstream sync refilling it", 1),
    StoreType.DOCUMENT: (Action.HARD_DELETE, "Passage quotes the statement", 1),
    StoreType.VECTOR: (
        Action.VECTOR_DELETE, "A vector can confirm the text after the text is gone", 2),
    StoreType.GRAPH: (Action.GRAPH_REMOVE, "The link itself discloses the statement", 2),
    StoreType.SUMMARY: (Action.HARD_DELETE, "Nothing else is blended into this summary", 2),
    StoreType.LOG: (Action.REDACT_LOG, "Keep the log line for operations, drop its content", 2),
    StoreType.EVAL: (Action.REMOVE_EVAL, "Would be replayed in every future model test", 4),
    StoreType.CACHE: (Action.CACHE_PURGE, "Cached answers bypass every other store", 4),
    StoreType.ANALYTICS: (
        Action.SUPPRESS_EXPORT, "Remove the row and block it from later exports", 4),
    StoreType.BACKUP: (
        Action.RESTORE_TOMBSTONE, "Plaintext on immutable media, so block it at restore", 5),
}  # fmt: skip


def _choose(finding: Finding, held: bool) -> tuple[Action, str, int]:
    record = finding.record
    if held:
        return Action.LEGAL_HOLD, "Under legal hold: sealed and kept, never deleted", 0
    if finding.shared:
        if record.store is StoreType.SUMMARY:
            return Action.REGENERATE_SUMMARY, "Also covers statements that are being kept", 3
        if record.store is StoreType.VECTOR:
            return Action.REINDEX_VECTOR, "Embedded from a summary that is being rebuilt", 3
        return Action.RETAIN_SHARED, "Another statement still refers to this record", 2
    if record.key_id:
        return Action.CRYPTO_SHRED, "Encrypted copy: destroying its key erases every replica", 6
    return _BY_STORE[record.store]


class DeletionPlanner:
    def build(
        self, request_id: str, findings: list[Finding], held: set[str], *, start_seq: int = 1
    ) -> list[PlanStep]:
        chosen = [(f, *_choose(f, f.record.record_id in held)) for f in findings]
        # Within the graph, relationships go before the nodes they attach to.
        chosen.sort(
            key=lambda c: (c[3], c[0].record.store == "graph" and c[0].record.kind != "edge")
        )
        steps = [
            PlanStep(
                step_id=f"{request_id}:{f.record.record_id}",
                seq=start_seq + n,
                phase=PHASES[phase],
                record_id=f.record.record_id,
                store=f.record.store,
                action=action,
                reason=reason,
                found_by=f.found_by,
            )
            for n, (f, action, reason, phase) in enumerate(chosen)
        ]
        self._link(steps, {f.record.record_id: f for f in findings})
        return steps

    @staticmethod
    def _link(steps: list[PlanStep], findings: dict[str, Finding]) -> None:
        def ids(*actions: Action) -> list[str]:
            return [s.step_id for s in steps if s.action in actions]

        holds = ids(Action.LEGAL_HOLD)
        blocks = ids(Action.RESTORE_TOMBSTONE)
        rebuilt = ids(Action.REGENERATE_SUMMARY, Action.HARD_DELETE)
        edges = [
            s.step_id
            for s in steps
            if s.store is StoreType.GRAPH and findings[s.record_id].record.kind == "edge"
        ]
        by_record = {s.record_id: s.step_id for s in steps}
        for step in steps:
            if step.action is Action.CRYPTO_SHRED:
                # Held evidence must be re-encrypted before the person's key disappears.
                step.depends_on = holds + blocks
            elif step.action is Action.REGENERATE_SUMMARY:
                parents = findings[step.record_id].record.parent_ids
                step.depends_on = [by_record[p] for p in parents if p in by_record]
            elif step.action is Action.REINDEX_VECTOR:
                step.depends_on = [
                    by_record[p]
                    for p in findings[step.record_id].record.parent_ids
                    if p in by_record
                ]
            elif step.action is Action.CACHE_PURGE:
                # Purge last among readable stores, or a live answer could refill the cache.
                step.depends_on = rebuilt
            elif (
                step.action is Action.GRAPH_REMOVE
                and findings[step.record_id].record.kind != "edge"
            ):
                step.depends_on = edges
