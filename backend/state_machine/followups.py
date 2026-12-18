"""Follow-up questions: one rule per missing field or contradiction.

Each rule has a `check` (returns the question text when it fires) and a
`resolve` (applies the technician's short free-text answer when re-extraction
alone did not fix the field, e.g. a bare "14:20").
"""
import re
from dataclasses import dataclass
from typing import Callable

from backend.adapters.rules import find_times, parse_duration, parse_status
from backend.app.models import Question, ReportDraft, Status, Ticket, minutes_between

DURATION_TOLERANCE_MIN = 10  # MVP: calibration knob; breaks and travel make exact matches rare


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _codes(s: str) -> set[str]:
    """Model codes with a number ("AP-3" -> "ap3"): brand names get misspelled by speech-to-text, codes rarely do."""
    return {_norm(c) for c in re.findall(r"[A-Za-z]*-?\d+[A-Za-z]*", s)}


def device_matches(mentioned: str, ticket: Ticket) -> bool:
    m, model = _norm(mentioned), _norm(ticket.device.model)
    return (model in m or m in model or _norm(ticket.device.asset_id) in m
            or bool(_codes(mentioned) & _codes(ticket.device.model)))


def _lenient_status(answer: str) -> Status | None:
    if status := parse_status(answer):
        return status
    a = answer.lower()
    if "part" in a:
        return Status.PENDING_PARTS
    if "again" in a or "visit" in a:
        return Status.NEEDS_REVISIT
    return None


# --- checks: return question text or None -----------------------------------------------

def _diff(d: ReportDraft) -> int | None:
    return minutes_between(d.start_time, d.end_time) if d.start_time and d.end_time else None


def _check_resolved_parts(d, t):
    if d.status == Status.RESOLVED and d.parts_to_order:
        return f"You said resolved, but {', '.join(d.parts_to_order)} still needs ordering. Resolved or pending parts?"


def _check_end_before_start(d, t):
    if (diff := _diff(d)) is not None and diff <= 0:
        return f"End time {d.end_time} is before start time {d.start_time}. When did you start and finish?"


def _check_duration(d, t):
    diff = _diff(d)
    if diff and diff > 0 and d.duration_minutes and abs(d.duration_minutes - diff) > DURATION_TOLERANCE_MIN:
        return f"Duration says {d.duration_minutes} min, but {d.start_time}–{d.end_time} is {diff} min. Use {diff} min?"


def _check_device(d, t):
    # Generic words ("the printer") carry no model number, so only compare specific names.
    if d.device_mentioned and re.search(r"\d", d.device_mentioned) and not device_matches(d.device_mentioned, t):
        return (f"Your note mentions {d.device_mentioned}, but the ticket device is {t.device.model} "
                f"({t.device.asset_id}). Which one did you work on?")


def _check_absent_signoff(d, t):
    if d.customer_on_site is False and d.customer_signoff:
        return "The customer wasn't on site, but a sign-off is recorded. Who signed off?"


# --- resolvers: apply a free-text answer -----------------------------------------------

def _set_text(field):
    def resolve(d, answer, t):
        setattr(d, field, answer.strip())
    return resolve


def _set_time(field, pick):
    def resolve(d, answer, t):
        if times := find_times(answer):
            setattr(d, field, pick(times))
    return resolve


def _resolve_status(d, answer, t):
    d.status = _lenient_status(answer) or d.status


def _resolve_resolved_parts(d, answer, t):
    status = _lenient_status(answer)
    if status == Status.RESOLVED:  # parts were optional: keep them as a recommendation, not an order
        d.follow_up_action = " ".join(filter(None, [d.follow_up_action, f"Optional: order {', '.join(d.parts_to_order)}."]))
        d.parts_to_order = []
    elif status:
        d.status = status


def _resolve_end_before_start(d, answer, t):
    times = find_times(answer)
    if len(times) >= 2:
        d.start_time, d.end_time = times[0], times[1]
    elif len(times) == 1 and d.start_time and minutes_between(d.start_time, times[0]) > 0:
        d.end_time = times[0]


def _resolve_duration(d, answer, t):
    d.duration_minutes = parse_duration(answer, need_cue=False) or _diff(d)


def _resolve_device(d, answer, t):
    code = t.device.model.split()[-1]
    if _norm(code) in _norm(answer) or re.search(r"\b(yes|ticket|same|correct|right)\b", answer, re.I):
        d.device_mentioned = t.device.model
    else:  # a real discrepancy: record it for the dispatcher instead of asking forever
        d.follow_up_action = " ".join(filter(None, [d.follow_up_action, f"Device differs from ticket ({t.device.model}): {answer.strip()}"]))
        d.device_mentioned = None


def _resolve_absent_signoff(d, answer, t):
    if re.search(r"\b(no ?one|nobody|none|remove|no sign)", answer, re.I):
        d.customer_signoff = ""
    elif re.search(r"\b(?:was|were) (?:on[- ]site|there|present)\b", answer, re.I) and not re.search(r"\bnot\b|n't", answer, re.I):
        d.customer_on_site = True
    else:
        d.customer_signoff, d.customer_on_site = answer.strip(), None


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str  # missing | contradiction
    fields: tuple[str, ...]
    check: Callable[[ReportDraft, Ticket], str | None]
    resolve: Callable[[ReportDraft, str, Ticket], None]


RULES: list[Rule] = [
    Rule("missing_work_done", "missing", ("work_done",),
         lambda d, t: None if d.work_done else "What work did you do on site?", _set_text("work_done")),
    Rule("missing_start_time", "missing", ("start_time",),
         lambda d, t: None if d.start_time else "What time did you start?", _set_time("start_time", lambda ts: ts[0])),
    Rule("missing_end_time", "missing", ("end_time",),
         lambda d, t: None if d.end_time else "What time did you finish?", _set_time("end_time", lambda ts: ts[-1])),
    Rule("missing_status", "missing", ("status",),
         lambda d, t: None if d.status else "Is the job resolved, pending parts, or does it need a revisit?", _resolve_status),
    Rule("resolved_but_parts_to_order", "contradiction", ("status", "parts_to_order"), _check_resolved_parts, _resolve_resolved_parts),
    Rule("end_before_start", "contradiction", ("start_time", "end_time"), _check_end_before_start, _resolve_end_before_start),
    Rule("duration_mismatch", "contradiction", ("duration_minutes",), _check_duration, _resolve_duration),
    Rule("device_mismatch", "contradiction", ("device_mentioned",), _check_device, _resolve_device),
    Rule("absent_customer_signoff", "contradiction", ("customer_signoff",), _check_absent_signoff, _resolve_absent_signoff),
]
RULES_BY_ID = {r.id: r for r in RULES}


def followup_questions(draft: ReportDraft, ticket: Ticket) -> list[Question]:
    questions = []
    for rule in RULES:
        if text := rule.check(draft, ticket):
            questions.append(Question(id=rule.id, kind=rule.kind, fields=list(rule.fields), text=text))
    return questions


def apply_answer(rule_id: str, draft: ReportDraft, answer: str, ticket: Ticket) -> None:
    """Let the rule read the answer, but only if extraction didn't already settle it."""
    rule = RULES_BY_ID.get(rule_id)
    if rule and rule.check(draft, ticket):
        rule.resolve(draft, answer, ticket)
