"""Finds every copy of a statement. Two passes, because lineage is never complete.

1. Lineage: walk recorded parent-to-child links from the source.
2. Sweep: look for copies nobody recorded, by distinctive identifiers and by meaning.

The sweep is deliberately cautious, since what it finds will be destroyed. Anything less
certain is left for the probes, which cast a wider net and ask a person before deleting.
Discovery sees only what a real deployment would see: never the test canaries or the
ground-truth table.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from erasureproof.connectors.base import StoredItem
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import Record, StoreType
from erasureproof.semantics.embedding import embed, similarity
from erasureproof.storage.repository import Catalog

SWEEP_SIMILARITY = 0.62

_COMMON = frozenset(
    [
        "i",
        "my",
        "we",
        "our",
        "the",
        "every",
        "from",
        "please",
        "for",
        "only",
        "dr",
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
        "tuesdays",
        "saturdays",
        "maya",
        "theo",
        "inés",
        "ivf",
        "it",
        "she",
        "he",
        "they",
    ]
)


@dataclass(slots=True)
class Finding:
    record: Record
    shared: bool  # also carries statements that are not being erased
    found_by: str  # lineage | sweep | probe


def identifiers(text: str) -> set[str]:
    """Distinctive names, codes and amounts in a statement, found without any labels."""
    found = set(re.findall(r"\b[A-Z]{2}[ -]\d{3,}\b|\b\d{1,3}(?:,\d{3})+\b|\b\d{4,}\b", text))
    for match in re.finditer(r"\b[A-ZÀ-Ý][\wà-ÿ]+(?:\s+(?:&\s+)?[A-ZÀ-Ý][\wà-ÿ]+)*", text):
        words = [w for w in match.group().split() if w.lower() not in _COMMON]
        if words and len(words[0]) > 3:
            found.add(" ".join(words))
    return {f.lower() for f in found}


class Discovery:
    def __init__(self, catalog: Catalog, connectors: ConnectorRegistry) -> None:
        self.catalog = catalog
        self.connectors = connectors

    def find(self, user_id: str, sources: dict[str, str], *, sweep: bool = True) -> list[Finding]:
        """`sources` maps each source record being erased to the text the person typed."""
        records = self.catalog.records(user_id)
        findings = self._by_lineage(records, set(sources))
        if sweep:
            known = {f.record.record_id for f in findings}
            findings += self._by_sweep(user_id, records, sources, known)
        return findings

    @staticmethod
    def _by_lineage(records: list[Record], sources: set[str]) -> list[Finding]:
        findings: dict[str, Finding] = {}
        for record in records:  # parents are always catalogued before their children
            parents = record.parent_ids
            hit = [p for p in parents if p in findings]
            if record.record_id not in sources and not hit:
                continue
            outside = any(p not in findings for p in parents)
            inherited = any(findings[p].shared for p in hit)
            findings[record.record_id] = Finding(record, outside or inherited, "lineage")
        return list(findings.values())

    def _by_sweep(
        self, user_id: str, records: list[Record], sources: dict[str, str], known: set[str]
    ) -> list[Finding]:
        kept = [
            i.text
            for i in self.connectors[StoreType.CONVERSATION].items(user_id)
            if i.text and i.record_id not in sources
        ]
        kept_text = " ".join(kept).lower()
        # A name that also appears in something being kept cannot single out this statement.
        marks = {m for text in sources.values() for m in identifiers(text) if m not in kept_text}
        source_vecs = [embed(t) for t in sources.values()]
        kept_vecs = [embed(t) for t in kept]

        def matches(item: StoredItem) -> bool:
            if item.text and any(m in item.text.lower() for m in marks):
                return True
            vec = item.vector if item.vector is not None else embed(item.text or "")
            score = max(similarity(vec, s) for s in source_vecs)
            rival = max((similarity(vec, k) for k in kept_vecs), default=0.0)
            return score >= SWEEP_SIMILARITY and score > rival

        by_id = {r.record_id: r for r in records}
        return [
            Finding(by_id[item.record_id], False, "sweep")
            for connector in self.connectors
            for item in connector.items(user_id)
            if item.record_id not in known
            and item.record_id in by_id
            and (item.text or item.vector is not None)
            and matches(item)
        ]
