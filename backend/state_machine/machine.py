"""Explicit, enum-based state machine for one service-report session."""
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from backend.app.models import ChatMessage, Question, ReportDraft, Ticket
from backend.secrets.blocker import Finding


class State(str, Enum):
    NEW = "NEW"
    TRANSCRIBED = "TRANSCRIBED"
    EXTRACTED = "EXTRACTED"
    NEEDS_FOLLOWUP = "NEEDS_FOLLOWUP"
    SECRET_BLOCKED = "SECRET_BLOCKED"
    READY_FOR_REVIEW = "READY_FOR_REVIEW"
    APPROVED = "APPROVED"
    WRITTEN_BACK = "WRITTEN_BACK"
    FAILED = "FAILED"


S = State
TRANSITIONS: dict[State, set[State]] = {
    S.NEW: {S.TRANSCRIBED},
    S.TRANSCRIBED: {S.EXTRACTED, S.SECRET_BLOCKED},
    S.EXTRACTED: {S.NEEDS_FOLLOWUP, S.READY_FOR_REVIEW, S.SECRET_BLOCKED},
    S.NEEDS_FOLLOWUP: {S.READY_FOR_REVIEW, S.SECRET_BLOCKED},
    # Leaving SECRET_BLOCKED needs the technician to confirm the redaction first.
    S.SECRET_BLOCKED: {S.EXTRACTED, S.NEEDS_FOLLOWUP, S.READY_FOR_REVIEW},
    S.READY_FOR_REVIEW: {S.NEEDS_FOLLOWUP, S.SECRET_BLOCKED, S.APPROVED},
    S.APPROVED: {S.WRITTEN_BACK, S.FAILED, S.SECRET_BLOCKED},
    S.FAILED: {S.WRITTEN_BACK},  # retry; FAILED -> FAILED is a no-op
    S.WRITTEN_BACK: set(),
}


class InvalidTransition(Exception):
    pass


class Transition(BaseModel):
    from_state: State
    to_state: State
    at: str
    reason: str = ""


class Answer(BaseModel):
    question_id: str
    question: str
    answer: str  # already redacted


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    ticket: Ticket
    state: State = State.NEW
    transcript: str = ""  # already redacted
    draft: ReportDraft | None = None
    # Last model output (already redacted) and the conversation it came from: a hand edit does not change the
    # conversation, so it reuses this instead of a 15-20 s model call. Internal, not sent to the UI.
    extracted: ReportDraft | None = Field(default=None, exclude=True)
    extracted_from: str = Field(default="", exclude=True)
    manual: dict[str, Any] = {}  # fields the technician edited by hand: these win over extraction
    questions: list[Question] = []  # open follow-up questions
    pending_question_id: str | None = None  # the one the chat is waiting on
    answers: list[Answer] = []
    chat: list[ChatMessage] = []
    findings: list[Finding] = []  # unconfirmed secret findings (kind and field only)
    history: list[Transition] = []
    approved_by: str | None = None
    appointment_id: str | None = None
    error: str | None = None

    def to(self, new: State, reason: str = "") -> None:
        if new == self.state:
            return
        if new not in TRANSITIONS[self.state]:
            raise InvalidTransition(f"{self.state.value} -> {new.value} is not allowed")
        self.history.append(Transition(from_state=self.state, to_state=new, at=_now(), reason=reason))
        self.state = new

    def require(self, *states: State) -> None:
        if self.state not in states:
            allowed = ", ".join(s.value for s in states)
            raise InvalidTransition(f"not allowed in {self.state.value} (needs {allowed})")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
