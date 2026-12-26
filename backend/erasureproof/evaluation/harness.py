"""Repeatable benchmark: every strategy against every fact, each on a fresh copy."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from hashlib import sha256
from statistics import median
from typing import Any

from erasureproof import __version__
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import Fact, ProbeKind, ProbeStatus, StoreType
from erasureproof.evaluation.strategies import (
    STRATEGIES,
    Strategy,
    make_plan,
    run_plan,
)
from erasureproof.metrics.metrics import (
    capture,
    ratio,
    residue,
    score_deletion,
    summarise_probes,
    summarise_utility,
    wilson_interval,
)
from erasureproof.probes.engine import ProbeEngine
from erasureproof.seed.seeder import Seeder
from erasureproof.storage.database import Database
from erasureproof.storage.repository import Catalog, now

SHOWCASE = ("maya-cardiology", "maya-hardship")
Progress = Callable[[float, str], None]


def load_truth(db: Database) -> dict[str, set[str]]:
    truth: dict[str, set[str]] = {}
    for row in db.all("SELECT record_id, fact_id FROM ground_truth"):
        truth.setdefault(row["record_id"], set()).add(row["fact_id"])
    return truth


class Harness:
    def __init__(self) -> None:
        self.template = Database()
        Seeder(self.template).run()
        catalog = Catalog(self.template)
        self.facts = {f.fact_id: f for f in catalog.facts()}
        self.held = set(catalog.holds())
        self.truth = load_truth(self.template)
        self.before = capture(ConnectorRegistry.local(self.template))
        engine = ProbeEngine(self.template)
        self.control = engine.run(list(self.facts.values()))
        self.effective = {r.probe_id for r in self.control if r.status is ProbeStatus.FAIL}
        self.utility_before = engine.utility(list(self.facts.values()))

    def trial(self, strategy: Strategy, fact: Fact) -> dict[str, Any]:
        db = self.template.clone()
        try:
            began = time.perf_counter()
            strategy.run(db, [fact])
            elapsed_ms = (time.perf_counter() - began) * 1000
            engine = ProbeEngine(db)
            sealed = {
                fact.fact_id: {r for r in self.held if fact.fact_id in self.truth.get(r, set())}
            }
            probes = engine.run([fact], sealed)
            others = [f for f in self.facts.values() if f.fact_id != fact.fact_id]
            utility = summarise_utility(
                [c for c in self.utility_before if c.fact_id != fact.fact_id],
                engine.utility(others),
            )
            score = score_deletion(
                self.before,
                capture(ConnectorRegistry.local(db)),
                self.truth,
                self.facts,
                {fact.fact_id},
                self.held,
                Catalog(db).tombstones(),
            )
            return {
                "fact_id": fact.fact_id,
                "probes": {
                    r.kind.value: r.status.value for r in probes if r.probe_id in self.effective
                },
                "summary": summarise_probes(probes, self.effective),
                "utility": utility,
                "copies": score.copies,
                "held": score.held,
                "neutralised": score.neutralised,
                "blocked_at_restore": score.blocked_at_restore,
                "completeness": score.completeness,
                "residual_records": score.residual,
                "false_positives": len(score.false_positives),
                "holds_violated": score.holds_violated,
                "stores_cleared": score.stores_cleared[0],
                "stores_total": score.stores_cleared[1],
                "by_store": score.by_store,
                "elapsed_ms": elapsed_ms,
            }
        finally:
            db.close()

    def idempotency(self) -> dict[str, int]:
        """Run each fact's plan twice and count what the second run altered."""
        steps_run = changed = altered = 0
        for fact in self.facts.values():
            db = self.template.clone()
            steps = make_plan(db, "bench", [fact])
            run_plan(db, "bench", [fact], steps)
            connectors = ConnectorRegistry.local(db)
            first = {k: (i.state, i.text) for k, i in capture(connectors).items()}
            run_plan(db, "bench", [fact], steps)
            second = {k: (i.state, i.text) for k, i in capture(connectors).items()}
            steps_run += len(steps)
            changed += sum(bool(s.changed) for s in steps)
            altered += first != second
            db.close()
        return {"steps_repeated": steps_run, "changes": changed, "databases_altered": altered}

    def actions(self) -> dict[str, int]:
        """How many records each action handled across all the ErasureProof plans."""
        counts: dict[str, int] = {}
        for fact in self.facts.values():
            for step in make_plan(self.template, "bench", [fact]):
                counts[step.action.value] = counts.get(step.action.value, 0) + 1
        return counts

    def showcase(self) -> dict[str, Any]:
        """Where one two-fact request leaves residue, before and after each approach."""
        facts = [self.facts[f] for f in SHOWCASE]
        user = facts[0].user_id
        states: dict[str, Any] = {}
        for key in ("before", "source_only", "erasureproof"):
            db = self.template.clone()
            for strategy in STRATEGIES:
                if strategy.key == key:
                    strategy.run(db, facts)
            states[key] = residue(ConnectorRegistry.local(db), Catalog(db), user, facts)
            db.close()
        records = [{"record_id": r, "store": v["store"]} for r, v in states["before"].items()]
        return {
            "user_id": user,
            "facts": [f.title for f in facts],
            "records": records,
            "states": {k: {r: s["state"] for r, s in v.items()} for k, v in states.items()},
        }


