"""Drives a Session through the state machine: capture -> extract -> follow-up -> approve -> write back.

Every piece of incoming text passes the secret blocker *before* it is stored or
sent to a model, so the session only ever holds redacted text.
"""
from datetime import datetime

from backend.adapters.base import ModelAdapter
from backend.adapters.rules import normalize_spoken_times
from backend.app.audit import AuditLog
from backend.app.dynamics import API, DynamicsClient, DynamicsError
from backend.app.models import ChatMessage, ReportDraft, minutes_between
from backend.secrets.blocker import Finding, redact, scan
from backend.state_machine.followups import RULES_BY_ID, apply_answer, followup_questions
from backend.state_machine.machine import Answer, Session, State

EDITABLE = set(ReportDraft.model_fields) - {"customer_on_site", "device_mentioned"}
INCIDENT_STATUS = {"resolved": "resolved", "pending_parts": "waiting_for_parts", "needs_revisit": "revisit_scheduled"}


def redact_draft(draft: ReportDraft) -> tuple[ReportDraft, list[Finding]]:
    findings: list[Finding] = []
    updates = {}
    for field, value in draft.model_dump().items():
        if isinstance(value, str):
            updates[field], found = redact(value, field)
            findings += found
        elif isinstance(value, list):
            cleaned = [redact(item, field) for item in value]
            updates[field] = [text for text, _ in cleaned]
            findings += [f for _, found in cleaned for f in found]
    return draft.model_copy(update=updates), findings


