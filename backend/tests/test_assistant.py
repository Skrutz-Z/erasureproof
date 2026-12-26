from types import SimpleNamespace

import pytest

from erasureproof.assistant.models import NO_ANSWER, ClaudeModel, MockModel, build_model


def test_mock_only_repeats_its_notes():
    assert MockModel().answer("q", []) == NO_ANSWER
    assert "abc" in MockModel().answer("q", ["abc"])


def test_claude_adapter_sends_notes_and_reads_text():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=" Hello. ")])

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    assert ClaudeModel("some-model", client).answer("Who?", ["note one"]) == "Hello."
    assert sent["model"] == "some-model" and "note one" in sent["messages"][0]["content"]


def test_claude_mode_without_a_key_fails_loudly(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        build_model("claude", "some-model")
    with pytest.raises(ValueError):
        build_model("other", "some-model")
