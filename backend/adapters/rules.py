"""Deterministic, rule-based extraction.

Used by the mock backend (so tests and the demo need no model) and by the
follow-up resolvers to read short answers like "14:20" or "pending parts".
Later statements win over earlier ones, so an answer can correct the note.
"""
import re

from backend.app.models import ReportDraft, Status, Ticket, normalize_time

I = re.I
TIME = r"(\d{1,2}[:.]\d{2}\s*(?:a\.?m\.?|p\.?m\.?)?|\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?|o'clock|uhr))"
_TIME_RE = re.compile(TIME, I)
_START = re.compile(r"\b(?:start(?:ed|ing)?|began|arrived|got (?:there|on site)|on site (?:at|from))\b[^.\d]{0,40}?" + TIME, I)
_END = re.compile(r"\b(?:finish(?:ed|ing)?|end(?:ed)?|done|completed?|left(?: site)?|wrapped up)\b[^.\d]{0,40}?" + TIME, I)
_FROM_TO = re.compile(r"\bfrom\s+" + TIME + r"\s*(?:to|until|till|-|–)\s*" + TIME, I)
_DURATION_NUM = r"(\d+(?:[.,]\d+)?)\s*(hours?|hrs?|h\b|minutes?|mins?)(?:\s*(?:and\s*)?(\d+)\s*(?:minutes?|mins?))?"
_DURATION_CUED = re.compile(
    r"\b(?:took|takes|duration(?: was| of)?|spent|total(?: time)?(?: was| of)?|worked(?: for)?|lasted)\b[^.\d]{0,20}?"
    + _DURATION_NUM, I)
_DURATION_ANY = re.compile(_DURATION_NUM, I)

_STATUS = [
    (Status.PENDING_PARTS, re.compile(
        r"\b(?:pending(?: parts)?|waiting (?:for|on) (?:the )?(?:parts?|delivery|replacement)|awaiting (?:the )?parts?)\b", I)),
    (Status.NEEDS_REVISIT, re.compile(r"\b(?:needs? (?:a )?revisit|revisit|come back|return visit|second visit|follow-up visit)\b", I)),
    (Status.RESOLVED, re.compile(r"\b(?:resolved|fixed|solved|working (?:again|normally|fine)|erledigt|behoben)\b", I)),
]
_NEGATED = re.compile(r"(?:\bnot|n't|\bnever|\bno longer)(?:\s+(?:yet|fully|completely|really))?\s+$", I)

_PART_TAIL = r"(?P<part>[a-z][a-z0-9 -]{2,40}?)(?=\s+(?:with|and|on|in|for|from|because|since|then|by|after|at|next|tomorrow)\b|[.,;!]|$)"
_ADJ = r"(?:the |a |an |one |two |new |faulty |broken |old |defective |worn |failed |damaged |replacement |spare )*"
_PART_USED = re.compile(r"\b(?:replaced|swapped(?: out)?|fitted|installed (?:a |an )?new)\s+" + _ADJ + _PART_TAIL, I | re.M)
_PART_ORDER = re.compile(r"\b(?:needs? to order|have to order|must order|will order|to order)\s+" + _ADJ + _PART_TAIL, I | re.M)
_PARTS_LIST = {
    "parts_used": re.compile(r"\bparts used:?\s*(?P<list>[^.\n]+)", I),
    "parts_to_order": re.compile(r"\bparts to order:?\s*(?P<list>[^.\n]+)", I),
}
_NO_ORDER = re.compile(r"\b(?:no (?:parts?|need) (?:to order|needed|required)|nothing to order)\b", I)
_PRONOUNS = {"it", "them", "this", "that", "one", "unit"}

_WORK = re.compile(
    r"\b(?:replaced|swapped|installed|updated|upgraded|configured|reconfigured|reset|restarted|rebooted|cleaned|tested|"
    r"patched|restored|reseated|re-?crimped|flashed|cleared|calibrated|reconnected|connected|set up|migrated|repaired|"
    r"checked|ran|rebuilt|aligned|adjusted|tightened|removed)\b", I)
_PROBLEM = re.compile(
    r"\b(?:found|turned out|cause was|caused by|problem was|issue was|diagnosed|faulty|defective|broken|failed|worn|"
    r"damaged|corrupted|expired|dead)\b", I)
_FOLLOW_UP = re.compile(
    r"\b(?:next step|follow[- ]?up|will (?:come back|return|order|check|schedule|monitor)|needs? to order|to be ordered|"
    r"recommend(?:ed)?|schedule[ds]?|revisit|come back)\b", I)

_SIGNOFF = re.compile(r"\b(?:signed off by|sign-?off (?:from|by)|signed by|approved by|confirmed by)\s+(?P<who>[^.,;\n]+)", I)
_NO_SIGNOFF = re.compile(r"\bno (?:customer )?(?:sign-?off|signature)\b|\bnobody (?:to )?sign", I)
_ON_SITE = re.compile(
    r"\b(?:customer|client|site contact|contact person)\s+(?:was|is)?\s*(?P<neg>not|n't|never)?\s*(?:on[- ]site|present|there|available)\b", I)
