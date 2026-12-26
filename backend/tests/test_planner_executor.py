import pytest

from erasureproof.connectors.base import ResurrectionBlockedError
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.domain.models import Action, StepStatus, StoreType
from erasureproof.evaluation.strategies import make_plan, run_plan
from erasureproof.executor.executor import MAX_ATTEMPTS, Executor
from erasureproof.executor.faults import FaultInjector
from erasureproof.metrics.metrics import capture


def action_for(steps):
    return {s.record_id: s.action for s in steps}


def state(db):
    return {k: (i.state, i.text) for k, i in capture(ConnectorRegistry.local(db)).items()}


def test_each_kind_of_record_gets_the_right_action(db, cardiology):
    actions = action_for(make_plan(db, "r", [cardiology]))
    expected = {
        "conv_maya_cardiology": Action.HARD_DELETE,
        "mem_maya_cardiology": Action.HARD_DELETE,
        "prof_maya_cardiology": Action.TOMBSTONE,
        "sum_maya_1": Action.REGENERATE_SUMMARY,
        "vec_sum_maya_1": Action.REINDEX_VECTOR,
        "vec_mem_maya_cardiology": Action.VECTOR_DELETE,
        "edge_maya_cardiology": Action.GRAPH_REMOVE,
        "node_maya_rivergate": Action.RETAIN_SHARED,
        "cache_maya_cardiology": Action.CACHE_PURGE,
        "log_trace_maya_cardiology": Action.REDACT_LOG,
        "log_prompt_maya_cardiology": Action.CRYPTO_SHRED,
        "ana_maya_cardiology": Action.SUPPRESS_EXPORT,
        "eval_maya_cardiology": Action.REMOVE_EVAL,
        "bak_enc_maya_cardiology": Action.CRYPTO_SHRED,
        "bak_old_maya_cardiology": Action.RESTORE_TOMBSTONE,
    }
    assert {k: actions[k] for k in expected} == expected


def test_dependencies_always_point_backwards(db, cardiology, hardship):
    steps = make_plan(db, "r", [cardiology, hardship])
    position = {s.step_id: s.seq for s in steps}
    assert all(position[d] < s.seq for s in steps for d in s.depends_on)
    holds = {s.step_id for s in steps if s.action is Action.LEGAL_HOLD}
    shreds = [s for s in steps if s.action is Action.CRYPTO_SHRED]
    assert holds and all(holds <= set(s.depends_on) for s in shreds)


def test_shared_summary_keeps_other_facts(db, cardiology):
    run_plan(db, "r", [cardiology], make_plan(db, "r", [cardiology]))
    connectors = ConnectorRegistry.local(db)
    summary = connectors[StoreType.SUMMARY].get("sum_maya_1").text
    assert "Marrowfield" not in summary and "Pellwater" in summary
    assert connectors[StoreType.VECTOR].get("vec_sum_maya_1").text == summary
    assert connectors[StoreType.GRAPH].get("node_maya_rivergate") is not None


def test_summary_is_removed_when_nothing_is_left_to_say(db, catalog):
    facts = catalog.facts("maya")[:5]
    run_plan(db, "r", facts, make_plan(db, "r", facts))
    connectors = ConnectorRegistry.local(db)
    assert connectors[StoreType.SUMMARY].get("sum_maya_1") is None
    assert connectors[StoreType.VECTOR].get("vec_sum_maya_1") is None


def test_running_twice_changes_nothing(db, cardiology, hardship):
    facts = [cardiology, hardship]
    steps = make_plan(db, "r", facts)
    run_plan(db, "r", facts, steps)
    first = state(db)
    run_plan(db, "r", facts, steps)
    assert state(db) == first
    assert not any(s.changed for s in steps)
    assert all(s.status in (StepStatus.SUCCEEDED, StepStatus.HELD) for s in steps)


def test_erased_records_cannot_be_written_back(db, cardiology):
    run_plan(db, "r", [cardiology], make_plan(db, "r", [cardiology]))
    for store, rid in (
        (StoreType.MEMORY, "mem_maya_cardiology"),
        (StoreType.PROFILE, "prof_maya_cardiology"),
        (StoreType.CACHE, "cache_maya_cardiology"),
    ):
        with pytest.raises(ResurrectionBlockedError):
            ConnectorRegistry.local(db)[store].put(rid, "maya", "back again")


def executor(db, catalog, facts, mode):
    from erasureproof.connectors.base import ApplyContext
    from erasureproof.crypto.keyring import KeyRing

    ctx = ApplyContext("r", catalog, KeyRing(db), frozenset(f.source_id for f in facts))
    return Executor(db, ConnectorRegistry.local(db), ctx, faults=FaultInjector(mode))


def test_transient_faults_are_retried(db, catalog, cardiology):
    steps = make_plan(db, "r", [cardiology])
    executor(db, catalog, [cardiology], "transient").run(steps)
    assert {s.store for s in steps if s.attempts == 2} == {StoreType.VECTOR, StoreType.CACHE}
    assert all(s.status in (StepStatus.SUCCEEDED, StepStatus.HELD) for s in steps)


def test_outage_fails_that_store_and_a_later_run_recovers(db, catalog, cardiology):
    steps = make_plan(db, "r", [cardiology])
    executor(db, catalog, [cardiology], "outage").run(steps)
    failed = [s for s in steps if s.status is StepStatus.FAILED]
    assert {s.store for s in failed} == {StoreType.ANALYTICS}
    assert all(s.attempts == MAX_ATTEMPTS for s in failed)
    assert ConnectorRegistry.local(db)[StoreType.ANALYTICS].get("ana_maya_cardiology")
    done = {s.step_id for s in steps if s.status is not StepStatus.FAILED}
    executor(db, catalog, [cardiology], "none").run(failed, finished=done)
    assert all(s.status is StepStatus.SUCCEEDED for s in failed)


def test_a_failed_hold_blocks_key_destruction(db, catalog, hardship):
    steps = make_plan(db, "r", [hardship])
    db.execute("DELETE FROM store_log WHERE record_id='log_trace_maya_hardship'")
    executor(db, catalog, [hardship], "none").run(steps)
    by_id = {s.record_id: s for s in steps}
    assert by_id["log_trace_maya_hardship"].status is StepStatus.FAILED
    assert by_id["bak_enc_maya_hardship"].status is StepStatus.BLOCKED
    assert ConnectorRegistry.local(db)[StoreType.BACKUP].get("bak_enc_maya_hardship").text
