import json

from backend.adapters.mock import MockAdapter
from backend.app.audit import payload_hash
from backend.app.models import ReportDraft
from backend.app.workflow import Workflow, appointment_payload
from backend.state_machine.machine import State

FAKE_PASSWORD = "Sommer2027!"


class SpyAdapter(MockAdapter):
    """Mock backend that records what the model would have been sent."""

    def __init__(self, leak: str = ""):
        super().__init__()
        self.seen: list[str] = []
        self.leak = leak

    def extract(self, note, ticket):
        self.seen.append(note)
        draft = super().extract(note, ticket)
        if self.leak:
            draft.follow_up_action = self.leak
        return draft


def ready(workflow, session, notes, ticket_id="TKT-1001", note="tkt1001_complete"):
    s = session(ticket_id)
    workflow.add_note(s, notes[note])
    assert s.state == State.READY_FOR_REVIEW
    return s


def test_answers_walk_the_session_to_ready_for_review(workflow, session, notes):
    s = session("TKT-1002")
    workflow.add_note(s, notes["tkt1002_missing_info"])
    assert s.state == State.NEEDS_FOLLOWUP and s.pending_question_id == "missing_end_time"
    workflow.answer(s, "14:20")
    assert s.state == State.NEEDS_FOLLOWUP and s.pending_question_id == "missing_status"
    workflow.answer(s, "It's resolved, all ports are up.")
    assert s.state == State.READY_FOR_REVIEW
    assert (s.draft.end_time, s.draft.duration_minutes, s.draft.status.value) == ("14:20", 50, "resolved")
    assert [m.role for m in s.chat] == ["assistant", "technician", "assistant", "technician", "assistant"]


def test_unhelpful_answer_repeats_the_question(workflow, session, notes):
    s = session("TKT-1002")
    workflow.add_note(s, notes["tkt1002_missing_info"])
    workflow.answer(s, "not sure")
    assert s.pending_question_id == "missing_end_time"
    assert s.chat[-1].text.startswith("Sorry, I still need this")


def test_hand_edits_win_over_reextraction(workflow, session, notes):
    s = session("TKT-1002")
    workflow.add_note(s, notes["tkt1002_missing_info"])
    workflow.edit(s, {"work_done": "Replaced PSU, verified 24 ports", "end_time": "14:10"})
    workflow.answer(s, "resolved")
    assert s.state == State.READY_FOR_REVIEW
    assert s.draft.work_done == "Replaced PSU, verified 24 ports" and s.draft.end_time == "14:10"


def test_secret_in_transcript_blocks_and_never_reaches_the_model(dynamics_http, audit, session, notes):
    from backend.app.dynamics import DynamicsClient
    spy = SpyAdapter()
    wf = Workflow(spy, DynamicsClient(http=dynamics_http), audit)
    s = session("TKT-1007")
    wf.add_note(s, notes["tkt1007_secret"])
    assert s.state == State.SECRET_BLOCKED and spy.seen == []
    assert {f.kind for f in s.findings} == {"password", "api_key"}
    assert FAKE_PASSWORD not in s.model_dump_json()
    wf.confirm_redaction(s)
    assert s.state == State.READY_FOR_REVIEW
    assert all(FAKE_PASSWORD not in seen for seen in spy.seen)
    wf.approve(s)
    wf.write_back(s)
    assert FAKE_PASSWORD not in json.dumps(dynamics_http.get("/api/data/v9.2/appointments").json())
    assert FAKE_PASSWORD not in audit.path.read_text()


def test_secret_in_answer_or_form_edit_blocks(workflow, session, notes):
    s = session("TKT-1002")
    workflow.add_note(s, notes["tkt1002_missing_info"])
    workflow.answer(s, "14:20, pw: Hunter22")
    assert s.state == State.SECRET_BLOCKED and "Hunter22" not in s.model_dump_json()
    workflow.confirm_redaction(s)
    workflow.answer(s, "resolved")
    workflow.edit(s, {"customer_signoff": "Signed, wifi password is Fruehling44"})
    assert s.state == State.SECRET_BLOCKED and s.findings[0].field == "customer_signoff"
    workflow.confirm_redaction(s)
    assert s.state == State.READY_FOR_REVIEW and "[REDACTED:wifi_key]" in s.draft.customer_signoff


def test_secret_in_extracted_fields_blocks(dynamics_http, audit, session, notes):
    from backend.app.dynamics import DynamicsClient
    wf = Workflow(SpyAdapter(leak="Remote access token: tok_9f8e7d6c5b4a"), DynamicsClient(http=dynamics_http), audit)
    s = session()
    wf.add_note(s, notes["tkt1001_complete"])
    assert s.state == State.SECRET_BLOCKED and s.findings[0].field == "follow_up_action"
    assert "tok_9f8e7d6c5b4a" not in s.model_dump_json() + s.extracted.model_dump_json()
    wf.confirm_redaction(s)  # reuses the redacted model output: a model that keeps echoing it cannot re-block forever
    assert s.state == State.READY_FOR_REVIEW


