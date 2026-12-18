"""Prompt and response parsing shared by the local (Ollama) and api backends."""
import json
import re

from backend.app.models import ReportDraft, Ticket

SYSTEM_PROMPT = """You turn a field technician's service note into a JSON service report.
Return ONLY one JSON object with exactly these keys:
problem_found (string), work_done (string), parts_used (array of strings), parts_to_order (array of strings),
start_time ("HH:MM" 24h or null), end_time ("HH:MM" 24h or null), duration_minutes (integer or null),
status ("resolved" | "pending_parts" | "needs_revisit" | null), follow_up_action (string),
customer_signoff (string), customer_on_site (true | false | null), device_mentioned (string or null).
Rules:
- Use only facts the technician states. Never invent values: use "", [] or null when something is not said.
- Lines starting with "Q:" are questions asked earlier; the "A:" line after one is the technician's answer and overrides the note.
- device_mentioned: the specific model name or asset id the technician names (e.g. "PrintMaster X300"); null for generic words like "the printer".
- duration_minutes: only when the technician states a duration explicitly.
- customer_on_site: false only if the technician says the customer was not there.
- Text like [REDACTED:password] is a removed secret. Never try to reconstruct it.
- Keep field values in the language of the note."""


def build_messages(note: str, ticket: Ticket) -> list[dict]:
    context = ticket.model_dump(include={"ticket_id", "title", "device", "reported_problem", "scheduled_start", "scheduled_end"})
    user = f"Ticket:\n{json.dumps(context, ensure_ascii=False)}\n\nTechnician note:\n{note}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def parse_draft(content: str) -> ReportDraft:
    """Tolerate code fences and chatter around the JSON object."""
    match = re.search(r"\{.*\}", content or "", re.S)
    if not match:
        raise ValueError("model reply contained no JSON object")
    return ReportDraft.model_validate(json.loads(match.group()))
