import pytest

from backend.state_machine.machine import TRANSITIONS, InvalidTransition, State


def test_every_state_has_a_transition_entry():
    assert set(TRANSITIONS) == set(State)
    assert TRANSITIONS[State.WRITTEN_BACK] == set()  # terminal


def test_happy_path_transitions_are_recorded(session):
    s = session()
    for state in (State.TRANSCRIBED, State.EXTRACTED, State.READY_FOR_REVIEW, State.APPROVED, State.WRITTEN_BACK):
        s.to(state)
    assert s.state == State.WRITTEN_BACK
    assert [h.to_state for h in s.history] == [
        State.TRANSCRIBED, State.EXTRACTED, State.READY_FOR_REVIEW, State.APPROVED, State.WRITTEN_BACK]


@pytest.mark.parametrize("path", [
    [State.APPROVED],  # cannot approve a new session
    [State.TRANSCRIBED, State.READY_FOR_REVIEW],  # must extract first
    [State.TRANSCRIBED, State.EXTRACTED, State.NEEDS_FOLLOWUP, State.APPROVED],  # open questions
    [State.TRANSCRIBED, State.SECRET_BLOCKED, State.APPROVED],  # secret not removed
])
def test_invalid_transitions_raise(session, path):
    s = session()
    with pytest.raises(InvalidTransition):
        for state in path:
            s.to(state)


def test_failed_write_back_can_only_be_retried(session):
    s = session()
    for state in (State.TRANSCRIBED, State.EXTRACTED, State.READY_FOR_REVIEW, State.APPROVED, State.FAILED):
        s.to(state)
    with pytest.raises(InvalidTransition):
        s.to(State.READY_FOR_REVIEW)
    s.to(State.WRITTEN_BACK)
    assert s.state == State.WRITTEN_BACK


def test_actions_check_the_current_state(workflow, session):
    s = session()
    with pytest.raises(InvalidTransition):
        workflow.approve(s)
    with pytest.raises(InvalidTransition):
        workflow.answer(s, "14:00")
