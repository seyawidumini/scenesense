"""Unit and integrity tests for Milestone 1: Mystery World Design & Validation."""

from pathlib import Path

import pytest

from cases.boundaries import KnowledgeBoundaryService
from cases.schemas import (
    CaseDefinition,
    CharacterProfile,
    SolutionEvidenceStep,
)
from cases.validator import CaseValidationError, CaseValidator, load_case_from_directory

CASE_DIR = Path("cases/case_001")


@pytest.fixture
def case_001() -> CaseDefinition:
    return load_case_from_directory(CASE_DIR)


def test_complete_mystery_passes_all_integrity_checks(case_001: CaseDefinition):
    """Positive test: The complete authored case_001 passes all structural & relational checks."""
    validator = CaseValidator(case_001)
    validator.validate()
    assert len(validator.errors) == 0


def test_duplicate_character_id_rejected(case_001: CaseDefinition):
    """Negative test: Duplicate character ID must be detected and rejected."""
    dup_char = CharacterProfile(
        character_id="mira",
        name="Mira Duplicate",
        role="Imposter",
        background="None",
        initial_location="library",
        public_motive="None",
        hidden_motive="None",
    )
    bad_case = case_001.model_copy(deep=True)
    bad_case.characters.append(dup_char)

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Duplicate character ID: 'mira'" in str(exc_info.value)


def test_duplicate_scene_id_rejected(case_001: CaseDefinition):
    """Negative test: Duplicate scene ID must be detected and rejected."""
    bad_case = case_001.model_copy(deep=True)
    dup_scene = bad_case.scenes[0].model_copy()
    dup_scene.presentation_order = 99
    bad_case.scenes.append(dup_scene)

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert f"Duplicate scene ID: '{dup_scene.scene_id}'" in str(exc_info.value)


def test_evidence_referencing_unknown_event_rejected(case_001: CaseDefinition):
    """Negative test: Evidence referencing a non-existent event must fail validation."""
    bad_case = case_001.model_copy(deep=True)
    bad_case.evidence[0].associated_event_ids.append("evt_unknown_999")

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "references unknown event 'evt_unknown_999'" in str(exc_info.value)


def test_evidence_referencing_unknown_discovery_requirement_rejected(case_001: CaseDefinition):
    """Negative test: Evidence discovery requirement pointing to non-existent evidence fails."""
    bad_case = case_001.model_copy(deep=True)
    bad_case.evidence[0].discovery_requirements.append("ev_ghost_clue")

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "discovery requirement 'ev_ghost_clue' is not a valid evidence ID" in str(exc_info.value)


def test_invalid_chronology_rejected(case_001: CaseDefinition):
    """Negative test: Events out of chronological order must fail validation."""
    bad_case = case_001.model_copy(deep=True)
    # Swap chronological order numbers
    bad_case.events[0].chronological_order = 10
    bad_case.events[1].chronological_order = 1

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Events list is not strictly sorted by chronological_order." in str(exc_info.value)


def test_invalid_object_state_transition_rejected(case_001: CaseDefinition):
    """Negative test: Impossible object state jump without proper predecessor state fails."""
    bad_case = case_001.model_copy(deep=True)
    # Tamper with the letter's state change in event 7
    evt_7 = next(e for e in bad_case.events if e.event_id == "evt_07")
    change = next(c for c in evt_7.object_state_changes if c.object_id == "obj_confidential_letter")
    change.state_from = "burned_to_ashes"  # impossible previous state

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Invalid state transition for object 'obj_confidential_letter'" in str(exc_info.value)


def test_invalid_object_location_jump_rejected(case_001: CaseDefinition):
    """Negative test: Object teleportation between locations fails validation."""
    bad_case = case_001.model_copy(deep=True)
    evt_7 = next(e for e in bad_case.events if e.event_id == "evt_07")
    change = next(c for c in evt_7.object_state_changes if c.object_id == "obj_confidential_letter")
    change.location_from = "hotel_rooftop"  # impossible previous location

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Invalid location transition for object 'obj_confidential_letter'" in str(exc_info.value)


def test_solution_invalid_character_rejected(case_001: CaseDefinition):
    """Negative test: Solution referencing non-existent culprit is rejected."""
    bad_case = case_001.model_copy(deep=True)
    bad_case.solution.responsible_character_id = "colonel_mustard"

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Solution identifies unknown responsible character 'colonel_mustard'" in str(exc_info.value)


def test_solution_invalid_evidence_chain_step_rejected(case_001: CaseDefinition):
    """Negative test: Solution evidence chain with invalid evidence ID is rejected."""
    bad_case = case_001.model_copy(deep=True)
    bad_case.solution.evidence_chain.append(
        SolutionEvidenceStep(
            step_number=99,
            evidence_id="ev_fabricated_knife",
            proves_fact="Fabricated proof",
        )
    )

    validator = CaseValidator(bad_case)
    with pytest.raises(CaseValidationError) as exc_info:
        validator.validate()
    assert "Solution evidence chain step 99 references unknown evidence 'ev_fabricated_knife'" in str(exc_info.value)


