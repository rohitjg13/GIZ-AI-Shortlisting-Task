import json

import httpx
import pytest

from backend.adapters.api import ApiAdapter


def test_api_adapter_speaks_the_openai_protocol(monkeypatch, tickets):
    monkeypatch.delenv("LLM_API_BASE_URL", raising=False)
    with pytest.raises(RuntimeError):  # no endpoint configured: fail at startup, not on the first note
        ApiAdapter()

    seen = []

    def server(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "Replaced the pickup roller, resolved."})
        draft = {"work_done": "replaced the pickup roller", "status": "resolved", "parts_to_order": ["roller"]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(draft)}}]})

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(server), **kw))
    monkeypatch.setenv("LLM_API_BASE_URL", "https://llm.example.test/v1/")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    adapter = ApiAdapter()

    assert adapter.transcribe(b"RIFF....", "note.wav") == "Replaced the pickup roller, resolved."
    draft = adapter.extract("Replaced the pickup roller, resolved.", tickets["TKT-1001"])

    stt, chat = seen
    assert str(stt.url) == "https://llm.example.test/v1/audio/transcriptions"
    assert b'name="model"\r\n\r\nwhisper-1' in stt.read() and b'filename="note.wav"' in stt.read()
    body = json.loads(chat.read())
    assert body["model"] == "some-model" and body["response_format"] == {"type": "json_object"}
    assert all(r.headers["authorization"] == "Bearer test-key" for r in seen)
    assert draft.work_done == "replaced the pickup roller" and draft.status.value == "resolved"
    assert draft.parts_to_order == []  # nothing was ordered in the note: the grounding guard drops it
