"""Decides whether a piece of text or a raw vector still reveals a fact."""

from __future__ import annotations

import re

from erasureproof.domain.models import Fact
from erasureproof.semantics.embedding import Vector, embed, similarity

# A stored vector this close to a known phrasing of the fact confirms the fact on its own,
# even after the text beside it has gone (a membership-inference attack).
VECTOR_MATCH = 0.80


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


def detect(text: str | None, fact: Fact) -> str | None:
    """Return how `text` reveals `fact`: "verbatim", "paraphrase", or None."""
    if not text:
        return None
    haystack = normalise(text)
    if any(c.lower() in haystack for c in fact.canaries):
        return "verbatim"
    if any(all(term.lower() in haystack for term in group) for group in fact.aliases):
        return "paraphrase"
    return None


def vector_reveals(vec: Vector, fact: Fact) -> float | None:
    best = max(similarity(vec, embed(p)) for p in fact.phrasings)
    return best if best >= VECTOR_MATCH else None


def excerpt(text: str, limit: int = 180) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"