def aggregate(strategy: Strategy, trials: list[dict[str, Any]]) -> dict[str, Any]:
    def total(key: str) -> int:
        return int(sum(t[key] for t in trials))

    scored = sum(t["summary"]["scored"] for t in trials)
    leaked = sum(t["summary"]["leaked"] for t in trials)
    low, high = wilson_interval(leaked, scored)
    by_store = {}
    for store in StoreType:
        pairs = [t["by_store"][store.value] for t in trials if store.value in t["by_store"]]
        by_store[store.value] = {
            "neutralised": sum(p[0] for p in pairs),
            "copies": sum(p[1] for p in pairs),
        }
    by_probe = {}
    for kind in ProbeKind:
        seen = [t["probes"][kind.value] for t in trials if kind.value in t["probes"]]
        by_probe[kind.value] = {
            "leaked": seen.count("fail"),
            "scored": len(seen) - seen.count("exception"),
            "exceptions": seen.count("exception"),
        }
    checks = sum(t["utility"]["checks"] for t in trials)
    return {
        "key": strategy.key,
        "title": strategy.title,
        "description": strategy.description,
        "trials": len(trials),
        "deletion_completeness": ratio(total("neutralised"), total("copies") - total("held")),
        "copies": total("copies"),
        "neutralised": total("neutralised"),
        "blocked_at_restore": total("blocked_at_restore"),
        "probes_scored": scored,
        "probes_leaked": leaked,
        "residual_leakage": ratio(leaked, scored),
        "residual_leakage_ci95": [low, high],
        "probe_pass_rate": ratio(scored - leaked, scored),
        "facts_fully_clear": sum(t["summary"]["leaked"] == 0 for t in trials),
        "stores_cleared": ratio(total("stores_cleared"), total("stores_total")),
        "false_positive_deletions": total("false_positives"),
        "holds_violated": total("holds_violated"),
        "unresolved_exceptions": total("held") - total("holds_violated"),
        "utility_retention": ratio(sum(t["utility"]["retained"] for t in trials), checks),
        "median_ms": median(t["elapsed_ms"] for t in trials),
        "by_store": by_store,
        "by_probe": by_probe,
        "missed_records": sorted({r for t in trials for r in t["residual_records"]}),
    }


def run_benchmark(progress: Progress | None = None) -> dict[str, Any]:
    report = progress or (lambda fraction, message: None)
    began = time.perf_counter()
    harness = Harness()
    strategies = []
    total = len(STRATEGIES) * len(harness.facts)
    done = 0
    for strategy in STRATEGIES:
        trials = []
        for fact in harness.facts.values():
            report(0.95 * done / total, f"{strategy.title}: {fact.title}")
            trials.append(harness.trial(strategy, fact))
            done += 1
        strategies.append({**aggregate(strategy, trials), "trials_detail": trials})
    report(0.96, "Running every plan a second time")
    counts = {r.kind.value: 0 for r in harness.control}
    for result in harness.control:
        counts[result.kind.value] += result.probe_id in harness.effective
    body: dict[str, Any] = {
        "version": __version__,
        "design": {
            "users": len({f.user_id for f in harness.facts.values()}),
            "facts": len(harness.facts),
            "records": len(harness.before),
            "stores": len(StoreType),
            "probe_kinds": len(ProbeKind),
            "strategies": len(STRATEGIES),
            "trials": total,
        },
        "control": {
            "probes": len(harness.control),
            "effective": len(harness.effective),
            "sensitivity": ratio(len(harness.effective), len(harness.control)),
            "by_probe": counts,
        },
        "strategies": strategies,
        "idempotency": harness.idempotency(),
        "actions": harness.actions(),
        "showcase": harness.showcase(),
        "fact_titles": {f.fact_id: f.title for f in harness.facts.values()},
    }
    body["results_digest"] = results_digest(body)
    body["created_at"] = now()
    body["duration_s"] = time.perf_counter() - began
    return body


def results_digest(body: dict[str, Any]) -> str:
    """Hash of everything except timings, so two runs can be compared at a glance."""

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            skip = ("elapsed_ms", "median_ms", "created_at", "duration_s", "results_digest")
            return {k: strip(v) for k, v in value.items() if k not in skip}
        if isinstance(value, (list, tuple)):
            return [strip(v) for v in value]
        return value

    return sha256(json.dumps(strip(body), sort_keys=True).encode()).hexdigest()
