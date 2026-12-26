"""Envelope encryption that makes crypto-shredding possible.

user key (KEK)
  └─ source key (DEK), one per source statement, stored wrapped by the user key

Destroying a source key makes that one fact's ciphertext unreadable everywhere, backups
included, while the person's other data still decrypts. Destroying the user key does the
same for everything about them at once.
"""

from __future__ import annotations

import os
from hashlib import sha256

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from erasureproof.storage.database import Database
from erasureproof.storage.repository import now

HOLD_KEY_ID = "key_legal_hold_vault"


class KeyDestroyedError(Exception):
    """The key has been destroyed, so whatever it protected is unrecoverable."""


def user_key_id(user_id: str) -> str:
    return f"key_user_{user_id}"


def source_key_id(source_id: str) -> str:
    return f"key_src_{source_id}"


class KeyRing:
    def __init__(self, db: Database, *, deterministic_seed: str | None = None) -> None:
        self.db = db
        self._seed = deterministic_seed

    def _fresh(self, label: str, size: int) -> bytes:
        if self._seed is not None:  # synthetic seeding only: keeps fixtures reproducible
            return sha256(f"{self._seed}:{label}".encode()).digest()[:size]
        return os.urandom(size)

    def ensure(self, key_id: str, user_id: str, purpose: str, parent: str | None = None) -> None:
        if self.db.one("SELECT 1 FROM keys WHERE key_id=?", (key_id,)):
            return
        material = self._fresh(key_id, 32)
        if parent:
            nonce = self._fresh(key_id + ":wrap", 12)
            material = nonce + AESGCM(self._material(parent)).encrypt(
                nonce, material, key_id.encode()
            )
        self.db.execute(
            "INSERT INTO keys VALUES (?,?,?,?,?,'active',NULL)",
            (key_id, user_id, purpose, parent, material),
        )

    def _material(self, key_id: str) -> bytes:
        row = self.db.one("SELECT * FROM keys WHERE key_id=?", (key_id,))
        if row is None or row["material"] is None:
            raise KeyDestroyedError(key_id)
        blob: bytes = row["material"]
        if row["parent_key_id"]:
            parent = self._material(row["parent_key_id"])
            return AESGCM(parent).decrypt(blob[:12], blob[12:], key_id.encode())
        return blob

    def encrypt(self, key_id: str, record_id: str, text: str) -> bytes:
        nonce = self._fresh(f"{key_id}:{record_id}", 12)
        cipher = AESGCM(self._material(key_id))
        return nonce + cipher.encrypt(nonce, text.encode(), record_id.encode())

    def decrypt(self, key_id: str, record_id: str, blob: bytes) -> str | None:
        """Return the plaintext, or None when the key is gone."""
        try:
            cipher = AESGCM(self._material(key_id))
            return cipher.decrypt(blob[:12], blob[12:], record_id.encode()).decode()
        except (KeyDestroyedError, InvalidTag):
            return None

    def destroy(self, key_id: str) -> bool:
        """Erase key material for good. Returns False if it was already destroyed."""
        changed = self.db.execute(
            "UPDATE keys SET material=NULL, state='destroyed', destroyed_at=? "
            "WHERE key_id=? AND material IS NOT NULL",
            (now(), key_id),
        )
        return changed > 0

    def state(self, key_id: str) -> str:
        row = self.db.one("SELECT state FROM keys WHERE key_id=?", (key_id,))
        return row["state"] if row else "missing"
