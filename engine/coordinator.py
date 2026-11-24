"""Core coordinator executing investigation actions, evidence unlocks, and accusations."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from engine.interviews import CharacterInterviewPipeline
from engine.session import (
    AccusationRecord,
    DialogueTurn,
    GameSession,
    InvestigationState,
    validate_transition,
)

if TYPE_CHECKING:
    from cases.boundaries import KnowledgeBoundaryService
    from cases.schemas import CaseDefinition, EvidenceDefinition
    from engine.store import SessionStore
    from llm.client import LLMClient


class MysteryEngine:
    """Coordinates player sessions, evidence discovery, interviews, and solution verification."""

    def __init__(
        self,
        case: CaseDefinition,
        boundary: KnowledgeBoundaryService,
        store: SessionStore,
        llm_client: LLMClient | None = None,
    ) -> None:
        self.case = case
        self.boundary = boundary
        self.store = store
        self.pipeline = CharacterInterviewPipeline(case, boundary, llm_client=llm_client)
        self.interviewer = self.pipeline  # Alias for backward compatibility

        # Mapping scenes to location names
        self.scene_locations = {s.scene_id: s.location for s in case.scenes}
        self.evidence_by_id = {ev.evidence_id: ev for ev in case.evidence}

    def start_session(self, case_id: str | None = None) -> GameSession:
        """Create and persist a new player investigation session."""
        target_case_id = case_id or self.case.metadata.case_id
        if target_case_id != self.case.metadata.case_id:
            raise ValueError(f"Unknown case_id: {target_case_id}")

        session_id = f"sess_{uuid.uuid4().hex[:12]}"

        # Initial available evidence
        initial_ev = [ev.evidence_id for ev in self.case.evidence if ev.is_initially_visible_to_player]
        first_scene = self.case.scenes[0]

        session = GameSession(
            session_id=session_id,
            case_id=target_case_id,
            state=InvestigationState.CREATED,
            current_scene_id=first_scene.scene_id,
            current_location=first_scene.location,
            discovered_evidence_ids=initial_ev,
            available_actions=["investigate_location", "interview_character", "transition_state"],
        )

        # Transition to INVESTIGATING
        validate_transition(session.state, InvestigationState.INVESTIGATING)
        session.state = InvestigationState.INVESTIGATING

        self.store.save_session(session)
        return session

    def get_session(self, session_id: str) -> GameSession:
        """Retrieve existing session or raise KeyError."""
        session = self.store.get_session(session_id)
        if not session:
            raise KeyError(f"Session not found: {session_id}")
        return session

    def get_player_evidence(self, session_id: str) -> list[EvidenceDefinition]:
        """Return full evidence records discovered by this session."""
        session = self.get_session(session_id)
        discovered_set = set(session.discovered_evidence_ids)
        return [
            ev for ev in self.case.evidence
            if ev.evidence_id in discovered_set
        ]

    def investigate_location(self, session_id: str, location_or_scene_id: str) -> dict[str, Any]:
        """Investigate a location/scene and discover newly unlockable evidence."""
        session = self.get_session(session_id)
        if session.is_terminal():
            raise ValueError(f"Cannot investigate in terminal state '{session.state.value}'.")

        # Resolve location or scene
        target_scene = next(
            (s for s in self.case.scenes if s.scene_id == location_or_scene_id or s.location == location_or_scene_id),
            None,
        )
        if not target_scene:
            raise ValueError(f"Unknown scene or location: '{location_or_scene_id}'")

        # Update session position
        session.current_scene_id = target_scene.scene_id
        session.current_location = target_scene.location

        current_discovered = set(session.discovered_evidence_ids)
        newly_unlocked: list[str] = []

        # Iteratively check candidate evidence in this scene until no more dependencies unlock
        changed = True
        while changed:
            changed = False
            for ev_id in target_scene.available_evidence_ids:
                if ev_id in current_discovered:
                    continue

                ev = self.evidence_by_id.get(ev_id)
                if not ev:
                    continue

                # Unlock check using prerequisite graph
                if all(req in current_discovered for req in ev.discovery_requirements):
                    current_discovered.add(ev_id)
                    newly_unlocked.append(ev.title)
                    changed = True

        session.discovered_evidence_ids = sorted(current_discovered)
        self.store.save_session(session)

        return {
            "session_id": session.session_id,
            "scene_id": target_scene.scene_id,
            "location": target_scene.location,
            "narrative": target_scene.narrative_description,
            "newly_unlocked_evidence": newly_unlocked,
            "total_discovered_count": len(session.discovered_evidence_ids),
        }

    def interview_character(
        self, session_id: str, character_id: str, question: str
    ) -> DialogueTurn:
        """Conduct an interview turn with a character constrained by their knowledge."""
        session = self.get_session(session_id)
        if session.is_terminal():
            raise ValueError(f"Cannot interview in terminal state '{session.state.value}'.")

        response_text = self.pipeline.execute_interview_turn(
            character_id=character_id,
            question=question,
            discovered_evidence_ids=set(session.discovered_evidence_ids),
            conversation_history=session.conversation_history,
        )

        turn = DialogueTurn(
            speaker="player",
            target_character_id=character_id,
            question=question,
            response=response_text,
        )

        session.conversation_history.append(turn)
        self.store.save_session(session)
        return turn

    def submit_accusation(
        self, session_id: str, suspect_id: str, cited_evidence_ids: list[str]
    ) -> AccusationRecord:
        """Evaluate a formal accusation against the case solution and player discoveries."""
        session = self.get_session(session_id)
        if session.is_terminal():
            raise ValueError(f"Session '{session_id}' is already closed in state '{session.state.value}'.")

        # Validation: cited evidence MUST be in player's discovered evidence
        player_ev_set = set(session.discovered_evidence_ids)
        invalid_citations = [eid for eid in cited_evidence_ids if eid not in player_ev_set]
        if invalid_citations:
            raise ValueError(
                f"Cannot cite undiscovered evidence: {', '.join(invalid_citations)}"
            )

        sol = self.case.solution
        is_correct_suspect = (suspect_id == sol.responsible_character_id)

        # To be supported, must cite key evidence linking the suspect to the theft and clock
        solution_key_evidence = {step.evidence_id for step in sol.evidence_chain}
        cited_set = set(cited_evidence_ids)
        key_matches = solution_key_evidence.intersection(cited_set)

        # Requires correct suspect and citing at least 3 critical chain links
        is_supported = is_correct_suspect and (len(key_matches) >= 3)

        if is_supported:
            notes = (
                f"Accusation validated! {suspect_id.capitalize()} is definitively linked to the theft "
                f"via {len(key_matches)} critical evidence items ({', '.join(sorted(key_matches))}). "
                f"The case is solved."
            )
        elif is_correct_suspect:
            notes = (
                f"Suspect {suspect_id.capitalize()} is suspected, but the cited evidence is insufficient "
                f"to prove guilt beyond a reasonable doubt ({len(key_matches)}/3 required key clues)."
            )
        else:
            notes = (
                f"Accusation refuted. Evidence fails to link {suspect_id.capitalize()} as the perpetrator."
            )

        accusation_record = AccusationRecord(
            suspect_character_id=suspect_id,
            cited_evidence_ids=cited_evidence_ids,
            is_correct_suspect=is_correct_suspect,
            is_supported=is_supported,
            evaluation_notes=notes,
        )

        session.accusation = accusation_record

        # Transition to ACCUSATION_SUBMITTED -> COMPLETED
        validate_transition(session.state, InvestigationState.ACCUSATION_SUBMITTED)
        session.state = InvestigationState.ACCUSATION_SUBMITTED

        validate_transition(session.state, InvestigationState.COMPLETED)
        session.state = InvestigationState.COMPLETED

        self.store.save_session(session)
        return accusation_record
