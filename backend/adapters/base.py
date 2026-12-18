"""One interface for every model backend; MODEL_BACKEND picks the class."""
import os
from abc import ABC, abstractmethod

from backend.app.models import ReportDraft, Ticket


class ModelAdapter(ABC):
    name: str

    @abstractmethod
    def transcribe(self, audio: bytes, filename: str = "") -> str:
        """Speech to text."""

    @abstractmethod
    def extract(self, note: str, ticket: Ticket) -> ReportDraft:
        """Turn the (redacted) note plus follow-up Q/A lines into a report draft."""


def get_adapter(name: str | None = None) -> ModelAdapter:
    name = (name or os.getenv("MODEL_BACKEND") or "mock").strip().lower()
    if name == "mock":
        from backend.adapters.mock import MockAdapter
        return MockAdapter()
    if name == "local":
        from backend.adapters.local import LocalAdapter
        return LocalAdapter()
    if name == "api":
        from backend.adapters.api import ApiAdapter
        return ApiAdapter()
    raise ValueError(f"Unknown MODEL_BACKEND '{name}' (use mock, local or api)")
