"""Prompt and response parsing shared by the local (Ollama) and api backends."""
import json
import re

from backend.adapters.rules import conversation_lines
from backend.app.models import ReportDraft, Ticket

SYSTEM_PROMPT = """You turn a field technician's service note into a JSON service report.
Return ONLY one JSON object with exactly these keys:
problem_found (string), work_done (string), parts_used (array of strings), parts_to_order (array of strings),
start_time ("HH:MM" 24h or null), end_time ("HH:MM" 24h or null), duration_minutes (integer or null),
status ("resolved" | "pending_parts" | "needs_revisit" | null), follow_up_action (string),
customer_signoff (string), customer_on_site (true | false | null), device_mentioned (string or null).
Rules:
- Use only facts the technician states. Never invent values: use "", [] or null when something is not said.
- Times are 24h "HH:MM". Speech-to-text may drop the colon: "845" means 08:45 and "1050" means 10:50, not a duration.
- status: null unless the technician says it is resolved/fixed, waiting for parts, or needs another visit.
- parts_used: parts actually installed. parts_to_order: only parts the technician says still have to be ordered.
- Lines starting with "Q:" are questions asked earlier; the "A:" line after one is the technician's answer and overrides the note.
- device_mentioned: the specific model name or asset id the technician names (e.g. "PrintMaster X300"); null for generic words like "the printer".
- duration_minutes: only when the technician states a duration explicitly.
- customer_on_site: false if the technician says the customer was not there, true only if they say the customer was there, otherwise null.
- Text like [REDACTED:password] is a removed secret. Never try to reconstruct it.
- Keep field values in the language of the note."""


def build_messages(note: str, ticket: Ticket) -> list[dict]:
    # Only the id: given the ticket's device or problem text, small models copy it into the report
    # instead of reporting what the technician said, which hides exactly the mismatches we ask about.
    user = f"Ticket: {ticket.ticket_id}\n\nTechnician note:\n{note}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


# Grounding: a field the model filled must have some trigger in what the technician actually said.
_SAID = {
    "parts_to_order": re.compile(r"\border|bestell", re.I),
    "duration_minutes": re.compile(r"\b(?:minutes?|mins?|hours?|hrs?|stunden?|minuten)\b", re.I),
    "status": re.compile(r"resolv|fix|solv|working|pending|waiting|parts?\b|revisit|come back|return|erledigt|behoben", re.I),
    "customer_on_site": re.compile(r"customer|client|kunde|nobody|no one|on[- ]site", re.I),
}
_EMPTY = {"parts_to_order": [], "duration_minutes": None, "status": None, "customer_on_site": None}


def parse_draft(content: str, note: str = "") -> ReportDraft:
    """Tolerate code fences and chatter around the JSON object, then drop values the note never mentions."""
    match = re.search(r"\{.*\}", content or "", re.S)
    if not match:
        raise ValueError("model reply contained no JSON object")
    draft = ReportDraft.model_validate(json.loads(match.group()))
    said = conversation_lines(note)
    return draft.model_copy(update={k: _EMPTY[k] for k, cue in _SAID.items() if not cue.search(said)})
