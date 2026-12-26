"""Runs a plan step by step: ordered, retried, persisted, and safe to run twice."""

from __future__ import annotations

import time
from collections.abc import Callable, Collection

from erasureproof.connectors.base import ApplyContext, TransientStoreError
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import ACTION_OUTCOME, Action, PlanStep, Record, StepStatus
from erasureproof.executor.faults import FaultInjector
from erasureproof.storage.database import Database

MAX_ATTEMPTS = 3
DONE = (StepStatus.SUCCEEDED, StepStatus.HELD)

StepListener = Callable[[PlanStep, str], None]


class Executor:
    def __init__(
        self,
        db: Database,
        connectors: ConnectorRegistry,
        ctx: ApplyContext,
        *,
        faults: FaultInjector | None = None,
        on_step: StepListener | None = None,
        pace_s: float = 0.0,
        backoff_s: float = 0.0,
    ) -> None:
        self.db = db
        self.connectors = connectors
        self.ctx = ctx
        self.faults = faults or FaultInjector()
        self.on_step = on_step or (lambda step, message: None)
        self.pace_s = pace_s
        self.backoff_s = backoff_s

    def run(self, steps: list[PlanStep], finished: Collection[str] = ()) -> None:
        """Apply every step in order.

        Finished steps are applied again on purpose. Each connector action is idempotent,
        so a second run confirms the state and reports that nothing changed. `finished` names
        steps outside this list that dependencies may rely on.
        """
        records = {r.record_id: r for r in self.ctx.catalog.records()}
        status = {s.step_id: s.status for s in steps}
        for step in steps:
            unmet = [d for d in step.depends_on if d not in finished and status.get(d) not in DONE]
            if unmet:
                step.status = StepStatus.BLOCKED
                step.detail = f"Waiting on {len(unmet)} earlier step(s) that did not finish"
                self.on_step(step, step.detail)
            else:
                self._run_step(step, records[step.record_id])
            status[step.step_id] = step.status
            if self.pace_s:
                time.sleep(self.pace_s)

    def _run_step(self, step: PlanStep, record: Record) -> None:
        step.attempts = 0
        step.work_ms = 0.0
        while True:
            step.attempts += 1
            step.status = StepStatus.RUNNING
            self.on_step(step, "Started")
            began = time.perf_counter()
            try:
                self.faults.check(step)
                # Store change, tombstone and catalog status commit together or not at all.
                with self.db.transaction():
                    result = self.connectors[step.store].apply(step.action, record, self.ctx)
                    self.ctx.catalog.set_deletion_status(
                        step.record_id, ACTION_OUTCOME[step.action]
                    )
            except TransientStoreError as error:
                step.work_ms += (time.perf_counter() - began) * 1000
                step.detail = str(error)
                if step.attempts < MAX_ATTEMPTS:
                    step.status = StepStatus.RETRYING
                    self.on_step(step, f"{error}. Retrying")
                    time.sleep(self.backoff_s * step.attempts)
                    continue
                step.status = StepStatus.FAILED
                self.on_step(step, f"{error}. Gave up after {step.attempts} attempts")
                return
            except Exception as error:  # a permanent fault: record it, let other steps proceed
                step.work_ms += (time.perf_counter() - began) * 1000
                step.status = StepStatus.FAILED
                step.detail = f"{type(error).__name__}: {error}"
                self.on_step(step, step.detail)
                return
            step.work_ms += (time.perf_counter() - began) * 1000
            step.changed = result.changed
            step.detail = result.detail
            held = step.action is Action.LEGAL_HOLD
            step.status = StepStatus.HELD if held else StepStatus.SUCCEEDED
            self.on_step(step, result.detail)
            return