class Workflow:
    def __init__(self, adapter: ModelAdapter, dynamics: DynamicsClient, audit: AuditLog):
        self.adapter = adapter
        self.dynamics = dynamics
        self.audit = audit

    # --- capture --------------------------------------------------------------------
    def add_audio(self, s: Session, audio: bytes, filename: str = "") -> None:
        s.require(State.NEW, State.TRANSCRIBED)
        self.add_note(s, self.adapter.transcribe(audio, filename))

    def add_note(self, s: Session, text: str) -> None:
        s.require(State.NEW, State.TRANSCRIBED)  # TRANSCRIBED: resubmit if extraction failed
        if not text.strip():
            raise ValueError("The note is empty")
        s.transcript, findings = redact(normalize_spoken_times(text.strip()), "transcript")
        s.to(State.TRANSCRIBED, "note received")
        if findings:
            return self._block(s, findings)
        self._refresh(s)

    # --- follow-up --------------------------------------------------------------------
    def answer(self, s: Session, text: str) -> None:
        s.require(State.NEEDS_FOLLOWUP)
        if not text.strip():
            raise ValueError("The answer is empty")
        question = next((q for q in s.questions if q.id == s.pending_question_id), s.questions[0])
        clean, findings = redact(normalize_spoken_times(" ".join(text.split())), "answer")
        s.chat.append(ChatMessage(role="technician", text=clean, question_id=question.id))
        s.answers.append(Answer(question_id=question.id, question=question.text, answer=clean))
        for field in RULES_BY_ID[question.id].fields:  # the answer is newer than any hand edit
            s.manual.pop(field, None)
        s.pending_question_id = None
        if findings:
            return self._block(s, findings)
        self._refresh(s)

    def answer_audio(self, s: Session, audio: bytes, filename: str = "") -> None:
        s.require(State.NEEDS_FOLLOWUP)
        self.answer(s, self.adapter.transcribe(audio, filename))

    def edit(self, s: Session, changes: dict) -> None:
        s.require(State.NEEDS_FOLLOWUP, State.READY_FOR_REVIEW)
        if unknown := set(changes) - EDITABLE:
            raise ValueError(f"Not editable: {sorted(unknown)}")
        merged = ReportDraft.model_validate({**s.draft.model_dump(), **changes})  # normalizes times, status...
        clean, findings = redact_draft(merged)
        s.manual.update({k: getattr(clean, k) for k in changes})
        if findings:
            s.draft = clean
            return self._block(s, findings)
        self._refresh(s)

    def confirm_redaction(self, s: Session) -> None:
        s.require(State.SECRET_BLOCKED)
        s.findings = []
        s.chat.append(ChatMessage(role="technician", text="Redaction confirmed."))
        self._refresh(s)

    # --- approval and write-back -----------------------------------------------------
    def approve(self, s: Session, who: str | None = None) -> None:
        s.require(State.READY_FOR_REVIEW)
        s.draft, findings = redact_draft(s.draft)  # last check on what a human may have typed
        if findings:
            return self._block(s, findings)
        s.approved_by = who or s.ticket.technician
        s.to(State.APPROVED, f"approved by {s.approved_by}")

    def write_back(self, s: Session) -> None:
        s.require(State.APPROVED, State.FAILED)
        t = s.ticket
        appointment = appointment_payload(s)
        if findings := [f for v in appointment.values() if isinstance(v, str) for f in scan(v, "payload")]:
            return self._block(s, findings)  # defence in depth: nothing leaves with a secret in it
        try:
            if not s.appointment_id:  # retry-safe: never create the appointment twice
                s.appointment_id = self._write(s, "POST", f"{API}/appointments", appointment,
                                               lambda: self.dynamics.create_appointment(appointment))
            incident = {
                "status": INCIDENT_STATUS[s.draft.status.value],
                "td_lastappointmentid": s.appointment_id,
                "td_followupaction": s.draft.follow_up_action,
                "td_partstoorder": ", ".join(s.draft.parts_to_order),
            }
            self._write(s, "PATCH", f"{API}/incidents({t.ticket_id})", incident,
                        lambda: self.dynamics.update_incident(t.ticket_id, incident))
        except DynamicsError as e:
            s.error = str(e)
            s.to(State.FAILED, "write-back failed")
            return
        s.error = None
        s.to(State.WRITTEN_BACK, f"appointment {s.appointment_id}")

    def _write(self, s: Session, method: str, path: str, payload: dict, call):
        try:
            result = call()
        except DynamicsError as e:
            self.audit.record(who=s.approved_by, ticket_id=s.ticket.ticket_id, method=method, path=path,
                              payload=payload, outcome="failed", error=str(e))
            raise
        self.audit.record(who=s.approved_by, ticket_id=s.ticket.ticket_id, method=method, path=path,
                          payload=payload, outcome="ok")
        return result

    # --- internals ---------------------------------------------------------------------
    def _block(self, s: Session, findings: list[Finding]) -> None:
        s.findings = findings
        kinds = ", ".join(sorted({f.kind.replace("_", " ") for f in findings}))
        s.chat.append(ChatMessage(role="assistant", text=(
            f"I found something that looks like a secret ({kinds}) and removed it. Credentials belong in the password vault, "
            "not in the report. Please confirm the redaction to continue.")))
        s.to(State.SECRET_BLOCKED, f"{len(findings)} secret(s) found")

    def _conversation(self, s: Session) -> str:
        return "\n".join([s.transcript] + [f"Q: {a.question}\nA: {a.answer}" for a in s.answers])

    def _refresh(self, s: Session) -> None:
        """Extract from the whole conversation (cached until it changes), re-apply answers and edits, then route."""
        first_extraction = s.draft is None
        conversation, fresh = self._conversation(s), []
        if s.extracted is None or s.extracted_from != conversation:
            # a model could echo something odd: scan its output, and cache only the redacted version
            s.extracted, fresh = redact_draft(self.adapter.extract(conversation, s.ticket))
            s.extracted_from = conversation
        draft = s.extracted.model_copy(deep=True)  # answers and edits below must not change the cache
        for a in s.answers:
            apply_answer(a.question_id, draft, a.answer, s.ticket)
        draft = draft.model_copy(update=s.manual)
        if draft.duration_minutes is None and draft.start_time and draft.end_time:
            diff = minutes_between(draft.start_time, draft.end_time)
            draft.duration_minutes = diff if diff > 0 else None
        s.draft, findings = redact_draft(draft)
        findings = fresh + findings
        if first_extraction:
            s.to(State.EXTRACTED, f"extracted by {self.adapter.name}")
        if findings:
            return self._block(s, findings)

        s.questions = followup_questions(s.draft, s.ticket)
        if not s.questions:
            if s.chat and s.chat[-1].role == "technician":
                s.chat.append(ChatMessage(role="assistant", text="All set. Please review the report and approve it."))
            s.pending_question_id = None
            s.to(State.READY_FOR_REVIEW, "all checks passed")
            return
        first = s.questions[0]
        if s.pending_question_id != first.id:
            last = s.chat[-1] if s.chat else None
            again = last and last.role == "technician" and last.question_id == first.id
            s.chat.append(ChatMessage(role="assistant", question_id=first.id,
                                      text=("Sorry, I still need this: " if again else "") + first.text))
            s.pending_question_id = first.id
        s.to(State.NEEDS_FOLLOWUP, first.id)


def appointment_payload(s: Session) -> dict:
    d, t = s.draft, s.ticket
    day = datetime.fromisoformat(t.scheduled_start)

    def at(hhmm: str) -> str:
        h, m = map(int, hhmm.split(":"))
        return day.replace(hour=h, minute=m, second=0).isoformat()

    lines = {
        "Problem found": d.problem_found, "Work done": d.work_done, "Parts used": ", ".join(d.parts_used),
        "Parts to order": ", ".join(d.parts_to_order), "Status": d.status.value,
        "Follow-up": d.follow_up_action, "Customer sign-off": d.customer_signoff,
    }
    return {
        "subject": f"Service report {t.ticket_id}: {t.title}",
        "regardingobjectid_incident@odata.bind": f"/incidents({t.ticket_id})",
        "scheduledstart": at(d.start_time),
        "scheduledend": at(d.end_time),
        "actualdurationminutes": d.duration_minutes,
        "description": "\n".join(f"{k}: {v}" for k, v in lines.items() if v),
        "td_problemfound": d.problem_found,
        "td_workdone": d.work_done,
        "td_partsused": ", ".join(d.parts_used),
        "td_partstoorder": ", ".join(d.parts_to_order),
        "td_servicestatus": d.status.value,
        "td_followupaction": d.follow_up_action,
        "td_customersignoff": d.customer_signoff,
        "td_technician": t.technician,
        "td_approvedby": s.approved_by,
    }
