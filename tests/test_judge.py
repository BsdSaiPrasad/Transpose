import io
import json
import urllib.error

import pytest

from transpose_playlists import judge

SONGS = [{"song": f"s{n}", "title": "T", "artist": "A", "album": "B", "seconds": 1,
          "options": [{"id": f"v{n}a", "title": "T", "artist": "A", "album": "B", "seconds": 1, "why": []}] * 2} for n in range(12)]


def answer(monkeypatch, *contents):
    sent, replies = [], list(contents)

    def urlopen(request, timeout):
        sent.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": reply}}]}).encode())
    monkeypatch.setattr(judge.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(judge.time, "sleep", lambda s: None)
    return sent


def error(code, **headers):
    return urllib.error.HTTPError("u", code, "", headers, None)


def test_only_offered_options_are_accepted(monkeypatch):
    sent = answer(monkeypatch, '{"answers":[{"song":0,"option":1},{"song":1,"option":null},{"song":2,"option":9},{"song":77,"option":0},{"song":true,"option":0},"x"]}', "nonsense")
    assert judge.suggest("Groq", "gsk_12345", SONGS) == {"s0": "v0a"}
    assert [r.full_url for r in sent] == ["https://api.groq.com/openai/v1/chat/completions"] * 2


@pytest.mark.parametrize("service,host", [("Gemini", "generativelanguage.googleapis.com"), ("OpenRouter", "openrouter.ai"), ("OpenAI", "api.openai.com")])
def test_each_service_gets_its_own_key(monkeypatch, service, host):
    sent = answer(monkeypatch, 'Sure: {"answers":[{"song":0,"option":0}]}')
    assert judge.suggest(service, "key-12345", SONGS[:1]) == {"s0": "v0a"}
    assert sent[0].host == host and sent[0].get_header("Authorization") == "Bearer key-12345"


def test_anthropic_uses_its_own_format(monkeypatch):
    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        return io.BytesIO(json.dumps({"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": '{"answers":[{"song":0,"option":0}]}'}]}).encode())
    monkeypatch.setattr(judge.urllib.request, "urlopen", urlopen)
    assert judge.suggest("Anthropic", "sk-ant-12345", SONGS[:1]) == {"s0": "v0a"}
    body = json.loads(sent[0].data)
    assert sent[0].host == "api.anthropic.com" and sent[0].get_header("X-api-key") == "sk-ant-12345"
    assert not sent[0].has_header("Authorization") and "temperature" not in body


def test_key_for_another_service_is_not_sent(monkeypatch):
    sent = answer(monkeypatch)
    with pytest.raises(judge.JudgeError, match="Groq"):
        judge.suggest("OpenAI", "gsk_12345", SONGS)
    assert not sent


def test_waits_for_the_free_limit(monkeypatch):
    answer(monkeypatch, error(429, **{"Retry-After": "2"}), '{"answers":[]}')
    assert judge.suggest("Groq", "gsk_12345", SONGS[:1]) == {}


@pytest.mark.parametrize("key,replies", [("", []), ("gsk_ü12345", []), ("gsk_12345", [error(401)]), ("gsk_12345", [error(429)] * 4), ("gsk_12345", [OSError()] * 4)])
def test_failures_are_explained(monkeypatch, key, replies):
    answer(monkeypatch, *replies)
    with pytest.raises(judge.JudgeError):
        judge.suggest("Groq", key, SONGS[:1])
