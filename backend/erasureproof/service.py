"""The erasure workflow, composed from the independent modules."""

from __future__ import annotations

import time
import uuid
from collections import Counter
from hashlib import sha256
from typing import Any

from erasureproof.assistant.agent import Assistant
from erasureproof.assistant.models import build_model
from erasureproof.certificate.service import CertificateService
from erasureproof.config import Settings
from erasureproof.connectors.base import ApplyContext
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.crypto.keyring import KeyRing
from erasureproof.domain.models import (
    Fact,
    PlanStep,
    ProbeStatus,
    StepStatus,
    UtilityCheck,
    VerificationStatus,
)
from erasureproof.evaluation.harness import run_benchmark
from erasureproof.evaluation.strategies import delete_sources_only, make_plan
from erasureproof.executor.executor import DONE, Executor
from erasureproof.executor.faults import FaultInjector, FaultMode
from erasureproof.jobs.runner import InProcessRunner, Progress
from erasureproof.metrics.metrics import ratio, residue, summarise_probes, summarise_utility
from erasureproof.planner.discovery import Finding
from erasureproof.planner.planner import DeletionPlanner
from erasureproof.probes.engine import ProbeEngine
from erasureproof.seed.seeder import Seeder
from erasureproof.semantics.leakage import detect
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog, Workflow, now

EVIDENCE_REMOVED = "Removed when the certificate was issued"


class WorkflowError(Exception):
    """The step asked for does not make sense at this point in the workflow."""


