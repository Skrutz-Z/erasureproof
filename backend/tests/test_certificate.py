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
