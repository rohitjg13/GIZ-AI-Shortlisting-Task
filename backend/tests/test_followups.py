from backend.adapters.rules import extract
from backend.app.models import ReportDraft, Status
from backend.state_machine.followups import apply_answer, followup_questions


def ids(draft, ticket):
    return [q.id for q in followup_questions(draft, ticket)]


def test_complete_note_needs_no_followup(notes, tickets):
    t = tickets["TKT-1001"]
    assert ids(extract(notes["tkt1001_complete"], t), t) == []


def test_missing_required_fields_produce_short_questions(tickets):
    t = tickets["TKT-1002"]
    questions = followup_questions(ReportDraft(), t)
    assert [q.id for q in questions] == ["missing_work_done", "missing_start_time", "missing_end_time", "missing_status"]
    assert all(q.kind == "missing" and len(q.text) < 80 for q in questions)


def test_resolved_with_parts_to_order_is_a_contradiction(tickets):
    t = tickets["TKT-1004"]
    d = ReportDraft(work_done="x", start_time="08:00", end_time="09:00", status="resolved", parts_to_order=["antenna"])
    assert ids(d, t) == ["resolved_but_parts_to_order"]


def test_end_before_start_is_a_contradiction(notes, tickets):
    t = tickets["TKT-1005"]
    assert "end_before_start" in ids(extract(notes["tkt1005_time_signoff"], t), t)


def test_duration_must_match_start_and_end_within_tolerance(tickets):
    t = tickets["TKT-1006"]
    base = dict(work_done="x", start_time="14:00", end_time="15:00", status="resolved")
    assert ids(ReportDraft(**base, duration_minutes=180), t) == ["duration_mismatch"]
    assert ids(ReportDraft(**base, duration_minutes=65), t) == []  # 5 min off: within tolerance


def test_device_in_note_must_match_ticket_device(notes, tickets):
    t = tickets["TKT-1004"]
    assert "device_mismatch" in ids(extract(notes["tkt1004_contradictions"], t), t)
    base = dict(work_done="x", start_time="08:00", end_time="09:00", status="resolved")
    assert ids(ReportDraft(**base, device_mentioned="AirLink AP3"), t) == []
    assert ids(ReportDraft(**base, device_mentioned="the access point"), t) == []  # generic, not compared
    assert ids(ReportDraft(**base, device_mentioned="AER-Link AP-3"), t) == []  # brand misheard, code matches
    assert ids(ReportDraft(**base, device_mentioned="AER-Link AP-5"), t) == ["device_mismatch"]


def test_signoff_without_customer_on_site_is_a_contradiction(notes, tickets):
    t = tickets["TKT-1005"]
    draft = extract(notes["tkt1005_time_signoff"], t)
    assert draft.customer_on_site is False and draft.customer_signoff
    assert "absent_customer_signoff" in ids(draft, t)


def test_short_answers_resolve_their_question(tickets):
    t = tickets["TKT-1002"]
    d = ReportDraft(work_done="Swapped the PSU", start_time="13:30")
    apply_answer("missing_end_time", d, "14:20", t)
    apply_answer("missing_status", d, "waiting for parts", t)
    assert (d.end_time, d.status) == ("14:20", Status.PENDING_PARTS)
    assert ids(d, t) == []
