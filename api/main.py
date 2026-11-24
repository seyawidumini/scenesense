"""FastAPI application for SceneSense mystery investigation engine."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, status

from api.schemas import (
    AccusationRequestDTO,
    AccusationResponseDTO,
    CasePublicDTO,
    EvidencePublicDTO,
    InterviewRequestDTO,
    InterviewResponseDTO,
    InvestigateRequestDTO,
    InvestigateResponseDTO,
    SessionResponseDTO,
)
from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.coordinator import MysteryEngine
from engine.store import SessionStore
from llm import LLMProviderError

app = FastAPI(
    title="SceneSense API",
    version="0.2.0",
    description="Playable AI detective mystery and evaluation engine.",
)

# Engine bootstrap
CASE_DIR = Path(os.environ.get("SCENESENSE_CASE_DIR", "cases/case_001"))
DB_PATH = Path(os.environ.get("SCENESENSE_DB_PATH", "data/sessions.db"))

case_def = load_case_from_directory(CASE_DIR)
boundary_service = KnowledgeBoundaryService(case_def)
session_store = SessionStore(DB_PATH)
engine = MysteryEngine(case=case_def, boundary=boundary_service, store=session_store)


@app.get("/health")
def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok"}


@app.get("/case", response_model=CasePublicDTO)
def get_public_case_info() -> CasePublicDTO:
    """Retrieve public case metadata without exposing solution or hidden events."""
    meta = case_def.metadata
    return CasePublicDTO(
        case_id=meta.case_id,
        title=meta.title,
        setting=meta.setting,
        summary=meta.summary,
        difficulty=meta.difficulty,
    )


@app.post("/sessions", response_model=SessionResponseDTO, status_code=status.HTTP_201_CREATED)
def create_session() -> SessionResponseDTO:
    """Start a new independent player investigation session."""
    session = engine.start_session()
    return SessionResponseDTO(
        session_id=session.session_id,
        case_id=session.case_id,
        state=session.state.value,
        current_scene_id=session.current_scene_id,
        current_location=session.current_location,
        discovered_evidence_ids=session.discovered_evidence_ids,
        available_actions=session.available_actions,
        is_completed=session.is_terminal(),
    )


@app.get("/sessions/{session_id}", response_model=SessionResponseDTO)
def get_session_state(session_id: str) -> SessionResponseDTO:
    """Retrieve the current state of a player session."""
    try:
        session = engine.get_session(session_id)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )

    return SessionResponseDTO(
        session_id=session.session_id,
        case_id=session.case_id,
        state=session.state.value,
        current_scene_id=session.current_scene_id,
        current_location=session.current_location,
        discovered_evidence_ids=session.discovered_evidence_ids,
        available_actions=session.available_actions,
        is_completed=session.is_terminal(),
    )


@app.get("/sessions/{session_id}/evidence", response_model=list[EvidencePublicDTO])
def list_session_evidence(session_id: str) -> list[EvidencePublicDTO]:
    """List all evidence discovered by this session. Undiscovered clues are never returned."""
    try:
        evidence_list = engine.get_player_evidence(session_id)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )

    return [
        EvidencePublicDTO(
            evidence_id=ev.evidence_id,
            title=ev.title,
            evidence_type=ev.evidence_type.value,
            description=ev.description,
            source_location=ev.source_location,
        )
        for ev in evidence_list
    ]


@app.post("/sessions/{session_id}/investigate", response_model=InvestigateResponseDTO)
def investigate_scene(
    session_id: str, payload: InvestigateRequestDTO
) -> InvestigateResponseDTO:
    """Inspect a scene/location and unlock newly available evidence based on prerequisites."""
    try:
        result = engine.investigate_location(session_id, payload.location_or_scene_id)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    except LLMProviderError as err:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(err))

    return InvestigateResponseDTO(**result)


@app.post("/sessions/{session_id}/interview", response_model=InterviewResponseDTO)
def interview_character(
    session_id: str, payload: InterviewRequestDTO
) -> InterviewResponseDTO:
    """Interrogate a character using boundary-filtered knowledge projection."""
    try:
        turn = engine.interview_character(
            session_id=session_id,
            character_id=payload.character_id,
            question=payload.question,
        )
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    except LLMProviderError as err:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(err))

    return InterviewResponseDTO(
        speaker=turn.speaker,
        target_character_id=turn.target_character_id,
        question=turn.question,
        response=turn.response,
        timestamp=turn.timestamp,
    )


@app.post("/sessions/{session_id}/accuse", response_model=AccusationResponseDTO)
def submit_accusation(
    session_id: str, payload: AccusationRequestDTO
) -> AccusationResponseDTO:
    """Submit a formal accusation citing discovered evidence against the suspect."""
    try:
        accusation = engine.submit_accusation(
            session_id=session_id,
            suspect_id=payload.suspect_character_id,
            cited_evidence_ids=payload.cited_evidence_ids,
        )
        session = engine.get_session(session_id)
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))
    except LLMProviderError as err:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(err))

    return AccusationResponseDTO(
        suspect_character_id=accusation.suspect_character_id,
        is_supported=accusation.is_supported,
        evaluation_notes=accusation.evaluation_notes,
        submitted_at=accusation.submitted_at,
        session_state=session.state.value,
    )
