"""Hosted backend: any OpenAI-compatible endpoint (config from env, never hardcoded)."""
import os

import httpx

from backend.adapters.base import ModelAdapter
from backend.adapters.llm import build_messages, parse_draft
from backend.app.models import ReportDraft, Ticket


class ApiAdapter(ModelAdapter):
    name = "api"

    def __init__(self):
        base_url = os.getenv("LLM_API_BASE_URL", "").rstrip("/")
        self.model = os.getenv("LLM_MODEL", "")
        if not base_url or not self.model:
            raise RuntimeError("MODEL_BACKEND=api needs LLM_API_BASE_URL and LLM_MODEL (and usually LLM_API_KEY)")
        self.stt_model = os.getenv("STT_API_MODEL", "whisper-1")
        key = os.getenv("LLM_API_KEY", "")
        headers = {"Authorization": f"Bearer {key}"} if key else {}  # some self-hosted servers need no key
        self.http = httpx.Client(base_url=base_url, headers=headers, timeout=120)

    def transcribe(self, audio: bytes, filename: str = "") -> str:
        r = self.http.post(
            "/audio/transcriptions",
            files={"file": (filename or "note.webm", audio)},
            data={"model": self.stt_model},
        )
        r.raise_for_status()
        return r.json()["text"]

    def extract(self, note: str, ticket: Ticket) -> ReportDraft:
        r = self.http.post(
            "/chat/completions",
            json={
                "model": self.model,
                "messages": build_messages(note, ticket),
                "temperature": 0,
                "response_format": {"type": "json_object"},
            },
        )
        r.raise_for_status()
        return parse_draft(r.json()["choices"][0]["message"]["content"], note)
