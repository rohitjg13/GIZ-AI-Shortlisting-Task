import pytest
from fastapi.testclient import TestClient

from backend.adapters.base import get_adapter
from backend.adapters.mock import SAMPLES_DIR, MockAdapter
from backend.app.dynamics import DynamicsClient
from backend.app.main import create_app


@pytest.fixture
def api(dynamics_http, audit) -> TestClient:
    return TestClient(create_app(MockAdapter(), DynamicsClient(http=dynamics_http), audit))


def test_end_to_end_with_sample_recording(api):
    assert api.get("/health").json() == {"status": "ok", "model_backend": "mock"}
    assert len(api.get("/tickets").json()) == 10
    sid = api.post("/sessions", json={"ticket_id": "TKT-1004"}).json()["id"]
    wav = api.get("/samples/tkt1004_contradictions.wav").content
    s = api.post(f"/sessions/{sid}/audio", files={"file": ("note.wav", wav, "audio/wav")}).json()
    assert s["state"] == "NEEDS_FOLLOWUP" and "extracted" not in s  # the model-output cache stays server-side
    assert [q["id"] for q in s["questions"]] == ["resolved_but_parts_to_order", "device_mismatch"]
    s = api.post(f"/sessions/{sid}/answer", json={"text": "Pending parts, the connector is on order."}).json()
    s = api.post(f"/sessions/{sid}/answer", json={"text": "It was the AP3, my mistake."}).json()
    assert s["state"] == "READY_FOR_REVIEW" and s["draft"]["status"] == "pending_parts"
    assert api.post(f"/sessions/{sid}/approve", json={}).json()["state"] == "APPROVED"
    s = api.post(f"/sessions/{sid}/write-back").json()
    assert s["state"] == "WRITTEN_BACK"
    audit = api.get("/audit", params={"ticket_id": "TKT-1004"}).json()
    assert [e["method"] for e in audit] == ["POST", "PATCH"]


def test_wrong_state_returns_409_and_unknown_session_404(api):
    sid = api.post("/sessions", json={"ticket_id": "TKT-1001"}).json()["id"]
    assert api.post(f"/sessions/{sid}/approve").status_code == 409
    assert api.get("/sessions/nope").status_code == 404


def test_sample_listing_does_not_expose_transcripts(api):
    samples = api.get("/samples").json()
    assert len(samples) == 6 and all(set(s) == {"file", "ticket_id", "title"} for s in samples)
    assert api.get("/samples/manifest.json").status_code == 404


def test_mock_transcribes_every_bundled_sample(notes):
    adapter = MockAdapter()
    for stem, transcript in notes.items():
        assert adapter.transcribe((SAMPLES_DIR / f"{stem}.wav").read_bytes()) == transcript


def test_model_backend_is_chosen_by_env(monkeypatch):
    monkeypatch.setenv("MODEL_BACKEND", "mock")
    assert get_adapter().name == "mock"
    monkeypatch.setenv("MODEL_BACKEND", "local")
    assert get_adapter().name == "local"  # loads models lazily, so no download here
    monkeypatch.setenv("MODEL_BACKEND", "api")
    monkeypatch.delenv("LLM_API_BASE_URL", raising=False)
    with pytest.raises(RuntimeError):
        get_adapter()
    monkeypatch.setenv("MODEL_BACKEND", "gpt")
    with pytest.raises(ValueError):
        get_adapter()
