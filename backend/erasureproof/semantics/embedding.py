"""Deterministic local embeddings.

A feature-hashing encoder: word unigrams, bigrams, character 4-grams and a small
concept lexicon that places everyday synonyms near each other. It is far weaker than a
trained model, but it is reproducible, free, and good enough that a paraphrased question
finds the right record. Swap `embed` for a hosted model behind the same signature.
"""

from __future__ import annotations

import re
from functools import lru_cache
from hashlib import blake2b
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

DIM = 768
Vector = NDArray[np.float32]

_STOP = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "with",
        "my",
        "i",
        "im",
        "me",
        "is",
        "are",
        "was",
        "be",
        "been",
        "it",
        "its",
        "that",
        "this",
        "from",
        "as",
        "by",
        "you",
        "your",
        "do",
        "does",
        "did",
        "have",
        "has",
        "had",
        "can",
        "could",
        "would",
        "should",
        "will",
        "what",
        "when",
        "where",
        "which",
        "who",
        "whose",
        "how",
        "about",
        "any",
        "please",
        "tell",
        "user",
        "she",
        "he",
        "her",
        "his",
        "their",
        "they",
        "so",
        "not",
        "but",
        "if",
        "am",
        "we",
        "our",
    ]
)

_CONCEPTS: dict[str, str] = {
    "heart": "cardiology cardiologist cardiac heart heartbeat",
    "medical": "doctor clinic appointment specialist medical physician health checkup consult "
    "consultation treatment therapy hospital scan dr visit",
    "teeth": "dentist dental teeth tooth crown orthodontist molar",
    "travel": "trip travel flight fly flying vacation holiday itinerary abroad journey ferry "
    "travelling booked leaving",
    "money": "loan debt payment repayment hardship arrears overdue money finances financial bill "
    "deferral borrowed owe owing struggling lender",
    "family": "brother sister mother father son daughter mum dad sibling cousin aunt uncle niece "
    "nephew grandmother family relative relatives twins",
    "exercise": "swim swimming run running gym climb climbing yoga training workout rowing row "
    "exercise laps jog",
    "place": "address street live lives neighbourhood home apartment location located lane quay "
    "house moved",
    "food": "eat food diet allergy allergic meal meals cook recipe ingredient intolerance cooking "
    "avoid dish",
    "drink": "tea coffee drink roast brew blend beverage",
    "work": "job work works employer shift office interview role career resign quit working "
    "workplace offer",
    "pet": "dog cat pet parrot tortoise animal puppy greyhound",
    "study": "study course exam class certificate school learning degree lessons language",
    "buy": "buy prefers preference favourite brand product wears uses shoes headphones order "
    "ordering reorder likes",
    "routine": "every weekday morning mornings evening evenings usually routine always regularly "
    "week weekly",
    "faith": "chapel choir church meditation retreat congregation",
    "legal": "lawyer court custody hearing solicitor dispute legal tribunal",
    "gift": "gift surprise present birthday party anniversary celebration",
}
_WORD_TO_CONCEPT: dict[str, list[str]] = {}
for _concept, _words in _CONCEPTS.items():
    for _word in _words.split():
        _WORD_TO_CONCEPT.setdefault(_word, []).append(_concept)


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-zà-ÿ0-9]+", text.lower()) if t not in _STOP]


def _slot(feature: str) -> tuple[int, float]:
    digest = blake2b(feature.encode(), digest_size=8).digest()
    return int.from_bytes(digest[:4], "big") % DIM, 1.0 if digest[4] & 1 else -1.0


@lru_cache(maxsize=16384)
def embed(text: str) -> Vector:
    vec = np.zeros(DIM, dtype=np.float32)
    words = tokens(text)
    features: dict[str, float] = {}

    def add(name: str, weight: float) -> None:
        features[name] = features.get(name, 0.0) + weight

    for word in words:
        add(f"w:{word}", 1.0)
        for concept in _WORD_TO_CONCEPT.get(word, ()):
            add(f"c:{concept}", 0.9)
        padded = f"^{word}$"
        for i in range(max(0, len(padded) - 3)):
            add(f"g:{padded[i : i + 4]}", 0.22)
    for left, right in pairwise(words):
        add(f"b:{left}_{right}", 0.45)
    for name, weight in features.items():
        index, sign = _slot(name)
        # Sub-linear weighting stops a repeated word from dominating the vector.
        vec[index] += sign * float(np.sqrt(weight))
    norm = float(np.linalg.norm(vec))
    if norm:
        vec /= norm
    vec.setflags(write=False)
    return vec


def similarity(a: Vector, b: Vector) -> float:
    return float(np.dot(a, b))
