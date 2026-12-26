import pytest

from erasureproof.connectors.registry import ConnectorRegistry
from erasureproof.crypto.keyring import KeyDestroyedError, KeyRing, source_key_id, user_key_id
from erasureproof.domain.models import StoreType


def read(db, store, record_id):
    return ConnectorRegistry.local(db)[store].get(record_id)


def test_destroying_a_source_key_kills_only_that_fact(db):
    assert "Varnholt" in read(db, StoreType.BACKUP, "bak_enc_maya_cardiology").text
    ring = KeyRing(db)
    assert ring.destroy(source_key_id("conv_maya_cardiology"))
    for store, rid in (
        (StoreType.BACKUP, "bak_enc_maya_cardiology"),
        (StoreType.LOG, "log_prompt_maya_cardiology"),
    ):
        item = read(db, store, rid)
        assert item.state == "unreadable" and item.text is None
    assert "Oren Falk" in read(db, StoreType.BACKUP, "bak_enc_maya_dentist").text


def test_destroying_the_user_key_kills_everything_encrypted_for_them(db):
    KeyRing(db).destroy(user_key_id("maya"))
    connectors = ConnectorRegistry.local(db)
    encrypted = [i for c in connectors for i in c.items() if i.key_id]
    assert all(i.text is None for i in encrypted if i.user_id == "maya")
    assert all(i.text for i in encrypted if i.user_id != "maya")


def test_destroy_is_idempotent_and_final(db):
    ring, key = KeyRing(db), source_key_id("conv_maya_cardiology")
    assert ring.destroy(key)
    assert not ring.destroy(key)
    assert ring.state(key) == "destroyed"
    with pytest.raises(KeyDestroyedError):
        ring.encrypt(key, "x", "text")
    ring.ensure(key, "maya", "source")  # must not quietly mint a replacement
    assert ring.state(key) == "destroyed"


def test_ciphertext_is_bound_to_its_record(db):
    ring, key = KeyRing(db), source_key_id("conv_maya_cardiology")
    blob = ring.encrypt(key, "record_a", "secret")
    assert ring.decrypt(key, "record_a", blob) == "secret"
    assert ring.decrypt(key, "record_b", blob) is None
