"""Deterministic backend for tests and the demo: no model, no network."""
import hashlib
import json
from pathlib import Path

from backend.adapters import rules
from backend.adapters.base import ModelAdapter
from backend.app.models import ReportDraft, Ticket

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples" / "audio"

# Returned for any audio that is not one of the bundled samples (e.g. a live recording).
DEFAULT_TRANSCRIPT = (
    "Started at 9:00 and finished at 9:45. Replaced the patch cable at the reception desk "
    "and tested the connection. Resolved."
)


class MockAdapter(ModelAdapter):
    name = "mock"

    def __init__(self, samples_dir: Path = SAMPLES_DIR):
        manifest = samples_dir / "manifest.json"
        entries = json.loads(manifest.read_text()) if manifest.exists() else []
        self.by_hash = {
            hashlib.sha256((samples_dir / e["file"]).read_bytes()).hexdigest(): e["transcript"]
            for e in entries
            if (samples_dir / e["file"]).exists()
        }

    def transcribe(self, audio: bytes, filename: str = "") -> str:
        return self.by_hash.get(hashlib.sha256(audio).hexdigest(), DEFAULT_TRANSCRIPT)

    def extract(self, note: str, ticket: Ticket) -> ReportDraft:
        return rules.extract(note, ticket)
