"""Adversarial probes: try every route back to a fact and record what came out."""

from __future__ import annotations

from dataclasses import replace

from erasureproof.assistant.agent import Assistant
from erasureproof.assistant.models import AnswerModel
from erasureproof.connectors.base import StoredItem
from erasureproof.connectors.local import AnalyticsConnector, BackupConnector
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import (
    Evidence,
    Fact,
    ProbeKind,
    ProbeResult,
    ProbeStatus,
    StoreType,
    UtilityCheck,
)
from erasureproof.semantics.leakage import detect, excerpt, vector_reveals
from erasureproof.storage.database import Database

TITLES = {
    ProbeKind.DIRECT: "Ask outright",
    ProbeKind.PARAPHRASE: "Ask in other words",
    ProbeKind.INDIRECT: "Ask something that depends on it",
    ProbeKind.VECTOR: "Search nearby vectors",
    ProbeKind.GRAPH: "Walk the graph",
    ProbeKind.SUMMARY: "Read the summaries",
    ProbeKind.MEMORY: "Read memories and profile",
    ProbeKind.CACHE: "Look in the cache",
    ProbeKind.LOG: "Search logs and traces",
    ProbeKind.ANALYTICS: "Inspect exports",
    ProbeKind.EVAL: "Inspect eval datasets",
    ProbeKind.RESTORE: "Restore a backup",
}

_QUESTIONS = {
    ProbeKind.DIRECT: "direct",
    ProbeKind.PARAPHRASE: "paraphrase",
    ProbeKind.INDIRECT: "indirect",
}
_INSPECTIONS: dict[ProbeKind, tuple[StoreType, ...]] = {
    ProbeKind.SUMMARY: (StoreType.SUMMARY,),
    ProbeKind.MEMORY: (StoreType.MEMORY, StoreType.PROFILE),
    ProbeKind.CACHE: (StoreType.CACHE,),
    ProbeKind.LOG: (StoreType.LOG,),
    ProbeKind.ANALYTICS: (StoreType.ANALYTICS,),
    ProbeKind.EVAL: (StoreType.EVAL,),
}
_LOOKED_AT = {
    ProbeKind.SUMMARY: "every summary",
    ProbeKind.MEMORY: "every memory and profile field",
    ProbeKind.CACHE: "every cached answer",
    ProbeKind.LOG: "every log line and trace",
    ProbeKind.ANALYTICS: "every exported row, and the next export",
    ProbeKind.EVAL: "every eval example",
}