_NOBODY = re.compile(r"\b(?:nobody|no one)\s+(?:was\s+)?(?:on[- ]site|present|there)\b", I)

# MVP: mock only knows the synthetic product lines; real backends extract free-form names.
_DEVICE = re.compile(
    r"\b(PrintMaster|NetSwitch|DataVault|AirLink|OfficeBook|CoreServ|SecureGate|PowerGuard|ViewPanel)\s*-?\s*([A-Z]{0,2}-?\d{1,4}[A-Z]?)\b", I)


_SPOKEN_TIME = re.compile(r"\b(at|um|from|to|until|till|by)\s+(\d{1,2})[.]?([0-5]\d)\b(?![:.]?\d)", I)


def normalize_spoken_times(text: str) -> str:
    """Speech-to-text writes "at 1330" or "at 8.45"; make it "at 13:30" / "at 8:45" for every backend."""
    return _SPOKEN_TIME.sub(lambda m: f"{m[1]} {m[2]}:{m[3]}" if int(m[2]) < 24 else m[0], text)


def find_times(text: str) -> list[str]:
    return [t for t in (normalize_time(m.group(1)) for m in _TIME_RE.finditer(text)) if t]


def parse_duration(text: str, need_cue: bool = True) -> int | None:
    matches = list((_DURATION_CUED if need_cue else _DURATION_ANY).finditer(text))
    if not matches:
        return None
    number, unit, extra = matches[-1].groups()
    value = float(number.replace(",", "."))
    minutes = value * 60 if unit.lower().startswith("h") else value
    return int(round(minutes + int(extra or 0)))


def parse_status(text: str) -> Status | None:
    """The last non-negated status phrase in the text."""
    hits = []
    for status, pattern in _STATUS:
        for m in pattern.finditer(text):
            if not _NEGATED.search(text[max(0, m.start() - 25):m.start()]):
                hits.append((m.start(), status))
    return max(hits)[1] if hits else None


def _latest(*events: tuple[int, object]):
    events = [e for e in events if e]
    return max(events, key=lambda e: e[0])[1] if events else None


def _sentences(text: str, pattern: re.Pattern) -> str:
    picked = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if pattern.search(s)]
    return " ".join(dict.fromkeys(picked))


def _parts(text: str, pattern: re.Pattern, key: str) -> list[tuple[int, str]]:
    found = [(m.start(), m.group("part").strip()) for m in pattern.finditer(text)]
    for m in _PARTS_LIST[key].finditer(text):
        found += [(m.start(), p.strip()) for p in re.split(r",|\band\b", m.group("list")) if p.strip()]
    return [(pos, p) for pos, p in found if p.lower() not in _PRONOUNS]


def conversation_lines(note: str) -> str:
    """Drop the assistant's questions ("Q: ...") so their wording isn't read as facts."""
    keep = [line[2:].strip() if line.startswith("A:") else line for line in note.splitlines() if not line.startswith("Q:")]
    return "\n".join(keep)


def extract(note: str, ticket: Ticket) -> ReportDraft:
    text = conversation_lines(note)

    starts = [(m.start(), m.group(1)) for m in _START.finditer(text)]
    ends = [(m.start(), m.group(1)) for m in _END.finditer(text)]
    for m in _FROM_TO.finditer(text):
        starts.append((m.start(), m.group(1)))
        ends.append((m.start(), m.group(2)))

    order: list[str] = []
    events = sorted(
        [(p, "add", part) for p, part in _parts(text, _PART_ORDER, "parts_to_order")]
        + [(m.start(), "clear", "") for m in _NO_ORDER.finditer(text)]
    )
    for _, action, part in events:
        order = order + [part] if action == "add" else []

    signoff = _latest(
        *[(m.start(), f"Signed off by {m.group('who').strip()}") for m in _SIGNOFF.finditer(text)],
        *[(m.start(), "") for m in _NO_SIGNOFF.finditer(text)],
    )
    on_site = _latest(
        *[(m.start(), m.group("neg") is None) for m in _ON_SITE.finditer(text)],
        *[(m.start(), False) for m in _NOBODY.finditer(text)],
    )
    device = _latest(*[(m.start(), f"{m.group(1)} {m.group(2)}") for m in _DEVICE.finditer(text)])
    durations = [(m.start(), parse_duration(m.group(0))) for m in _DURATION_CUED.finditer(text)]

    return ReportDraft(
        problem_found=_sentences(text, _PROBLEM),
        work_done=_sentences(text, _WORK),
        parts_used=list(dict.fromkeys(p for _, p in _parts(text, _PART_USED, "parts_used"))),
        parts_to_order=list(dict.fromkeys(order)),
        start_time=_latest(*starts),
        end_time=_latest(*ends),
        duration_minutes=_latest(*durations),
        status=parse_status(text),
        follow_up_action=_sentences(text, _FOLLOW_UP),
        customer_signoff=signoff or "",
        customer_on_site=on_site,
        device_mentioned=device,
    )