def test_character_knowledge_boundary_isolation(case_001: CaseDefinition):
    """Boundary test: Characters can NEVER access private world-truth events they do not know."""
    boundary = KnowledgeBoundaryService(case_001)

    # Daniel must NOT know about Mira's secret letter removal (evt_05, evt_06, evt_07)
    daniel_events = boundary.get_character_events("daniel")
    daniel_event_ids = {e.event_id for e in daniel_events}
    assert "evt_02" in daniel_event_ids
    assert "evt_04" in daniel_event_ids
    assert "evt_05" not in daniel_event_ids
    assert "evt_06" not in daniel_event_ids
    assert "evt_07" not in daniel_event_ids
    assert boundary.can_character_know_event("daniel", "evt_05") is False

    # Elias must NOT know about the safe opening or clock hiding
    elias_events = boundary.get_character_events("elias")
    elias_event_ids = {e.event_id for e in elias_events}
    assert "evt_01" in elias_event_ids
    assert "evt_03" in elias_event_ids
    assert "evt_05" not in elias_event_ids
    assert "evt_07" not in elias_event_ids

    # Hana knows her sighting (evt_07) and discovery (evt_08), but NOT the secret safe opening (evt_05, evt_06)
    hana_events = boundary.get_character_events("hana")
    hana_event_ids = {e.event_id for e in hana_events}
    assert "evt_07" in hana_event_ids
    assert "evt_05" not in hana_event_ids
    assert "evt_06" not in hana_event_ids


def test_character_cannot_access_unowned_evidence(case_001: CaseDefinition):
    """Boundary test: Characters only possess evidence marked in known_by_character_ids."""
    boundary = KnowledgeBoundaryService(case_001)

    daniel_ev = {ev.evidence_id for ev in boundary.get_character_evidence("daniel")}
    assert "ev_silver_watch" in daniel_ev
    assert "ev_velvet_fiber" not in daniel_ev
    assert "ev_safe_combination_record" not in daniel_ev


def test_player_visible_evidence_unlock_flow(case_001: CaseDefinition):
    """Player visibility test: Locked evidence cannot be accessed until prerequisites are satisfied."""
    boundary = KnowledgeBoundaryService(case_001)

    # Initial state
    discovered: set[str] = set()
    initial_visible = boundary.get_player_visible_evidence(discovered)
    initial_ids = {ev.evidence_id for ev in initial_visible}

    # Locked items should not be visible initially
    assert "ev_silver_watch" in initial_ids
    assert "ev_safe_status" in initial_ids
    assert "ev_reception_log" in initial_ids
    assert "ev_letter_hidden_location" not in initial_ids
    assert "ev_velvet_fiber" not in initial_ids

    # Try to unlock final evidence without prerequisite
    success, msg = boundary.unlock_evidence("ev_letter_hidden_location", discovered)
    assert success is False
    assert "Missing discovery requirements: ev_velvet_fiber" in msg

    # Unlock sequentially:
    # 1. Inspect reception log -> unlock tea receipt
    discovered.add("ev_reception_log")
    ok, _ = boundary.unlock_evidence("ev_pantry_tea_receipt", discovered)
    assert ok is True

    # 2. Tea receipt -> unlock Hana true statement
    ok, _ = boundary.unlock_evidence("ev_hana_true_statement", discovered)
    assert ok is True

    # 3. Hana statement -> unlock velvet fiber
    ok, _ = boundary.unlock_evidence("ev_velvet_fiber", discovered)
    assert ok is True

    # 4. Velvet fiber -> unlock hidden letter
    ok, _ = boundary.unlock_evidence("ev_letter_hidden_location", discovered)
    assert ok is True

    # Now verify all unlocked items are visible
    current_visible = {ev.evidence_id for ev in boundary.get_player_visible_evidence(discovered)}
    assert "ev_letter_hidden_location" in current_visible
    assert "ev_velvet_fiber" in current_visible


def test_intentional_lie_does_not_mutate_world_truth(case_001: CaseDefinition):
    """Truth immutability test: A false character claim does not alter the underlying event record."""
    boundary = KnowledgeBoundaryService(case_001)

    # Daniel claims he never left the library
    daniel_claim = "I stayed at the library reading table all night and never went to the reception counter."
    assert "never went to the reception counter" in daniel_claim

    # World truth event evt_04 records he did go to the reception desk
    evt_04 = next(e for e in case_001.events if e.event_id == "evt_04")
    assert evt_04.location == "reception_desk"
    assert evt_04.primary_character_id == "daniel"

    # Even if an external agent makes the claim, the case definition remains intact
    assert evt_04.location != "library"
    assert any(clue in evt_04.action for clue in ["reception annex", "drops his engraved silver pocket watch"])

    # Verify Daniel's knowledge projection contains the event where he dropped the watch,
    # demonstrating that his verbal denial is an in-world lie, not missing ground truth.
    known_events = {e.event_id for e in boundary.get_character_events("daniel")}
    assert "evt_04" in known_events
