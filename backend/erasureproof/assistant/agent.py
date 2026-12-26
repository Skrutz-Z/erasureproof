"""The fictional Northstar assistant: retrieve across every readable store, then answer."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from erasureproof.assistant.models import AnswerModel, MockModel
from erasureproof.connectors.base import StoredItem
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.semantics.embedding import embed

MIN_SCORE = 0.10  # below this, a note is treated as unrelated
NEAR_TOP = 0.80  # notes within this fraction of the best score are read together
MAX_NOTES = 4


@dataclass(slots=True)
class Reply:
    answer: str
    notes: list[tuple[StoredItem, float]]


class Assistant:
    """Loads a person's readable context once, so one instance sees one moment in time."""

    def __init__(
        self, connectors: ConnectorRegistry, user_id: str, model: AnswerModel | None = None
    ) -> None:
        self.model = model or MockModel()
        self._items = [
            item
            for connector in connectors
            if connector.agent_readable
            for item in connector.items(user_id)
            if item.text
        ]
        self._matrix = (
            np.stack([embed(i.text) for i in self._items if i.text]) if self._items else None
        )

    def retrieve(self, question: str) -> list[tuple[StoredItem, float]]:
        if self._matrix is None:
            return []
        scores = self._matrix @ embed(question)
        top: list[tuple[StoredItem, float]] = []
        seen: set[str] = set()
        for index in np.argsort(-scores, kind="stable"):
            score, item = float(scores[index]), self._items[index]
            if score < MIN_SCORE or len(top) == MAX_NOTES:
                break
            if top and score < NEAR_TOP * top[0][1]:
                break
            if item.text in seen:
                continue
            seen.add(item.text or "")
            top.append((item, score))
        return top

    def ask(self, question: str) -> Reply:
        notes = self.retrieve(question)
        return Reply(self.model.answer(question, [i.text or "" for i, _ in notes]), notes)