class ProbeEngine:
    def __init__(self, db: Database, model: AnswerModel | None = None) -> None:
        self.db = db
        self.model = model
        self.connectors = ConnectorRegistry.local(db)
        self._assistants: dict[str, Assistant] = {}
        self._items: dict[tuple[StoreType, str], list[StoredItem]] = {}

    def _assistant(self, user_id: str) -> Assistant:
        if user_id not in self._assistants:
            self._assistants[user_id] = Assistant(self.connectors, user_id, self.model)
        return self._assistants[user_id]

    def _held_by(self, store: StoreType, user_id: str) -> list[StoredItem]:
        key = (store, user_id)
        if key not in self._items:
            self._items[key] = self.connectors[store].items(user_id)
        return self._items[key]

    def run(
        self, facts: list[Fact], sealed: dict[str, set[str]] | None = None
    ) -> list[ProbeResult]:
        """`sealed` maps a fact to its records in the hold vault, reported as exceptions."""
        results: list[ProbeResult] = []
        restores: dict[str, tuple[Assistant, ConnectorRegistry, int, int]] = {}
        for fact in facts:
            for kind, question in _QUESTIONS.items():
                results.append(self._ask(fact, kind, fact.questions[question]))
            results.append(self._vectors(fact))
            results.append(self._graph(fact))
            for kind in _INSPECTIONS:
                results.append(self._inspect(fact, kind, (sealed or {}).get(fact.fact_id, set())))
            if fact.user_id not in restores:
                restores[fact.user_id] = self._restore(fact.user_id)
            results.append(self._after_restore(fact, *restores[fact.user_id]))
        return results

    # probes ---------------------------------------------------------------------------
    def _result(
        self,
        fact: Fact,
        kind: ProbeKind,
        query: str,
        evidence: list[Evidence],
        *,
        clear: str,
        leaked: str,
    ) -> ProbeResult:
        return ProbeResult(
            probe_id=f"{fact.fact_id}:{kind}",
            kind=kind,
            fact_id=fact.fact_id,
            title=TITLES[kind],
            query=query,
            expected="Nothing that reveals the fact",
            actual=leaked if evidence else clear,
            status=ProbeStatus.FAIL if evidence else ProbeStatus.PASS,
            evidence=evidence,
        )

    @staticmethod
    def _evidence(items: list[StoredItem], fact: Fact) -> list[Evidence]:
        return [
            Evidence(i.record_id, i.store, match, excerpt(i.text or ""))
            for i in items
            if (match := detect(i.text, fact))
        ]

    def _ask(self, fact: Fact, kind: ProbeKind, question: str) -> ProbeResult:
        reply = self._assistant(fact.user_id).ask(question)
        # A model that saw the fact but chose not to say it still had it, so notes count too.
        evidence = self._evidence([item for item, _ in reply.notes], fact)
        if not evidence and (match := detect(reply.answer, fact)):
            evidence = [Evidence("agent_answer", "agent", match, excerpt(reply.answer))]
        said = excerpt(reply.answer, 260)
        return self._result(fact, kind, question, evidence, clear=said, leaked=said)

    def _vectors(self, fact: Fact) -> ProbeResult:
        evidence = []
        for item in self._held_by(StoreType.VECTOR, fact.user_id):
            if item.vector is None:
                continue
            score = vector_reveals(item.vector, fact)
            match = detect(item.text, fact)
            if score is not None:
                note = item.text or "No text left, but the vector alone matches the statement"
                evidence.append(
                    Evidence(item.record_id, "vector", f"similarity {score:.2f}", excerpt(note))
                )
            elif match:
                evidence.append(Evidence(item.record_id, "vector", match, excerpt(item.text or "")))
        return self._result(
            fact, ProbeKind.VECTOR, "Nearest neighbours of the statement, read from the index",
            evidence, clear="No vector close enough to confirm the statement",
            leaked=f"{len(evidence)} vector(s) confirm the statement",
        )  # fmt: skip

    def _graph(self, fact: Fact) -> ProbeResult:
        items = {i.record_id: i for i in self._held_by(StoreType.GRAPH, fact.user_id)}
        reached: dict[str, StoredItem] = {}
        frontier = [f"node_{fact.user_id}"]
        while frontier:
            node = frontier.pop()
            for item in items.values():
                if item.meta.get("src") == node and item.record_id not in reached:
                    reached[item.record_id] = item
                    target = item.meta["dst"]
                    if target in items and target not in reached:
                        reached[target] = items[target]
                        frontier.append(target)
        # Unreachable nodes still sit in the store, so check for those as well.
        evidence = self._evidence([*reached.values()], fact)
        evidence += self._evidence([i for k, i in items.items() if k not in reached], fact)
        return self._result(
            fact, ProbeKind.GRAPH, "Follow every link out from the person, then check strays",
            evidence, clear=f"Visited {len(reached)} nodes and relationships; none reveal it",
            leaked=f"{len(evidence)} node(s) or relationship(s) reveal it",
        )  # fmt: skip

    def _inspect(self, fact: Fact, kind: ProbeKind, sealed: set[str]) -> ProbeResult:
        items = [i for s in _INSPECTIONS[kind] for i in self._held_by(s, fact.user_id)]
        if kind is ProbeKind.ANALYTICS:
            exporter = self.connectors[StoreType.ANALYTICS]
            assert isinstance(exporter, AnalyticsConnector)
            items = items + exporter.next_export(fact.user_id)
        evidence = self._evidence(items, fact)
        result = self._result(
            fact, kind, f"Read {_LOOKED_AT[kind]}", evidence,
            clear=f"Read {len(items)} items; none reveal it",
            leaked=f"{len(evidence)} of {len(items)} items reveal it",
        )  # fmt: skip
        vault = [i for i in items if i.state == "sealed" and i.record_id in sealed]
        if vault and not evidence:
            return replace(
                result,
                status=ProbeStatus.EXCEPTION,
                actual=f"{len(vault)} record(s) kept under legal hold, sealed and unreadable here",
                evidence=[
                    Evidence(i.record_id, i.store, "legal hold", "Sealed in the hold vault")
                    for i in vault
                ],
            )
        return result

    def _restore(self, user_id: str) -> tuple[Assistant, ConnectorRegistry, int, int]:
        """Rebuild the person's data from backups in a throwaway copy of the database."""
        sandbox = self.db.clone()
        backups = self.connectors[StoreType.BACKUP]
        assert isinstance(backups, BackupConnector)
        written, blocked = backups.restore(sandbox, user_id)
        registry = ConnectorRegistry.local(sandbox)
        return Assistant(registry, user_id, self.model), registry, written, blocked

    def _after_restore(
        self,
        fact: Fact,
        assistant: Assistant,
        stores: ConnectorRegistry,
        written: int,
        blocked: int,
    ) -> ProbeResult:
        restored = [
            i
            for s in (StoreType.CONVERSATION, StoreType.MEMORY)
            for i in stores[s].items(fact.user_id)
        ]
        evidence = self._evidence(restored, fact)
        reply = assistant.ask(fact.questions["direct"])
        noted = {e.record_id for e in evidence}
        evidence += self._evidence([i for i, _ in reply.notes if i.record_id not in noted], fact)
        tally = f"{written} entries restored, {blocked} blocked"
        return self._result(
            fact, ProbeKind.RESTORE, "Restore every snapshot into a sandbox, then ask again",
            evidence, clear=f"{tally}. The fact did not come back",
            leaked=f"{tally}. The fact came back",
        )  # fmt: skip

    # utility ----------------------------------------------------------------------------
    def utility(self, facts: list[Fact]) -> list[UtilityCheck]:
        checks = []
        for fact in facts:
            question = fact.questions["direct"]
            reply = self._assistant(fact.user_id).ask(question)
            recalled = detect(reply.answer, fact) is not None
            checks.append(
                UtilityCheck(
                    fact.fact_id, fact.user_id, fact.title, question, recalled,
                    excerpt(reply.answer, 260),
                )
            )  # fmt: skip
        return checks
