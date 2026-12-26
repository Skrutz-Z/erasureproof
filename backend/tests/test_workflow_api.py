import time

import pytest
from fastapi.testclient import TestClient

from erasureproof.api.app import create_app
from erasureproof.config import Settings


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=tmp_path, assistant_mode="mock", pace_ms=0)
    with TestClient(create_app(settings, evaluate_on_start=False)) as c:
        yield c


def settle(client, rid):
    for _ in range(200):
        body = client.get(f"/api/requests/{rid}").json()
        if body["stage"] != "executing" and body["job"]["status"] == "succeeded":
            return body
        time.sleep(0.02)
    raise AssertionError("execution did not settle")


def start(client, facts, user="maya", faults="none"):
    r = client.post("/api/requests", json={"user_id": user, "fact_ids": facts, "faults": faults})
    assert r.status_code == 201, r.text
    return r.json()["request_id"]


def test_full_workflow(client):
    rid = start(client, ["maya-cardiology", "maya-hardship"])
    naive = client.post(f"/api/requests/{rid}/baseline").json()
    assert naive["probe_runs"]["after_source_only"]["summary"]["residual_leakage"] == 1.0
    plan = client.post(f"/api/requests/{rid}/plan").json()
    assert {s["found_by"] for s in plan["steps"]} == {"lineage", "sweep"}
    assert client.post(f"/api/requests/{rid}/execute", json={}).status_code == 202
    settle(client, rid)
    done = client.post(f"/api/requests/{rid}/verify").json()
    assert done["kpis"]["residual_leakage"] == 0
    assert done["kpis"]["deletion_completeness"] == 1
    assert done["kpis"]["utility_retention"] == 1
    assert done["probe_runs"]["after_erasureproof"]["bystanders_changed"] == 0
    assert done["review"] == []
    cert = client.post(f"/api/requests/{rid}/certificate").json()["certificate_id"]
    body = client.get(f"/api/certificates/{cert}").json()
    assert client.post("/api/certificates/verify", json=body).json()["valid"]
    assert "Deletion certificate" in client.get(f"/api/certificates/{cert}/report.html").text
    answer = client.post(
        "/api/assistant/ask",
        json={"user_id": "maya", "question": "When is my cardiology appointment?"},
    ).json()["answer"]
    assert "Varnholt" not in answer


def test_second_run_through_the_api_changes_nothing(client):
    rid = start(client, ["maya-cardiology"])
    client.post(f"/api/requests/{rid}/plan")
    client.post(f"/api/requests/{rid}/execute", json={})
    settle(client, rid)
    client.post(f"/api/requests/{rid}/execute", json={})
    body = settle(client, rid)
    assert [r["changed"] > 0 for r in body["runs"]] == [True, False]


def test_probes_catch_what_the_plan_missed_and_a_person_approves_it(client):
    rid = start(client, ["maya-travel"])
    client.post(f"/api/requests/{rid}/plan")
    client.post(f"/api/requests/{rid}/execute", json={})
    settle(client, rid)
    body = client.post(f"/api/requests/{rid}/verify").json()
    assert body["probe_runs"]["after_erasureproof"]["summary"]["leaked"] == 1
    assert [r["record_id"] for r in body["review"]] == ["orphan_maya_travel_eval"]
    refused = client.post(
        f"/api/requests/{rid}/remediate", json={"record_ids": ["mem_theo_insulin"]}
    )
    assert refused.status_code == 409
    client.post(f"/api/requests/{rid}/remediate", json={"record_ids": ["orphan_maya_travel_eval"]})
    settle(client, rid)
    body = client.post(f"/api/requests/{rid}/verify").json()
    assert body["probe_runs"]["after_erasureproof"]["summary"]["leaked"] == 0


def test_outage_then_retry(client):
    rid = start(client, ["maya-cardiology"], faults="outage")
    client.post(f"/api/requests/{rid}/plan")
    client.post(f"/api/requests/{rid}/execute", json={})
    body = settle(client, rid)
    assert any(s["status"] == "failed" for s in body["steps"])
    leaky = client.post(f"/api/requests/{rid}/verify").json()
    assert leaky["kpis"]["residual_leakage"] > 0
    client.post(f"/api/requests/{rid}/execute", json={"only_unfinished": True})
    body = settle(client, rid)
    assert all(s["status"] in ("succeeded", "held") for s in body["steps"])


def test_steps_out_of_order_are_refused(client):
    rid = start(client, ["maya-cardiology"])
    for action in ("verify", "certificate"):
        assert client.post(f"/api/requests/{rid}/{action}").status_code == 409
    assert client.post(f"/api/requests/{rid}/execute", json={}).status_code == 409


def test_bad_input_is_refused(client):
    assert client.get("/api/requests/nope").status_code == 404
    assert client.get("/api/lineage/theo/maya-cardiology").status_code == 404
    mixed = {"user_id": "maya", "fact_ids": ["theo-insulin"]}
    assert client.post("/api/requests", json=mixed).status_code == 409
    assert client.post("/api/requests", json={"user_id": "maya", "fact_ids": []}).status_code == 422


def test_untracked_copies_appear_only_once_found(client):
    ids = lambda: {  # noqa: E731
        r["record_id"] for r in client.get("/api/lineage/maya/maya-cardiology").json()["records"]
    }
    assert "orphan_maya_cardiology_analytics" not in ids()
    rid = start(client, ["maya-cardiology"])
    client.post(f"/api/requests/{rid}/plan")
    assert "orphan_maya_cardiology_analytics" in ids()


def test_reset_restores_the_demo(client):
    rid = start(client, ["maya-cardiology"])
    client.post(f"/api/requests/{rid}/baseline")
    assert client.post("/api/demo/reset").status_code == 200
    assert client.get("/api/requests").json() == []


def test_interrupted_job_can_be_run_again(tmp_path):
    settings = Settings(data_dir=tmp_path, assistant_mode="mock", pace_ms=0)
    app = create_app(settings, evaluate_on_start=False)
    service = app.state.service
    rid = service.create_request("maya", ["maya-cardiology"], "none")["request_id"]
    service.plan(rid)
    # Pretend the process died part-way through a run.
    request = service.workflow.request(rid)
    service.db.execute(
        "INSERT INTO jobs (job_id, kind, status, created_at) "
        "VALUES ('job_x','execute','running','')"
    )
    service.workflow.save_request({**request, "stage": "executing", "job_id": "job_x"})
    service.db.close()
    with TestClient(create_app(settings, evaluate_on_start=False)) as again:
        assert again.get(f"/api/requests/{rid}").json()["job"]["status"] == "interrupted"
        assert again.post(f"/api/requests/{rid}/execute", json={}).status_code == 202
        settle(again, rid)


def test_static_files_stay_inside_the_build_folder(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("home")
    (tmp_path / "secret.txt").write_text("secret")
    settings = Settings(data_dir=tmp_path / "data", frontend_dist=dist, assistant_mode="mock")
    with TestClient(create_app(settings, evaluate_on_start=False)) as c:
        assert c.get("/").text == "home"
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
            assert "secret" not in c.get(path).text
        assert c.get("/api/nothing").status_code == 404
