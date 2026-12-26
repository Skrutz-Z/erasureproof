"""Repositories: typed reads and writes over the catalog and workflow tables."""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from erasureproof.domain.models import (
    Action,
    DeletionStatus,
    Fact,
    PlanStep,
    Record,
    StepStatus,
    StoreType,
    VerificationStatus,
)
from erasureproof.storage.database import Database


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Catalog:
    """Users, facts, the record catalog, lineage edges, holds and tombstones."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # users and facts ------------------------------------------------------------------
    def users(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.all("SELECT * FROM users ORDER BY rowid")]

    def facts(self, user_id: str | None = None) -> list[Fact]:
        sql = "SELECT body FROM facts"
        params: tuple[str, ...] = ()
        if user_id:
            sql, params = sql + " WHERE user_id=?", (user_id,)
        return [Fact(**json.loads(r["body"])) for r in self.db.all(sql + " ORDER BY seq", params)]

    def fact(self, fact_id: str) -> Fact:
        row = self.db.one("SELECT body FROM facts WHERE fact_id=?", (fact_id,))
        if row is None:
            raise KeyError(f"Unknown fact {fact_id}")
        return Fact(**json.loads(row["body"]))

    # records --------------------------------------------------------------------------
    def add_record(self, r: Record) -> None:
        self.db.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                r.record_id, r.user_id, r.source_id, r.store, r.kind, r.transform, r.created_at,
                r.retention_class, r.risk, r.key_id, r.deletion_status, r.verification_status,
            ),
        )  # fmt: skip
        self.db.executemany(
            "INSERT INTO lineage VALUES (?,?)", [(p, r.record_id) for p in r.parent_ids]
        )

    def records(self, user_id: str | None = None) -> list[Record]:
        where, params = ("WHERE user_id=?", (user_id,)) if user_id else ("", ())
        parents: dict[str, list[str]] = {}
        for row in self.db.all("SELECT parent_id, child_id FROM lineage ORDER BY rowid"):
            parents.setdefault(row["child_id"], []).append(row["parent_id"])
        out = []
        for row in self.db.all(f"SELECT * FROM records {where} ORDER BY rowid", params):
            data = dict(row)
            data["store"] = StoreType(data["store"])
            data["deletion_status"] = DeletionStatus(data["deletion_status"])
            data["verification_status"] = VerificationStatus(data["verification_status"])
            out.append(Record(**data, parent_ids=parents.get(row["record_id"], [])))
        return out

    def set_deletion_status(self, record_id: str, status: DeletionStatus) -> None:
        self.db.execute(
            "UPDATE records SET deletion_status=? WHERE record_id=?", (status, record_id)
        )

    def set_verification_status(self, record_id: str, status: VerificationStatus) -> None:
        self.db.execute(
            "UPDATE records SET verification_status=? WHERE record_id=?", (status, record_id)
        )

    # holds, tombstones, suppressions ----------------------------------------------------
    def holds(self) -> dict[str, dict[str, Any]]:
        return {r["record_id"]: dict(r) for r in self.db.all("SELECT * FROM legal_holds")}

    def add_tombstone(self, record_id: str, user_id: str, request_id: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO tombstones VALUES (?,?,?,?)",
            (record_id, user_id, request_id, now()),
        )

    def tombstones(self) -> set[str]:
        return {r["record_id"] for r in self.db.all("SELECT record_id FROM tombstones")}

    def is_tombstoned(self, record_id: str) -> bool:
        return self.db.one("SELECT 1 FROM tombstones WHERE record_id=?", (record_id,)) is not None

    def suppress(self, source_id: str, user_id: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO suppressions VALUES (?,?,?)", (source_id, user_id, now())
        )

    def suppressed_sources(self) -> set[str]:
        return {r["source_id"] for r in self.db.all("SELECT source_id FROM suppressions")}


class Workflow:
    """Erasure requests, plans, probe runs, events, certificates and evaluations."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save_request(self, body: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO requests VALUES (?,?,?) "
            "ON CONFLICT(request_id) DO UPDATE SET body=excluded.body",
            (body["request_id"], body["created_at"], json.dumps(body)),
        )

    def request(self, request_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT body FROM requests WHERE request_id=?", (request_id,))
        if row is None:
            raise KeyError(f"Unknown request {request_id}")
        body: dict[str, Any] = json.loads(row["body"])
        return body

    def requests(self) -> list[dict[str, Any]]:
        rows = self.db.all("SELECT body FROM requests ORDER BY rowid DESC")
        return [json.loads(r["body"]) for r in rows]

    def save_steps(self, request_id: str, steps: Iterable[PlanStep]) -> None:
        with self.db.transaction():
            for s in steps:
                self.save_step(request_id, s)

    def save_step(self, request_id: str, step: PlanStep) -> None:
        self.db.execute(
            "INSERT INTO plan_steps VALUES (?,?,?,?) "
            "ON CONFLICT(step_id) DO UPDATE SET seq=excluded.seq, body=excluded.body",
            (step.step_id, request_id, step.seq, json.dumps(step.to_dict())),
        )

    def steps(self, request_id: str) -> list[PlanStep]:
        rows = self.db.all(
            "SELECT body FROM plan_steps WHERE request_id=? ORDER BY seq", (request_id,)
        )
        out = []
        for row in rows:
            data = json.loads(row["body"])
            data["store"] = StoreType(data["store"])
            data["action"] = Action(data["action"])
            data["status"] = StepStatus(data["status"])
            out.append(PlanStep(**data))
        return out

    def save_probe_run(self, request_id: str, phase: str, body: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO probe_runs VALUES (?,?,?,?,?)",
            (
                f"{request_id}:{phase}",
                request_id,
                phase,
                body.get("created_at") or now(),
                json.dumps(body),
            ),
        )

    def probe_runs(self, request_id: str) -> dict[str, dict[str, Any]]:
        rows = self.db.all(
            "SELECT phase, created_at, body FROM probe_runs WHERE request_id=?", (request_id,)
        )
        return {r["phase"]: {"created_at": r["created_at"], **json.loads(r["body"])} for r in rows}

    def event(
        self,
        request_id: str,
        kind: str,
        message: str,
        *,
        store: str | None = None,
        record_id: str | None = None,
        duration_ms: float | None = None,
    ) -> None:
        self.db.execute(
            "INSERT INTO events (request_id, at, kind, store, record_id, message, duration_ms) "
            "VALUES (?,?,?,?,?,?,?)",
            (request_id, now(), kind, store, record_id, message, duration_ms),
        )

    def events(self, request_id: str) -> list[dict[str, Any]]:
        rows = self.db.all(
            "SELECT * FROM events WHERE request_id=? ORDER BY event_id", (request_id,)
        )
        return [dict(r) for r in rows]

    def save_certificate(self, certificate_id: str, request_id: str, body: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO certificates VALUES (?,?,?,?)",
            (certificate_id, request_id, now(), json.dumps(body)),
        )

    def certificate(self, certificate_id: str) -> dict[str, Any]:
        row = self.db.one("SELECT body FROM certificates WHERE certificate_id=?", (certificate_id,))
        if row is None:
            raise KeyError(f"Unknown certificate {certificate_id}")
        body: dict[str, Any] = json.loads(row["body"])
        return body

    def save_evaluation(self, evaluation_id: str, body: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT INTO evaluations VALUES (?,?,?)", (evaluation_id, now(), json.dumps(body))
        )

    def latest_evaluation(self) -> dict[str, Any] | None:
        row = self.db.one("SELECT body FROM evaluations ORDER BY rowid DESC LIMIT 1")
        return json.loads(row["body"]) if row else None
