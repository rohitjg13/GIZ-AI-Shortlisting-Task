"""Append-only audit log (JSON lines): one entry per write to Dynamics.

Entries hold field names and a payload hash, never field values.
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class AuditLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, *, who: str, ticket_id: str, method: str, path: str, payload: dict,
               outcome: str, error: str | None = None) -> dict:
        entry = {
            "id": uuid.uuid4().hex[:12],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "who": who,
            "ticket_id": ticket_id,
            "method": method,
            "path": path,
            "fields_changed": sorted(payload),
            "payload_sha256": payload_hash(payload),
            "outcome": outcome,  # ok | failed
            "error": error,
        }
        with self.path.open("a", encoding="utf-8") as f:  # ponytail: file append; a DB table when multi-replica
            f.write(json.dumps(entry) + "\n")
        return entry

    def entries(self, ticket_id: str | None = None) -> list[dict]:
        if not self.path.exists():
            return []
        rows = [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [r for r in rows if ticket_id in (None, r["ticket_id"])]
