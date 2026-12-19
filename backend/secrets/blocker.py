"""Secret blocker: finds credentials in free text and redacts them.

The raw secret never leaves `redact()`: callers only get the redacted text plus
findings that name the kind and field but hold no part of the value, so nothing downstream (session store, model backend, logs,
audit log, Dynamics) can see it.
"""
import math
import re
from collections import Counter

from pydantic import BaseModel


class Finding(BaseModel):
    kind: str  # password | api_key | private_key | connection_string | wifi_key | high_entropy | ...
    field: str  # where it was found: transcript, answer, work_done, ...


# Words that commonly follow "password is/was" in a report without being a password.
_NOT_SECRETS = {
    "changed", "reset", "expired", "updated", "wrong", "incorrect", "correct", "set", "not", "the",
    "a", "an", "missing", "required", "unknown", "stored", "saved", "in", "on", "now", "still",
    "valid", "invalid", "known", "same", "different", "complex", "strong", "weak", "ok", "fine",
    "working", "documented", "available", "unchanged", "geändert", "abgelaufen", "falsch", "nicht",
    # after "password to ..." / "Passwort auf ...": "reset to the default", "set to match the policy"
    "default", "defaults", "factory", "match", "something", "dem", "den", "der", "die", "das", "werkseinstellungen",
}

# "is/was" states a password, "to/auf" sets one ("changed the admin password to ...").
_IS = r"(?:[^.\n:=]{0,30}?\b(?:is|was|to|ist|lautet|auf)\b|\s*[:=])\s*[\"']?"
# Speech-to-text splits spoken secrets into words ("summer 2027", "KX9 MP2 VQ7"), so after a trigger phrase
# the value runs to the end of the clause, not just to the next space. Over-redacting beats leaking.
# No clause end within 60 characters ("password is X so the team in the branch office can ..."): take the longest
# run of up to 60 characters that ends at a word boundary, instead of matching nothing.
_VALUE = (r"(?P<s>[^\s\"',;\[](?:[^\n\"]{2,60}?"
          r"(?=\s+(?:and|und|but|then|for|on|at|finished|started|resolved)\b|[.,;:!?](?:\s|$)|[\"']|\n|$)"
          r"|[^\n\"]{2,60}(?=\s|$)))")

# (kind, pattern). Order matters: earlier patterns win when matches overlap.
PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("connection_string", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?P<s>[^\s@/]+)@", re.I)),
    ("connection_string", re.compile(r"\b(?:password|pwd|accountkey|sharedaccesskey)\s*=\s*(?P<s>[^;\s\"']+)", re.I)),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("bearer_token", re.compile(r"\bbearer\s+(?P<s>[A-Za-z0-9._~+/-]{16,}=*)", re.I)),
    ("wifi_key", re.compile(
        r"\b(?:wi-?fi|wlan|wpa[23]?|ssid)\b[^\n.]{0,40}?\b(?:key|password|passphrase|psk|passwort|kennwort|schl(?:ü|ue)ssel)\b"
        + _IS + _VALUE, re.I)),
    ("password", re.compile(r"\b(?:password|passwort|kennwort|passcode|passwd|pwd|pw)\b" + _IS + _VALUE, re.I)),
    ("api_key", re.compile(
        r"\b(?:api[_ -]?key|access[_ -]?key|secret(?:[_ -]?key)?|client[_ -]?secret|token|pre-?shared[_ -]?key|psk|vpn[_ -]?key)\b"
        + _IS + _VALUE, re.I)),
]

_TOKEN = re.compile(r"[A-Za-z0-9+/=_\-!@#$%^&*]{20,}")
ENTROPY_THRESHOLD = 3.5  # bits/char; MVP: tune on real notes if serial numbers trip it


def shannon_entropy(s: str) -> float:
    counts = Counter(s)
    return -sum(c / len(s) * math.log2(c / len(s)) for c in counts.values())


def _looks_random(token: str) -> bool:
    classes = sum(bool(re.search(p, token)) for p in (r"[a-z]", r"[A-Z]", r"\d"))
    return classes == 3 and shannon_entropy(token) >= ENTROPY_THRESHOLD


def _spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e, _ in spans)

    for kind, pattern in PATTERNS:
        for m in pattern.finditer(text):
            group = "s" if "s" in m.groupdict() else 0
            start, end = m.span(group)
            value = m.group(group)
            stripped = value.rstrip(".,)")
            end -= len(value) - len(stripped)
            if group == "s" and (stripped.split() or [""])[0].lower() in _NOT_SECRETS:
                continue
            if group == "s":
                # "Sommer2027! and ...": a ! or ? glued to the value is part of the secret, not the sentence end.
                while end < len(text) and text[end] in "!?":
                    end += 1
            if end > start and free(start, end):
                spans.append((start, end, kind))
    for m in _TOKEN.finditer(text):
        if _looks_random(m.group()) and free(*m.span()):
            spans.append((m.start(), m.end(), "high_entropy"))
    return sorted(spans)


def redact(text: str, field: str = "text") -> tuple[str, list[Finding]]:
    """Return (text with every secret replaced by [REDACTED:<kind>], findings)."""
    spans = _spans(text or "")
    findings = [Finding(kind=k, field=field) for s, e, k in spans]
    for s, e, k in reversed(spans):
        text = text[:s] + f"[REDACTED:{k}]" + text[e:]
    return text, findings


def scan(text: str, field: str = "text") -> list[Finding]:
    return redact(text, field)[1]
