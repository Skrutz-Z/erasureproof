import pytest

from erasureproof.evaluation.harness import run_benchmark
from erasureproof.evaluation.report import render_markdown


@pytest.fixture(scope="module")
def runs():
    return run_benchmark(), run_benchmark()


def test_results_are_reproducible(runs):
    assert runs[0]["results_digest"] == runs[1]["results_digest"]


def test_benchmark_covers_the_required_ground(runs):
    design = runs[0]["design"]
    assert design["users"] >= 3 and design["facts"] >= 30 and design["probe_kinds"] >= 10
    assert design["trials"] == design["facts"] * design["strategies"]
    assert runs[0]["control"]["sensitivity"] > 0.9


def test_strategies_rank_as_expected(runs):
    s = {x["key"]: x for x in runs[0]["strategies"]}
    assert s["source_only"]["residual_leakage"] > 0.9
    assert s["erasureproof"]["residual_leakage"] < s["lineage_only"]["residual_leakage"]
    assert s["erasureproof"]["false_positive_deletions"] == 0
    assert s["erasureproof"]["holds_violated"] == 0
    assert s["erasureproof"]["utility_retention"] == 1
    assert s["account_purge"]["utility_retention"] < 0.8


def test_known_misses_are_reported_not_hidden(runs):
    ours = next(x for x in runs[0]["strategies"] if x["key"] == "erasureproof")
    assert ours["deletion_completeness"] < 1
    assert ours["missed_records"] == ["orphan_ines_brother_log", "orphan_maya_job_log"]
    report = render_markdown(runs[0])
    assert all(r in report for r in ours["missed_records"])


def test_repeating_plans_changes_nothing(runs):
    assert runs[0]["idempotency"]["changes"] == 0
    assert runs[0]["idempotency"]["databases_altered"] == 0