def test_hand_edit_reruns_the_rules_but_not_the_model(dynamics_http, audit, session, notes):
    from backend.app.dynamics import DynamicsClient
    spy = SpyAdapter()
    wf = Workflow(spy, DynamicsClient(http=dynamics_http), audit)
    s = session("TKT-1002")
    wf.add_note(s, notes["tkt1002_missing_info"])
    assert s.pending_question_id == "missing_end_time" and len(spy.seen) == 1
    wf.edit(s, {"end_time": "14:20"})
    assert s.pending_question_id == "missing_status" and len(spy.seen) == 1
    wf.answer(s, "resolved")  # a new answer changes the conversation: extract again
    assert s.state == State.READY_FOR_REVIEW and len(spy.seen) == 2 and s.draft.end_time == "14:20"


def test_write_back_rescans_the_payload(workflow, session, notes, dynamics_http):
    s = ready(workflow, session, notes)
    workflow.approve(s)
    s.draft = s.draft.model_copy(update={"work_done": "Reset router, password is Sommer2027!"})  # bypassing the API
    workflow.write_back(s)
    assert s.state == State.SECRET_BLOCKED
    assert dynamics_http.get("/api/data/v9.2/appointments").json()["value"] == []


def test_write_back_creates_appointment_and_updates_incident(workflow, session, notes, dynamics_http):
    s = ready(workflow, session, notes)
    workflow.approve(s, "Jonas Beispiel")
    workflow.write_back(s)
    assert s.state == State.WRITTEN_BACK
    [appt] = dynamics_http.get("/api/data/v9.2/appointments", params={"ticket_id": "TKT-1001"}).json()["value"]
    assert appt["activityid"] == s.appointment_id
    assert appt["scheduledstart"] == "2027-03-08T09:10:00+01:00" and appt["actualdurationminutes"] == 55
    incident = dynamics_http.get("/api/data/v9.2/incidents(TKT-1001)").json()
    assert incident["status"] == "resolved" and incident["td_lastappointmentid"] == s.appointment_id


def test_audit_log_has_one_entry_per_write(workflow, session, notes, audit):
    s = ready(workflow, session, notes)
    workflow.approve(s, "Jonas Beispiel")
    expected = appointment_payload(s)
    workflow.write_back(s)
    post, patch = audit.entries("TKT-1001")
    assert (post["method"], patch["method"]) == ("POST", "PATCH")
    assert post["who"] == "Jonas Beispiel" and post["outcome"] == "ok" and post["at"]
    assert post["payload_sha256"] == payload_hash(expected)
    assert "td_workdone" in post["fields_changed"] and "status" in patch["fields_changed"]


def test_failed_write_back_can_be_retried_without_duplicates(workflow, session, notes, dynamics_http, audit):
    s = ready(workflow, session, notes)
    workflow.approve(s)
    dynamics_http.post("/_mock/fail-next", params={"count": 1})
    workflow.write_back(s)
    assert s.state == State.FAILED and "503" in s.error
    workflow.write_back(s)
    assert s.state == State.WRITTEN_BACK and s.error is None
    assert len(dynamics_http.get("/api/data/v9.2/appointments").json()["value"]) == 1
    assert [e["outcome"] for e in audit.entries()] == ["failed", "ok", "ok"]


def test_patch_failure_after_appointment_retries_only_the_patch(workflow, session, notes, dynamics_http, audit):
    s = ready(workflow, session, notes)
    workflow.approve(s)
    original = workflow.dynamics.update_incident
    calls = {"n": 0}

    def flaky(ticket_id, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            from backend.app.dynamics import DynamicsError
            raise DynamicsError("PATCH -> HTTP 503")
        return original(ticket_id, payload)

    workflow.dynamics.update_incident = flaky
    workflow.write_back(s)
    assert s.state == State.FAILED and s.appointment_id
    workflow.write_back(s)
    assert s.state == State.WRITTEN_BACK
    assert [(e["method"], e["outcome"]) for e in audit.entries()] == [("POST", "ok"), ("PATCH", "failed"), ("PATCH", "ok")]
    assert len(dynamics_http.get("/api/data/v9.2/appointments").json()["value"]) == 1


def test_lenient_draft_parsing():
    d = ReportDraft.model_validate({"status": "Pending parts", "parts_used": "fuser, roller", "start_time": "2:30 pm",
                                    "duration_minutes": "55", "end_time": "25:99"})
    assert (d.status.value, d.parts_used, d.start_time, d.duration_minutes, d.end_time) == (
        "pending_parts", ["fuser", "roller"], "14:30", 55, None)


def test_llm_output_is_grounded_in_what_was_said():
    from backend.adapters.llm import parse_draft
    reply = '{"work_done": "Swapped PSU", "parts_to_order": ["PSU"], "duration_minutes": 60, "status": "resolved", "customer_on_site": true}'
    d = parse_draft(reply, "Swapped the power supply at 13:30.")
    assert (d.parts_to_order, d.duration_minutes, d.status, d.customer_on_site) == ([], None, None, None)
    d = parse_draft(reply, "Swapped the PSU, need to order a spare. Took 60 minutes. Resolved, customer was there.")
    assert (d.parts_to_order, d.duration_minutes, d.status.value, d.customer_on_site) == (["PSU"], 60, "resolved", True)


def test_spoken_times_are_normalised():
    from backend.adapters.rules import normalize_spoken_times
    assert normalize_spoken_times("Arrived at 1330, finished at 8.45, asset AST-2201 at 2 sites") == \
        "Arrived at 13:30, finished at 8:45, asset AST-2201 at 2 sites"
