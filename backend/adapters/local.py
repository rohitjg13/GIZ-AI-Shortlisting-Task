"""Fully local backend: faster-whisper for speech, Ollama for extraction."""
import io
import os

import httpx

from backend.adapters.base import ModelAdapter
from backend.adapters.llm import build_messages, parse_draft
from backend.app.models import ReportDraft, Ticket

STYLE_PROMPT = "IT service visit note. Started at 8:45, finished at 10:50. Replaced the power supply. Resolved."


class LocalAdapter(ModelAdapter):
    name = "local"

    def __init__(self):
        self.whisper_size = os.getenv("WHISPER_MODEL", "base")
        self.ollama_url = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")
        self.model = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
        self._whisper = None

    def transcribe(self, audio: bytes, filename: str = "") -> str:
        if self._whisper is None:  # loaded on first use: optional dependency, ~150 MB for "base"
            from faster_whisper import WhisperModel
            self._whisper = WhisperModel(self.whisper_size, device="cpu", compute_type="int8")
        segments, _ = self._whisper.transcribe(
            io.BytesIO(audio), beam_size=1, vad_filter=True,
            initial_prompt=STYLE_PROMPT,  # biases whisper towards "8:45" instead of "845"
        )
        return " ".join(s.text.strip() for s in segments).strip()

    def extract(self, note: str, ticket: Ticket) -> ReportDraft:
        r = httpx.post(
            f"{self.ollama_url}/api/chat",
            json={
                "model": self.model,
                "messages": build_messages(note, ticket),
                "stream": False,
                "format": "json",
                "options": {"temperature": 0},
            },
            timeout=180,
        )
        r.raise_for_status()
        return parse_draft(r.json()["message"]["content"], note)
