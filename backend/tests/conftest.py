import json

import pytest
from fastapi.testclient import TestClient

from backend.adapters.mock import SAMPLES_DIR, MockAdapter
from backend.app.audit import AuditLog
from backend.app.dynamics import DynamicsClient
from backend.app.models import Ticket
from backend.app.workflow import Workflow
from backend.state_machine.machine import Session
from mock_dynamics.main import SEED
from mock_dynamics.main import create_app as create_mock_dynamics


@pytest.fixture
def tickets() -> dict[str, Ticket]:
    return {t["ticket_id"]: Ticket(**t) for t in SEED}


@pytest.fixture
def notes() -> dict[str, str]:
    """Transcripts of the bundled sample recordings, keyed by file stem (e.g. 'tkt1001_complete')."""
    manifest = json.loads((SAMPLES_DIR / "manifest.json").read_text())
    return {e["file"].removesuffix(".wav"): e["transcript"] for e in manifest}


@pytest.fixture
def dynamics_http() -> TestClient:
    return TestClient(create_mock_dynamics())


@pytest.fixture
def audit(tmp_path) -> AuditLog:
    return AuditLog(tmp_path / "audit.jsonl")


@pytest.fixture
def workflow(dynamics_http, audit) -> Workflow:
    return Workflow(MockAdapter(), DynamicsClient(http=dynamics_http), audit)


@pytest.fixture
def session(tickets):
    return lambda ticket_id="TKT-1001": Session(ticket=tickets[ticket_id])
