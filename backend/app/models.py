"""Data shapes shared by the API, the state machine and the model adapters."""
import re
from enum import Enum

from pydantic import BaseModel, field_validator


class Device(BaseModel):
    asset_id: str
    type: str
    model: str


class Ticket(BaseModel):
    ticket_id: str
    title: str
    customer: str
    site: str
    device: Device
    reported_problem: str
    priority: str
    scheduled_start: str
    scheduled_end: str
    technician: str
    status: str = "open"


class Status(str, Enum):
    RESOLVED = "resolved"
    PENDING_PARTS = "pending_parts"
    NEEDS_REVISIT = "needs_revisit"


_TIME = re.compile(r"^\s*(\d{1,2})(?:[:.h](\d{2}))?(?::\d{2})?\s*(a\.?m\.?|p\.?m\.?|uhr)?\s*$", re.I)


def normalize_time(value) -> str | None:
    """'9:15', '09.15', '2:30 pm', '14:20:00' -> 'HH:MM'. Anything else -> None."""
    if value is None:
        return None
    m = _TIME.match(str(value))
    if not m or (m.group(2) is None and m.group(3) is None):
        return None
    hour, minute, suffix = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if suffix.startswith("p") and hour < 12:
        hour += 12
    if suffix.startswith("a") and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def minutes_between(start: str, end: str) -> int:
    sh, sm = map(int, start.split(":"))
    eh, em = map(int, end.split(":"))
    return (eh * 60 + em) - (sh * 60 + sm)


class ReportDraft(BaseModel):
    """One service-report entry. Lenient on input because LLMs and humans both write it."""

    problem_found: str = ""
    work_done: str = ""
    parts_used: list[str] = []
    parts_to_order: list[str] = []
    start_time: str | None = None  # HH:MM on the ticket's scheduled day
    end_time: str | None = None
    duration_minutes: int | None = None
    status: Status | None = None
    follow_up_action: str = ""
    customer_signoff: str = ""
    customer_on_site: bool | None = None  # None = not mentioned
    device_mentioned: str | None = None  # device named in the note, compared with the ticket

    @field_validator("problem_found", "work_done", "follow_up_action", "customer_signoff", mode="before")
    @classmethod
    def _text(cls, v):
        return "" if v is None else str(v).strip()

    @field_validator("device_mentioned", mode="before")
    @classmethod
    def _device(cls, v):
        return str(v).strip() or None if v else None

    @field_validator("parts_used", "parts_to_order", mode="before")
    @classmethod
    def _parts(cls, v):
        if not v:
            return []
        items = re.split(r",|;|\band\b", v) if isinstance(v, str) else [str(x) for x in v]
        return [i.strip() for i in items if i and i.strip()]

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def _time(cls, v):
        return normalize_time(v)

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def _duration(cls, v):
        try:
            minutes = int(float(v))
        except (TypeError, ValueError):
            return None
        return minutes if minutes > 0 else None

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, v):
        if not v or isinstance(v, Status):
            return v or None
        key = re.sub(r"[\s-]+", "_", str(v).strip().lower())
        aliases = {"pending": "pending_parts", "waiting_for_parts": "pending_parts", "revisit": "needs_revisit"}
        key = aliases.get(key, key)
        return key if key in {s.value for s in Status} else None

    @field_validator("customer_on_site", mode="before")
    @classmethod
    def _on_site(cls, v):
        return v if isinstance(v, bool) else None

    def text_values(self) -> dict[str, str]:
        """Every free-text value by field name (list items joined), for the secret scanner."""
        out = {k: getattr(self, k) for k in ("problem_found", "work_done", "follow_up_action", "customer_signoff")}
        out["parts_used"] = "\n".join(self.parts_used)
        out["parts_to_order"] = "\n".join(self.parts_to_order)
        out["device_mentioned"] = self.device_mentioned or ""
        return out


class Question(BaseModel):
    id: str  # stable rule id, e.g. "missing_end_time"
    kind: str  # "missing" | "contradiction"
    fields: list[str]  # report fields the question is about (the UI highlights them)
    text: str


class ChatMessage(BaseModel):
    role: str  # "assistant" | "technician"
    text: str
    question_id: str | None = None
