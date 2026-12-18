"""TechDoc backend: REST API for the phone UI."""
import json
import os

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from backend.adapters.base import ModelAdapter, get_adapter
from backend.adapters.mock import SAMPLES_DIR
from backend.app.audit import AuditLog
from backend.app.dynamics import DynamicsClient, DynamicsError
from backend.app.workflow import Workflow
from backend.state_machine.machine import InvalidTransition, Session

MAX_AUDIO_BYTES = 25 * 1024 * 1024


class NewSession(BaseModel):
    ticket_id: str


class TextIn(BaseModel):
    text: str


class ApproveIn(BaseModel):
    approved_by: str | None = None


def _samples() -> list[dict]:
    manifest = SAMPLES_DIR / "manifest.json"
    entries = json.loads(manifest.read_text()) if manifest.exists() else []
    # Transcripts stay server-side: one of them contains the (fake) password.
    return [{k: e[k] for k in ("file", "ticket_id", "title")} for e in entries]


def create_app(adapter: ModelAdapter | None = None, dynamics: DynamicsClient | None = None,
               audit: AuditLog | None = None) -> FastAPI:
    adapter = adapter or get_adapter()
    dynamics = dynamics or DynamicsClient()
    audit = audit or AuditLog(os.getenv("AUDIT_LOG_PATH", "data/audit.jsonl"))
    workflow = Workflow(adapter, dynamics, audit)
    sessions: dict[str, Session] = {}  # ponytail: in-memory; Redis/Postgres once there is more than one replica

    app = FastAPI(title="TechDoc AI backend", version="1.0")

    @app.exception_handler(InvalidTransition)
    def _conflict(_: Request, e: InvalidTransition):
        return JSONResponse({"detail": str(e)}, status_code=409)

    @app.exception_handler(DynamicsError)
    def _dynamics(_: Request, e: DynamicsError):
        return JSONResponse({"detail": f"Dynamics unavailable: {e}"}, status_code=502)

    @app.exception_handler(httpx.HTTPError)
    def _model(_: Request, e: httpx.HTTPError):
        return JSONResponse({"detail": f"Model backend '{adapter.name}' failed: {type(e).__name__}"}, status_code=502)

    @app.exception_handler(ValueError)
    def _invalid(_: Request, e: ValueError):
        return JSONResponse({"detail": str(e)}, status_code=422)

    def session(sid: str) -> Session:
        if sid not in sessions:
            raise HTTPException(404, "session not found")
        return sessions[sid]

    def read_audio(file: UploadFile) -> bytes:
        audio = file.file.read()
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise HTTPException(413 if audio else 422, "audio must be between 1 byte and 25 MB")
        return audio

    @app.get("/health")
    def health():
        return {"status": "ok", "model_backend": adapter.name}

    @app.get("/tickets")
    def tickets():
        return dynamics.list_tickets()

    @app.get("/tickets/{ticket_id}")
    def ticket(ticket_id: str):
        return dynamics.get_ticket(ticket_id)

    @app.get("/samples")
    def samples():
        return _samples()

    @app.get("/samples/{name}")
    def sample_file(name: str):
        if name not in {s["file"] for s in _samples()}:
            raise HTTPException(404, "unknown sample")
        return FileResponse(SAMPLES_DIR / name, media_type="audio/wav")

    @app.post("/sessions", status_code=201)
    def new_session(body: NewSession) -> Session:
        s = Session(ticket=dynamics.get_ticket(body.ticket_id))
        sessions[s.id] = s
        return s

    @app.get("/sessions/{sid}")
    def get_session(sid: str) -> Session:
        return session(sid)

    @app.post("/sessions/{sid}/note")
    def note(sid: str, body: TextIn) -> Session:
        workflow.add_note(s := session(sid), body.text)
        return s

    @app.post("/sessions/{sid}/audio")
    def audio(sid: str, file: UploadFile = File(...)) -> Session:  # sync: runs in the threadpool, STT may take seconds
        s, data = session(sid), read_audio(file)
        workflow.add_audio(s, data, file.filename or "")
        return s

    @app.post("/sessions/{sid}/answer")
    def answer(sid: str, body: TextIn) -> Session:
        workflow.answer(s := session(sid), body.text)
        return s

    @app.post("/sessions/{sid}/answer-audio")
    def answer_audio(sid: str, file: UploadFile = File(...)) -> Session:
        s, data = session(sid), read_audio(file)
        workflow.answer_audio(s, data, file.filename or "")
        return s

    @app.patch("/sessions/{sid}/draft")
    def edit(sid: str, changes: dict) -> Session:
        workflow.edit(s := session(sid), changes)
        return s

    @app.post("/sessions/{sid}/confirm-redaction")
    def confirm_redaction(sid: str) -> Session:
        workflow.confirm_redaction(s := session(sid))
        return s

    @app.post("/sessions/{sid}/approve")
    def approve(sid: str, body: ApproveIn | None = None) -> Session:
        workflow.approve(s := session(sid), body.approved_by if body else None)
        return s

    @app.post("/sessions/{sid}/write-back")
    def write_back(sid: str) -> Session:
        workflow.write_back(s := session(sid))
        return s

    @app.get("/audit")
    def audit_log(ticket_id: str | None = None):
        return audit.entries(ticket_id)

    return app


app = create_app()
