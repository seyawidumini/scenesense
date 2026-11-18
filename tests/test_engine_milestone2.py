"""Integration and unit tests for Milestone 2 stateful mystery engine."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.coordinator import MysteryEngine
from engine.interviews import build_character_memory_projection
from engine.session import (
    InvalidStateTransitionError,
    InvestigationState,
    validate_transition,
)
from engine.store import SessionStore

CASE_DIR = Path("cases/case_001")


@pytest.fixture
def temp_store(tmp_path: Path) -> SessionStore:
    db_file = tmp_path / "test_sessions.db"
    return SessionStore(db_file)


@pytest.fixture
def fresh_engine(temp_store: SessionStore) -> MysteryEngine:
    case_def = load_case_from_directory(CASE_DIR)
    boundary = KnowledgeBoundaryService(case_def)
    return MysteryEngine(case=case_def, boundary=boundary, store=temp_store)


@pytest.fixture
def test_client() -> TestClient:
    return TestClient(app)


# 1. New session creation & persistence
def test_session_creation_and_persistence(fresh_engine: MysteryEngine, temp_store: SessionStore):
    session = fresh_engine.start_session("case_001")
    assert session.session_id.startswith("sess_")
    assert session.state == InvestigationState.INVESTIGATING
    assert len(session.discovered_evidence_ids) == 3  # initial visible evidence

    # Re-read directly from fresh store instance connecting to same SQLite db
    reopened_store = SessionStore(temp_store.db_path)
    resumed = reopened_store.get_session(session.session_id)
    assert resumed is not None
    assert resumed.session_id == session.session_id
    assert resumed.current_scene_id == session.current_scene_id
    assert resumed.discovered_evidence_ids == session.discovered_evidence_ids


# 2. Independent session progress
def test_independent_session_progress(fresh_engine: MysteryEngine):
    s1 = fresh_engine.start_session("case_001")
    s2 = fresh_engine.start_session("case_001")
    assert s1.session_id != s2.session_id

    # Investigate office in s1
    res1 = fresh_engine.investigate_location(s1.session_id, "scene_05")
    assert "Master Safe Authorization Registry" in res1["newly_unlocked_evidence"]

    # Verify s2 was not mutated
    s2_current = fresh_engine.get_session(s2.session_id)
    assert s2_current.current_scene_id == "scene_01"
    assert len(s2_current.discovered_evidence_ids) == 3
    assert "ev_safe_combination_record" not in s2_current.discovered_evidence_ids


# 3. Valid and invalid state transitions
def test_state_transitions():
    # Valid transitions
    validate_transition(InvestigationState.CREATED, InvestigationState.INVESTIGATING)
    validate_transition(InvestigationState.INVESTIGATING, InvestigationState.ACCUSATION_SUBMITTED)
    validate_transition(InvestigationState.ACCUSATION_SUBMITTED, InvestigationState.COMPLETED)

    # Invalid transitions
    with pytest.raises(InvalidStateTransitionError):
        validate_transition(InvestigationState.COMPLETED, InvestigationState.INVESTIGATING)

    with pytest.raises(InvalidStateTransitionError):
        validate_transition(InvestigationState.CREATED, InvestigationState.COMPLETED)


# 4. Evidence unlock prerequisites and preventing ID guessing
def test_evidence_unlock_prerequisites_and_anti_guessing(fresh_engine: MysteryEngine):
    session = fresh_engine.start_session("case_001")
    assert "ev_letter_hidden_location" not in session.discovered_evidence_ids

    # Trying to investigate scene_06 before satisfying prerequisites should NOT unlock the letter
    res = fresh_engine.investigate_location(session.session_id, "scene_06")
    assert "Recovered 1928 Blackwood Confession Letter" not in res["newly_unlocked_evidence"]
    assert "ev_letter_hidden_location" not in fresh_engine.get_session(session.session_id).discovered_evidence_ids


# 5. Character knowledge boundary projection safety
def test_character_memory_projection_safety():
    case_def = load_case_from_directory(CASE_DIR)
    boundary = KnowledgeBoundaryService(case_def)

    # Daniel's projection must never include the safe opening or clock hiding events
    daniel_proj = build_character_memory_projection("daniel", case_def, boundary)
    assert daniel_proj.character_id == "daniel"
    for summary in daniel_proj.known_event_summaries:
        assert "private_office" not in summary
        assert "grandfather clock" not in summary
        assert "confidential letter" not in summary

    # Elias's projection must not contain Mira's safe unlocking
    elias_proj = build_character_memory_projection("elias", case_def, boundary)
    for summary in elias_proj.known_event_summaries:
        assert "wall safe" not in summary


# 6. Mock character interview and history persistence
def test_mock_character_interview_and_history(fresh_engine: MysteryEngine):
    session = fresh_engine.start_session("case_001")

    # Initial query about library/alibi
    turn1 = fresh_engine.interview_character(session.session_id, "daniel", "What is your alibi for tonight?")
    assert "reading table in the library" in turn1.response

    # Query directly confronting with the watch
    turn2 = fresh_engine.interview_character(session.session_id, "daniel", "I found your silver pocket watch behind the counter!")
    assert "Daniel stiffens and touches his empty vest pocket" in turn2.response

    # Verify conversation history persisted in session
    resumed = fresh_engine.get_session(session.session_id)
    assert len(resumed.conversation_history) == 2
    assert resumed.conversation_history[0].question == "What is your alibi for tonight?"
    assert resumed.conversation_history[1].target_character_id == "daniel"


# 7. Accusation evaluation: valid and invalid paths
def test_accusation_flows(fresh_engine: MysteryEngine):
    session = fresh_engine.start_session("case_001")

    # Cannot cite undiscovered evidence
    with pytest.raises(ValueError) as exc_info:
        fresh_engine.submit_accusation(session.session_id, "mira", ["ev_letter_hidden_location"])
    assert "Cannot cite undiscovered evidence" in str(exc_info.value)

    # Wrong suspect accusation
    rec_wrong = fresh_engine.submit_accusation(
        session.session_id, "daniel", ["ev_silver_watch", "ev_reception_log"]
    )
    assert rec_wrong.is_correct_suspect is False
    assert rec_wrong.is_supported is False
    assert fresh_engine.get_session(session.session_id).is_terminal() is True

    # Attempting to act on completed session fails
    with pytest.raises(ValueError) as term_err:
        fresh_engine.investigate_location(session.session_id, "scene_02")
    assert "terminal state" in str(term_err.value)


# 8. Full end-to-end authorized solution walkthrough
def test_full_successful_investigation_walkthrough(fresh_engine: MysteryEngine):
    session = fresh_engine.start_session("case_001")
    sid = session.session_id

    # Step 1: Investigate private office (scene_05) -> unlocks safe combination record AND scratch marks iteratively
    r1 = fresh_engine.investigate_location(sid, "scene_05")
    assert "Master Safe Authorization Registry" in r1["newly_unlocked_evidence"]
    assert "Forensic Tool Mark Analysis" in r1["newly_unlocked_evidence"]

    # Step 2: Interview Hana about pantry -> she denies leaving desk without proof
    turn = fresh_engine.interview_character(sid, "hana", "Were you away from the desk in the pantry?")
    assert "on duty at the front desk all evening" in turn.response

    # Step 3: Investigate reception desk (scene_01) -> unlocks pantry tea receipt
    r3 = fresh_engine.investigate_location(sid, "scene_01")
    assert "Pantry Water Boiler Timestamp Log" in r3["newly_unlocked_evidence"]

    # Step 4: Investigate scene_07 (Hana's true statement)
    r4 = fresh_engine.investigate_location(sid, "scene_07")
    assert "Hana's Formal Deposition" in r4["newly_unlocked_evidence"]

    # Step 5: Investigate south corridor (scene_06) -> unlocks velvet fiber AND recovered letter iteratively
    r5 = fresh_engine.investigate_location(sid, "scene_06")
    assert "Midnight Blue Velvet Threads" in r5["newly_unlocked_evidence"]
    assert "Recovered 1928 Blackwood Confession Letter" in r5["newly_unlocked_evidence"]

    # Step 6: Submit final accusation citing critical chain
    cited = [
        "ev_safe_combination_record",
        "ev_scratch_marks",
        "ev_hana_true_statement",
        "ev_velvet_fiber",
        "ev_letter_hidden_location",
    ]
    result = fresh_engine.submit_accusation(sid, "mira", cited)
    assert result.is_correct_suspect is True
    assert result.is_supported is True
    assert "Accusation validated! Mira is definitively linked" in result.evaluation_notes


# 9. FastAPI HTTP Endpoints test
def test_api_investigation_endpoints(test_client: TestClient):
    # Public case endpoint
    case_resp = test_client.get("/case")
    assert case_resp.status_code == 200
    case_data = case_resp.json()
    assert case_data["case_id"] == "case_001"
    assert "solution" not in case_data  # Solution must never be leaked

    # Start session
    sess_resp = test_client.post("/sessions")
    assert sess_resp.status_code == 201
    sess_data = sess_resp.json()
    sid = sess_data["session_id"]
    assert sid.startswith("sess_")
    assert sess_data["state"] == "INVESTIGATING"

    # Fetch evidence list
    ev_resp = test_client.get(f"/sessions/{sid}/evidence")
    assert ev_resp.status_code == 200
    initial_ev = ev_resp.json()
    assert len(initial_ev) == 3
    for ev in initial_ev:
        assert "evidence_id" in ev
        assert "description" in ev

    # Investigate location
    inv_resp = test_client.post(
        f"/sessions/{sid}/investigate",
        json={"location_or_scene_id": "scene_05"},
    )
    assert inv_resp.status_code == 200
    inv_data = inv_resp.json()
    assert inv_data["location"] == "private_office"

    # Interview character
    int_resp = test_client.post(
        f"/sessions/{sid}/interview",
        json={"character_id": "elias", "question": "Why did you offer cash to Hana?"},
    )
    assert int_resp.status_code == 200
    int_data = int_resp.json()
    assert "Guilty of overzealous journalism" in int_data["response"]

    # Accuse (premature with undiscovered evidence)
    bad_accuse = test_client.post(
        f"/sessions/{sid}/accuse",
        json={"suspect_character_id": "mira", "cited_evidence_ids": ["ev_letter_hidden_location"]},
    )
    assert bad_accuse.status_code == 400
    assert "Cannot cite undiscovered evidence" in bad_accuse.json()["detail"]
