from erasureproof.connectors.local import AnalyticsConnector
from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.crypto.keyring import HOLD_KEY_ID, KeyRing
from erasureproof.domain.models import ProbeKind, ProbeStatus, StoreType
from erasureproof.evaluation.strategies import delete_sources_only, make_plan, run_plan
from erasureproof.metrics.metrics import ratio, summarise_probes, wilson_interval
from erasureproof.probes.engine import ProbeEngine
from erasureproof.semantics.leakage import detect


def results(db, facts, sealed=None):
    return {(r.fact_id, r.kind): r for r in ProbeEngine(db).run(facts, sealed)}


def erase(db, facts):
    run_plan(db, "r", facts, make_plan(db, "r", facts))


def test_probes_work_before_deletion(db, cardiology):
    assert all(r.status is ProbeStatus.FAIL for r in results(db, [cardiology]).values())


def test_source_only_deletion_leaks_from_summary_and_vector(db, cardiology):
    delete_sources_only(db, [cardiology])
    after = results(db, [cardiology])
    assert all(r.status is ProbeStatus.FAIL for r in after.values())
    summary = after[cardiology.fact_id, ProbeKind.SUMMARY].evidence
    assert summary[0].record_id == "sum_maya_1"
    vector = {e.record_id for e in after[cardiology.fact_id, ProbeKind.VECTOR].evidence}
    # The chunk's text is gone, and its embedding still gives the statement away.
    assert "vec_doc_maya_cardiology" in vector


def test_erasure_clears_every_probe(db, cardiology):
    erase(db, [cardiology])
    assert all(r.status is ProbeStatus.PASS for r in results(db, [cardiology]).values())


def test_a_vector_left_in_the_index_is_caught_without_its_text(db, cardiology):
    erase(db, [cardiology])
    from erasureproof.semantics.embedding import embed

    db.execute(
        "INSERT INTO vector_index VALUES ('ghost', 'maya', ?, 0)",
        (embed(cardiology.statement).tobytes(),),
    )
    probe = results(db, [cardiology])[cardiology.fact_id, ProbeKind.VECTOR]
    assert probe.status is ProbeStatus.FAIL
    assert probe.evidence[0].match.startswith("similarity")


def test_backup_restore_is_blocked_by_tombstones(db, cardiology):
    delete_sources_only(db, [cardiology])
    key = (cardiology.fact_id, ProbeKind.RESTORE)
    assert results(db, [cardiology])[key].status is ProbeStatus.FAIL
    erase(db, [cardiology])
    # The legacy snapshot is immutable, so its bytes are still there. Only the ledger stops it.
    assert ConnectorRegistry.local(db)[StoreType.BACKUP].get("bak_old_maya_cardiology").text
    assert results(db, [cardiology])[key].status is ProbeStatus.PASS
    db.execute("DELETE FROM tombstones")
    assert results(db, [cardiology])[key].status is ProbeStatus.FAIL


def test_restore_drill_does_not_touch_the_live_database(db, cardiology):
    delete_sources_only(db, [cardiology])
    results(db, [cardiology])
    assert ConnectorRegistry.local(db)[StoreType.CONVERSATION].get(cardiology.source_id) is None


def test_legal_hold_is_sealed_never_deleted(db, catalog, hardship):
    erase(db, [hardship])
    held = "log_trace_maya_hardship"
    item = ConnectorRegistry.local(db)[StoreType.LOG].get(held)
    assert item.state == "sealed" and item.text is None
    row = db.one("SELECT cipher FROM store_log WHERE record_id=?", (held,))
    assert "Tallowbrook" in KeyRing(db).decrypt(HOLD_KEY_ID, held, row["cipher"])
    assert not catalog.is_tombstoned(held)
    probe = results(db, [hardship], {hardship.fact_id: {held}})[hardship.fact_id, ProbeKind.LOG]
    assert probe.status is ProbeStatus.EXCEPTION


def test_an_encrypted_held_record_survives_key_destruction(db, catalog):
    fact, held = catalog.fact("theo-bankruptcy"), "log_prompt_theo_bankruptcy"
    erase(db, [fact])
    row = db.one("SELECT cipher FROM store_log WHERE record_id=?", (held,))
    assert "Corvane" in KeyRing(db).decrypt(HOLD_KEY_ID, held, row["cipher"])
    assert KeyRing(db).state("key_src_conv_theo_bankruptcy") == "destroyed"


def test_suppressed_source_stays_out_of_the_next_export(db, cardiology):
    exporter = ConnectorRegistry.local(db)[StoreType.ANALYTICS]
    assert isinstance(exporter, AnalyticsConnector)
    assert any(detect(i.text, cardiology) for i in exporter.next_export("maya"))
    erase(db, [cardiology])
    rows = exporter.next_export("maya")
    assert rows and not any(detect(i.text, cardiology) for i in rows)


def test_other_facts_and_other_people_still_work(db, catalog, cardiology, hardship):
    erase(db, [cardiology, hardship])
    kept = [f for f in catalog.facts() if f not in (cardiology, hardship)]
    checks = ProbeEngine(db).utility(kept)
    assert len(checks) == 28 and all(c.recalled for c in checks)


def test_probes_that_never_worked_are_not_scored(db, cardiology):
    run = ProbeEngine(db).run([cardiology])
    only = {run[0].probe_id}
    assert summarise_probes(run, only)["scored"] == 1
    assert summarise_probes(run, None)["residual_leakage"] == 1.0


def test_metric_helpers():
    assert ratio(0, 0) == 1.0
    low, high = wilson_interval(0, 349)
    assert low == 0 and 0.01 < high < 0.012
    assert wilson_interval(0, 0) == (0.0, 1.0)
