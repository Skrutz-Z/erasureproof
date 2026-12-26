"""Builds, signs and checks deletion certificates.

A certificate must not become one more copy of the data it says was erased, so people,
statements and records appear only as one-way references, and probe wording is left out.
"""

from __future__ import annotations

import base64
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from erasureproof import __version__
from erasureproof.domain.models import PlanStep, StepStatus, StoreType
from erasureproof.storage.repository import now

LIMITATIONS = [
    "This covers the connected stores only. A copy in an unconnected system would not be found.",
    "The stores here are local simulations holding synthetic data.",
    "Passing means these probes did not recover the data. It does not prove recovery impossible.",
    "Copies that were neither recorded in lineage nor resembling the statement can be missed.",
    "Model weights are out of scope. Data used in training needs separate treatment.",
    "Plaintext snapshots stay on immutable media until they expire. Restores skip them.",
    "This is technical evidence, not legal advice or a guarantee of GDPR or CCPA compliance.",
]


def _plain_numbers(value: Any) -> Any:
    """Write 1.0 as 1. JavaScript does, so a certificate must hash the same either way."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _plain_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain_numbers(v) for v in value]
    return value


def canonical(body: dict[str, Any]) -> bytes:
    return json.dumps(
        _plain_numbers(body), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class CertificateService:
    def __init__(self, key_path: Path | None = None) -> None:
        self._key = self._load(key_path)
        self.public_key = _b64(
            self._key.public_key().public_bytes(
                serialization.Encoding.Raw, serialization.PublicFormat.Raw
            )
        )

    @staticmethod
    def _load(path: Path | None) -> Ed25519PrivateKey:
        if path and path.exists():
            key = serialization.load_pem_private_key(path.read_bytes(), password=None)
            assert isinstance(key, Ed25519PrivateKey)
            return key
        key = Ed25519PrivateKey.generate()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            path.chmod(0o600)
        return key

    def build(
        self,
        certificate_id: str,
        request: dict[str, Any],
        steps: list[PlanStep],
        run: dict[str, Any],
        holds: dict[str, dict[str, Any]],
        naive: dict[str, Any] | None,
    ) -> dict[str, Any]:
        def ref(kind: str, value: str) -> str:
            return f"{kind}_{sha256(f'{certificate_id}:{value}'.encode()).hexdigest()[:12]}"

        failed = [s for s in steps if s.status not in (StepStatus.SUCCEEDED, StepStatus.HELD)]
        held = [s for s in steps if s.status is StepStatus.HELD]
        leaked = run["summary"]["leaked"]
        verdict = (
            "not_cleared" if leaked or failed else "cleared_with_exceptions" if held else "cleared"
        )
        body: dict[str, Any] = {
            "schema": "erasureproof.certificate/1",
            "certificate_id": certificate_id,
            "issued_at": now(),
            "issuer": f"ErasureProof {__version__} (local demo)",
            "verdict": verdict,
            "request": {
                "request_id": request["request_id"],
                "received_at": request["created_at"],
                "verified_at": run["created_at"],
                "subject_ref": ref("subject", request["user_id"]),
                "statement_refs": [ref("statement", f) for f in request["fact_ids"]],
                "processing_ms": round(sum(r["work_ms"] for r in request["runs"]), 1),
                "elapsed_ms": round(sum(r["wall_ms"] for r in request["runs"])),
            },
            "scope": {
                "stores_searched": [s.value for s in StoreType],
                "stores_with_copies": sorted({s.store.value for s in steps}),
            },
            "records": {
                "found": len(steps),
                "by_discovery": dict(sorted(Counter(s.found_by for s in steps).items())),
                "by_action": dict(sorted(Counter(s.action.value for s in steps).items())),
                "failed": len(failed),
                "items": [
                    {
                        "record_ref": ref("record", s.record_id),
                        "store": s.store.value,
                        "action": s.action.value,
                        "status": s.status.value,
                        "attempts": s.attempts,
                    }
                    for s in steps
                ],
            },
            "verification": {
                **run["summary"],
                "utility_retention": run["utility_summary"]["retention"],
                "utility_checks": run["utility_summary"]["checks"],
                "bystander_records_changed": run["bystanders_changed"],
                "leakage_after_source_only_deletion": (
                    naive["summary"]["residual_leakage"] if naive else None
                ),
                "probes": [
                    {
                        "kind": p["kind"],
                        "statement_ref": ref("statement", p["fact_id"]),
                        "status": p["status"],
                        "evidence_refs": [ref("record", e["record_id"]) for e in p["evidence"]],
                    }
                    for p in run["probes"]
                ],
            },
            "exceptions": [
                {
                    "record_ref": ref("record", s.record_id),
                    "store": s.store.value,
                    "matter": holds[s.record_id]["matter"].split(",")[0],
                    "review_on": holds[s.record_id]["review_on"],
                    "handling": "Sealed under a separate key. Not deleted, not agent-readable.",
                }
                for s in held
            ],
            "limitations": LIMITATIONS,
        }
        return self.seal(body)

    def seal(self, body: dict[str, Any]) -> dict[str, Any]:
        content = canonical(body)
        return {
            **body,
            "integrity": {
                "algorithm": "SHA-256 over canonical JSON, signed with Ed25519",
                "sha256": sha256(content).hexdigest(),
                "signature": _b64(self._key.sign(content)),
                "public_key": self.public_key,
            },
        }

    def verify(self, certificate: dict[str, Any]) -> dict[str, Any]:
        """Check a certificate's contents against its hash, signature and issuer."""
        body = {k: v for k, v in certificate.items() if k != "integrity"}
        integrity = certificate.get("integrity")
        if not isinstance(integrity, dict):
            integrity = {}
        content = canonical(body)
        computed = sha256(content).hexdigest()
        try:
            key = Ed25519PublicKey.from_public_bytes(
                base64.b64decode(str(integrity.get("public_key", "")), validate=True)
            )
            key.verify(base64.b64decode(str(integrity.get("signature", ""))), content)
            signature_ok = True
        except (InvalidSignature, ValueError):
            signature_ok = False
        hash_ok = computed == integrity.get("sha256")
        issuer_ok = integrity.get("public_key") == self.public_key
        return {
            "valid": hash_ok and signature_ok and issuer_ok,
            "hash_matches": hash_ok,
            "signature_valid": signature_ok,
            "issued_by_this_server": issuer_ok,
            "stated_sha256": integrity.get("sha256"),
            "computed_sha256": computed,
        }