class ErasureService:
    def __init__(self, settings: Settings, db: Database | None = None) -> None:
        self.settings = settings
        self.db = db or Database(settings.db_path)
        self.catalog = Catalog(self.db)
        self.workflow = Workflow(self.db)
        self.connectors = ConnectorRegistry.local(self.db)
        self.keyring = KeyRing(self.db)
        self.jobs = InProcessRunner(self.db)
        self.certificates = CertificateService(settings.signing_key_path)
        self.model = build_model(settings.assistant_mode, settings.claude_model)
        if not self.catalog.users():
            self.reset()

    # demo data --------------------------------------------------------------------------
    def reset(self) -> None:
        busy = self.db.one("SELECT 1 FROM jobs WHERE kind='execute' AND status='running'")
        if busy:
            raise WorkflowError("A deletion is still running. Wait for it to finish, then reset.")
        Seeder(self.db).run()

    def ask(self, user_id: str, question: str) -> dict[str, Any]:
        reply = Assistant(self.connectors, user_id, self.model).ask(question)
        return {
            "answer": reply.answer,
            "model": self.model.name,
            "notes": [
                {"record_id": i.record_id, "store": i.store, "text": i.text, "score": round(s, 3)}
                for i, s in reply.notes
            ],
        }

    # requests ---------------------------------------------------------------------------
    def create_request(
        self, user_id: str, fact_ids: list[str], faults: FaultMode
    ) -> dict[str, Any]:
        facts = [self.catalog.fact(f) for f in dict.fromkeys(fact_ids)]
        if not facts:
            raise WorkflowError("Choose at least one fact to erase.")
        if any(f.user_id != user_id for f in facts):
            raise WorkflowError("Every fact in a request must belong to the same person.")
        request: dict[str, Any] = {
            "request_id": f"req_{uuid.uuid4().hex[:8]}",
            "created_at": now(),
            "user_id": user_id,
            "fact_ids": [f.fact_id for f in facts],
            "faults": faults,
            "stage": "created",
            "job_id": None,
            "runs": [],
            "certificate_id": None,
            "bystander_digests": self._bystanders(user_id),
        }
        self.workflow.save_request(request)
        self._log(request, "request", f"Request received for {len(facts)} statement(s)")
        self._mark_verification(request, self._probe(request, "before"), only_leaks=True)
        return self.detail(request["request_id"])

    def _facts(self, request: dict[str, Any]) -> list[Fact]:
        return [self.catalog.fact(f) for f in request["fact_ids"]]

    def _log(self, request: dict[str, Any], kind: str, message: str, **extra: Any) -> None:
        self.workflow.event(request["request_id"], kind, message, **extra)

    def _bystanders(self, user_id: str) -> dict[str, str]:
        """A fingerprint of every record that belongs to somebody else."""
        out = {}
        for connector in self.connectors:
            for item in connector.items():
                if item.user_id != user_id:
                    seen = f"{item.state}|{item.text}|{item.vector is not None}"
                    out[item.record_id] = sha256(seen.encode()).hexdigest()[:16]
        return out

    def _probe(self, request: dict[str, Any], phase: str) -> dict[str, Any]:
        facts = self._facts(request)
        began = time.perf_counter()
        steps = self.workflow.steps(request["request_id"])
        records = {r.record_id: r for r in self.catalog.records(request["user_id"])}
        by_source = {f.source_id: f.fact_id for f in facts}
        sealed: dict[str, set[str]] = {}
        for step in steps:
            fact_id = by_source.get(records[step.record_id].source_id)
            if step.status is StepStatus.HELD and fact_id:
                sealed.setdefault(fact_id, set()).add(step.record_id)

        results = ProbeEngine(self.db, self.model).run(facts, sealed)
        keep = [f for f in self.catalog.facts() if f.fact_id not in request["fact_ids"]]
        # Utility uses the mock assistant, so a hosted model's wording cannot move the score.
        utility = ProbeEngine(self.db).utility(keep)
        runs = self.workflow.probe_runs(request["request_id"])
        baseline = runs.get("before")
        effective = (
            {p["probe_id"] for p in baseline["probes"] if p["status"] == ProbeStatus.FAIL}
            if baseline
            else {r.probe_id for r in results if r.status is ProbeStatus.FAIL}
        )
        utility_before = [UtilityCheck(**c) for c in baseline["utility"]] if baseline else utility
        now_digests = self._bystanders(request["user_id"])
        then = request["bystander_digests"]
        changed = sum(then.get(k) != now_digests.get(k) for k in then.keys() | now_digests.keys())
        body: dict[str, Any] = {
            "phase": phase,
            "model": self.model.name,
            "probes": [{**r.to_dict(), "effective": r.probe_id in effective} for r in results],
            "summary": summarise_probes(results, effective),
            "utility": [c.to_dict() for c in utility],
            "utility_summary": summarise_utility(utility_before, utility),
            "bystanders_changed": changed,
            "bystanders": len(then),
            "residue": residue(self.connectors, self.catalog, request["user_id"], facts),
        }
        self.workflow.save_probe_run(request["request_id"], phase, body)
        for r in results:
            self._log(
                request, "probe",
                f"[{phase}] {r.title}: {r.status}, {len(r.evidence)} record(s) cited",
                store=r.evidence[0].store if r.evidence else None,
                record_id=r.evidence[0].record_id if r.evidence else None,
            )  # fmt: skip
        self._log(
            request, "verify",
            f"[{phase}] {body['summary']['leaked']} of {body['summary']['scored']} probes "
            "recovered the data", duration_ms=(time.perf_counter() - began) * 1000,
        )  # fmt: skip
        return body

    def _mark_verification(
        self, request: dict[str, Any], run: dict[str, Any], *, only_leaks: bool = False
    ) -> None:
        leaking = {
            e["record_id"] for p in run["probes"] if p["status"] == "fail" for e in p["evidence"]
        }
        leaking |= {k for k, v in run["residue"].items() if v["state"] == "recoverable"}
        sources = {f.source_id for f in self._facts(request)}
        held = {s.record_id for s in self.workflow.steps(request["request_id"])
                if s.status is StepStatus.HELD}  # fmt: skip
        in_plan = {s.record_id for s in self.workflow.steps(request["request_id"])}
        for record in self.catalog.records(request["user_id"]):
            rid = record.record_id
            if rid in held:
                status = VerificationStatus.EXCEPTION
            elif rid in leaking:
                status = VerificationStatus.LEAKING
            elif not only_leaks and (rid in in_plan or record.source_id in sources):
                status = VerificationStatus.CLEAR
            else:
                continue
            self.catalog.set_verification_status(rid, status)

    def run_baseline(self, request_id: str) -> dict[str, Any]:
        request = self._at(request_id, {"created"}, "The baseline must run before the plan.")
        with self.db.transaction():
            delete_sources_only(self.db, self._facts(request))
        self._log(request, "baseline", "Deleted the original message and file, nothing else")
        self._mark_verification(request, self._probe(request, "after_source_only"))
        return self._advance(request, "baseline_done")

    def plan(self, request_id: str) -> dict[str, Any]:
        request = self._at(
            request_id, {"created", "baseline_done"}, "This request already has a plan."
        )
        began = time.perf_counter()
        steps = make_plan(self.db, request_id, self._facts(request))
        self.workflow.save_steps(request_id, steps)
        found = Counter(s.found_by for s in steps)
        self._log(
            request, "plan",
            f"Planned {len(steps)} steps: {found['lineage']} from lineage, "
            f"{found['sweep']} from the sweep",
            duration_ms=(time.perf_counter() - began) * 1000,
        )  # fmt: skip
        return self._advance(request, "planned")

    def execute(self, request_id: str, only_unfinished: bool = False) -> dict[str, Any]:
        request = self._at(
            request_id,
            {"planned", "executed", "verified", "certified"},
            "Make a plan first, or wait for the current run to finish.",
        )
        steps = self.workflow.steps(request_id)
        targets = [s for s in steps if s.status not in DONE] if only_unfinished else steps
        if not targets:
            raise WorkflowError("Every step has already finished.")
        first = not request["runs"]
        # Injected faults apply to the first run only, so a retry shows recovery.
        faults = FaultInjector(request["faults"] if first else "none")
        request["stage"] = "executing"
        self.workflow.save_request(request)

        def work(progress: Progress) -> None:
            self._execute(request, steps, targets, faults, progress)

        request["job_id"] = self.jobs.submit("execute", work)
        latest = self.workflow.request(request_id)  # the job may already have moved it on
        latest["job_id"] = request["job_id"]
        self.workflow.save_request(latest)
        return self.detail(request_id)

    def _execute(
        self,
        request: dict[str, Any],
        steps: list[PlanStep],
        targets: list[PlanStep],
        faults: FaultInjector,
        progress: Progress,
    ) -> None:
        request_id = request["request_id"]
        number = len(request["runs"]) + 1
        started_at, began = now(), time.perf_counter()
        self._log(request, "run", f"Run {number} started with {len(targets)} steps")
        settled = 0

        def on_step(step: PlanStep, message: str) -> None:
            nonlocal settled
            self.workflow.save_step(request_id, step)
            if step.status is StepStatus.RUNNING:
                return
            self._log(
                request, f"step_{step.status}", f"{step.action}: {message}", store=step.store,
                record_id=step.record_id, duration_ms=step.work_ms,
            )  # fmt: skip
            if step.status is not StepStatus.RETRYING:
                settled += 1
                progress(settled / len(targets), f"{settled} of {len(targets)} steps")

        ctx = ApplyContext(
            request_id,
            self.catalog,
            self.keyring,
            frozenset(f.source_id for f in self._facts(request)),
        )
        try:
            pace = self.settings.pace_ms / 1000
            Executor(
                self.db, self.connectors, ctx, faults=faults, on_step=on_step, pace_s=pace,
                backoff_s=pace * 2,
            ).run(targets, finished={s.step_id for s in steps if s.status in DONE})  # fmt: skip
        finally:
            latest = self.workflow.request(request_id)
            changed = sum(bool(s.changed) for s in targets)
            latest["runs"].append(
                {
                    "number": number,
                    "started_at": started_at,
                    "finished_at": now(),
                    "steps": len(targets),
                    "changed": changed,
                    "failed": sum(s.status not in DONE for s in targets),
                    "work_ms": sum(s.work_ms for s in targets),
                    "wall_ms": (time.perf_counter() - began) * 1000,
                }
            )
            latest["stage"] = "executed"
            self.workflow.save_request(latest)
            self._log(latest, "run", f"Run {number} finished: {changed} record(s) changed")

    def verify(self, request_id: str) -> dict[str, Any]:
        request = self._at(
            request_id, {"executed", "verified", "certified"}, "Run the deletion before verifying."
        )
        self._mark_verification(request, self._probe(request, "after_erasureproof"))
        return self._advance(request, "verified")

    def remediate(self, request_id: str, record_ids: list[str]) -> dict[str, Any]:
        """Add copies the probes exposed to the plan, once a person has approved them."""
        request = self._at(request_id, {"verified", "certified"}, "Verify before following up.")
        offered = {c["record_id"] for c in self._candidates(request)}
        unknown = set(record_ids) - offered
        if unknown or not record_ids:
            raise WorkflowError("Choose from the records the probes exposed.")
        records = {r.record_id: r for r in self.catalog.records(request["user_id"])}
        steps = self.workflow.steps(request_id)
        findings = [Finding(records[r], False, "probe") for r in sorted(set(record_ids))]
        added = DeletionPlanner().build(
            request_id, findings, set(self.catalog.holds()), start_seq=len(steps) + 1
        )
        self.workflow.save_steps(request_id, added)
        self._log(request, "review", f"Approved {len(added)} exposed record(s) for deletion")
        self._advance(request, "planned")
        return self.execute(request_id, only_unfinished=True)

    def _candidates(self, request: dict[str, Any]) -> list[dict[str, Any]]:
        runs = self.workflow.probe_runs(request["request_id"])
        run = runs.get("after_erasureproof")
        if not run:
            return []
        planned = {s.record_id for s in self.workflow.steps(request["request_id"])}
        exposed: dict[str, dict[str, Any]] = {}
        for probe in run["probes"]:
            if probe["status"] != ProbeStatus.FAIL:
                continue
            for e in probe["evidence"]:
                if e["record_id"] not in planned and not e["record_id"].startswith("next_export"):
                    exposed.setdefault(e["record_id"], {**e, "fact_id": probe["fact_id"]})
        exposed.pop("agent_answer", None)
        return list(exposed.values())

    def certify(self, request_id: str) -> dict[str, Any]:
        request = self._at(
            request_id, {"verified", "certified"}, "Verify the deletion before certifying it."
        )
        runs = self.workflow.probe_runs(request_id)
        certificate_id = f"cert_{uuid.uuid4().hex[:10]}"
        body = self.certificates.build(
            certificate_id,
            request,
            self.workflow.steps(request_id),
            runs["after_erasureproof"],
            self.catalog.holds(),
            runs.get("after_source_only"),
        )
        self.workflow.save_certificate(certificate_id, request_id, body)
        request["certificate_id"] = certificate_id
        self._forget_evidence(request, runs)
        self._log(request, "certificate", f"Issued {certificate_id}: {body['verdict']}")
        return self._advance(request, "certified")

    def _forget_evidence(self, request: dict[str, Any], runs: dict[str, dict[str, Any]]) -> None:
        """Wipe quoted evidence, or the audit trail would be one more copy of the data."""
        facts = self._facts(request)

        def clean(text: str) -> str:
            return EVIDENCE_REMOVED if any(detect(text, f) for f in facts) else text

        for phase, run in runs.items():
            for probe in run["probes"]:
                probe["actual"] = clean(probe["actual"])
                for evidence in probe["evidence"]:
                    evidence["excerpt"] = clean(evidence["excerpt"])
            self.workflow.save_probe_run(request["request_id"], phase, run)

    def _at(self, request_id: str, stages: set[str], message: str) -> dict[str, Any]:
        request = self.workflow.request(request_id)
        if request["stage"] == "executing":
            job = self.jobs.get(request["job_id"]) if request["job_id"] else None
            if job and job["status"] == "interrupted":
                request["stage"] = "executed" if request["runs"] else "planned"
        if request["stage"] not in stages:
            raise WorkflowError(message)
        return request

    def _advance(self, request: dict[str, Any], stage: str) -> dict[str, Any]:
        request["stage"] = stage
        self.workflow.save_request(request)
        return self.detail(request["request_id"])

    # views ------------------------------------------------------------------------------
    def detail(self, request_id: str) -> dict[str, Any]:
        request = self.workflow.request(request_id)
        steps = self.workflow.steps(request_id)
        runs = self.workflow.probe_runs(request_id)
        final = runs.get("after_erasureproof")
        kpis = None
        if final:
            leaking = {k for k, v in final["residue"].items() if v["state"] == "recoverable"}
            actionable = {s.record_id for s in steps if s.status is not StepStatus.HELD}
            closed = {s.record_id for s in steps if s.status is StepStatus.SUCCEEDED} - leaking
            found = actionable | leaking
            kpis = {
                "deletion_completeness": ratio(len(closed), len(found)),
                "records_closed": len(closed),
                "records_found": len(found),
                "residual_leakage": final["summary"]["residual_leakage"],
                "probe_pass_rate": final["summary"]["pass_rate"],
                "utility_retention": final["utility_summary"]["retention"],
            }
        return {
            **{k: v for k, v in request.items() if k != "bystander_digests"},
            "facts": [f.to_dict() for f in self._facts(request)],
            "steps": [s.to_dict() for s in steps],
            "job": self.jobs.get(request["job_id"]) if request["job_id"] else None,
            "probe_runs": runs,
            "review": self._candidates(request),
            "kpis": kpis,
        }

    def lineage(self, user_id: str, fact_id: str) -> dict[str, Any]:
        """Recorded lineage for one fact, plus untracked copies once something has found them."""
        fact = self.catalog.fact(fact_id)
        if fact.user_id != user_id:
            raise KeyError(f"{fact_id} does not belong to {user_id}")
        records = {r.record_id: r for r in self.catalog.records(user_id)}
        chosen = {fact.source_id}
        for record in records.values():
            if set(record.parent_ids) & chosen:
                chosen.add(record.record_id)
        surfaced: dict[str, str] = {}
        for request in self.workflow.requests():
            if fact_id not in request["fact_ids"]:
                continue
            for step in self.workflow.steps(request["request_id"]):
                if step.found_by != "lineage":
                    surfaced[step.record_id] = step.found_by
            for candidate in self._candidates(request):
                if candidate["fact_id"] == fact_id:
                    surfaced[candidate["record_id"]] = "probe"
        about = {
            r["record_id"]
            for r in self.db.all("SELECT record_id FROM ground_truth WHERE fact_id=?", (fact_id,))
        }
        holds = self.catalog.holds()
        actions = {
            s.record_id: (s.action.value, s.status.value)
            for request in reversed(self.workflow.requests())
            for s in self.workflow.steps(request["request_id"])
        }
        nodes = []
        for rid, record in records.items():
            if rid not in chosen and not (rid in surfaced and rid in about):
                continue
            item = self.connectors[record.store].get(rid)
            action = actions.get(rid)
            nodes.append(
                {
                    **record.to_dict(),
                    "found_by": surfaced.get(rid, "lineage"),
                    "content": item.text if item else None,
                    "content_state": item.state if item else "gone",
                    "key_state": self.keyring.state(record.key_id) if record.key_id else None,
                    "hold": holds.get(rid),
                    "action": action[0] if action else None,
                    "action_status": action[1] if action else None,
                    "shared": len(record.parent_ids) > 1 and record.store != "backup",
                }
            )
        shown = {n["record_id"] for n in nodes}
        return {
            "fact": fact.to_dict(),
            "records": nodes,
            "edges": [
                {"from": p, "to": n["record_id"]}
                for n in nodes
                for p in n["parent_ids"]
                if p in shown
            ],
        }

    # evaluation -------------------------------------------------------------------------
    def start_evaluation(self) -> str:
        running = self.db.one(
            "SELECT job_id FROM jobs WHERE kind='evaluation' AND status IN ('queued','running')"
        )
        if running:
            return str(running["job_id"])

        def work(progress: Progress) -> None:
            body = run_benchmark(progress)
            self.workflow.save_evaluation(f"eval_{uuid.uuid4().hex[:8]}", body)

        return self.jobs.submit("evaluation", work)
