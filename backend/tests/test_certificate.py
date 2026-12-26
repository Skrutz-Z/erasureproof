import copy
import json

import pytest

from erasureproof.certificate.html import render
from erasureproof.certificate.service import CertificateService


@pytest.fixture
def issued(service):
    r = service.create_request("maya", ["maya-cardiology", "maya-hardship"], "none")
    rid = r["request_id"]
    service.run_baseline(rid)
    service.plan(rid)
    job = service.execute(rid)["job_id"]
    service.jobs.wait(job)
    service.verify(rid)
    cert = service.certify(rid)["certificate_id"]
    return service, service.workflow.certificate(cert)


def test_round_trip_verifies(issued):
    service, cert = issued
    reloaded = json.loads(json.dumps(cert, indent=2))
    assert service.certificates.verify(reloaded)["valid"]
    assert cert["verdict"] == "cleared_with_exceptions"
    assert len(cert["exceptions"]) == 1


def test_still_verifies_after_a_browser_rewrites_the_numbers(issued):
    """JSON.stringify(JSON.parse(x)) turns 1.0 into 1."""
    service, cert = issued
    text = json.dumps(cert)
    assert ": 1.0," in text
    rewritten = json.loads(text.replace(": 1.0,", ": 1,").replace(": 0.0,", ": 0,"))
    assert service.certificates.verify(rewritten)["valid"]


def test_any_edit_is_caught(issued):
    service, cert = issued
    forged = copy.deepcopy(cert)
    forged["verification"]["leaked"] = 7
    check = service.certificates.verify(forged)
    assert not check["valid"] and not check["hash_matches"] and not check["signature_valid"]


def test_rehashing_a_forgery_does_not_help(issued):
    service, cert = issued
    body = {k: v for k, v in cert.items() if k != "integrity"}
    body["verdict"] = "cleared"
    forged = CertificateService().seal(body)
    check = service.certificates.verify(forged)
    assert check["hash_matches"] and check["signature_valid"]
    assert not check["issued_by_this_server"] and not check["valid"]


@pytest.mark.parametrize("junk", [{}, {"integrity": None}, {"integrity": {"public_key": "%%"}}])
def test_malformed_input_is_rejected_not_crashed(service, junk):
    assert not service.certificates.verify(junk)["valid"]


def test_certificate_does_not_repeat_the_erased_data(issued):
    service, cert = issued
    for text in (json.dumps(cert), render(cert)):
        for fact_id in ("maya-cardiology", "maya-hardship"):
            fact = service.catalog.fact(fact_id)
            for secret in [*fact.canaries, fact.title, fact.fact_id, "cardiology", "maya"]:
                assert secret.lower() not in text.lower()


def test_signing_key_survives_a_restart(service, tmp_path):
    again = CertificateService(service.settings.signing_key_path)
    assert again.public_key == service.certificates.public_key


def test_nothing_we_store_ourselves_keeps_the_erased_data(issued):
    """The audit trail must not become the leak. Look in every table, not just the stores."""
    service, _ = issued
    facts = [service.catalog.fact(f) for f in ("maya-cardiology", "maya-hardship")]
    canaries = [c.lower() for f in facts for c in f.canaries]
    tables = [
        r["name"] for r in service.db.all("SELECT name FROM sqlite_master WHERE type='table'")
    ]
    holding = set()
    for table in tables:
        for row in service.db.all(f"SELECT * FROM {table}"):
            text = " ".join(str(v) for v in dict(row).values()).lower()
            if any(c in text for c in canaries):
                holding.add((table, dict(row).get("record_id") or dict(row).get("fact_id")))
    assert holding == {
        ("facts", "maya-cardiology"),  # the test fixture itself
        ("facts", "maya-hardship"),
        ("store_backup", "bak_old_maya_cardiology"),  # immutable until it expires
        ("store_backup", "bak_old_maya_hardship"),
    }
