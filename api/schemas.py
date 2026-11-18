"""Public and player-facing DTO schemas for SceneSense investigation API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CasePublicDTO(BaseModel):
    case_id: str
    title: str
    setting: str
    summary: str
    difficulty: str


class SessionResponseDTO(BaseModel):
    session_id: str
    case_id: str
    state: str
    current_scene_id: str
    current_location: str
    discovered_evidence_ids: list[str]
    available_actions: list[str]
    is_completed: bool


class EvidencePublicDTO(BaseModel):
    evidence_id: str
    title: str
    evidence_type: str
    description: str
    source_location: str


class InvestigateRequestDTO(BaseModel):
    location_or_scene_id: str = Field(
        ..., description="The scene ID (e.g. scene_05) or location name to inspect"
    )


class InvestigateResponseDTO(BaseModel):
    session_id: str
    scene_id: str
    location: str
    narrative: str
    newly_unlocked_evidence: list[str]
    total_discovered_count: int


class InterviewRequestDTO(BaseModel):
    character_id: str = Field(..., description="Target character identifier (e.g. 'mira')")
    question: str = Field(..., description="The interrogation question")


class InterviewResponseDTO(BaseModel):
    speaker: str
    target_character_id: str
    question: str
    response: str
    timestamp: str


class AccusationRequestDTO(BaseModel):
    suspect_character_id: str = Field(..., description="Identified culprit (e.g. 'mira')")
    cited_evidence_ids: list[str] = Field(
        ..., description="List of discovered evidence IDs supporting the accusation"
    )


class AccusationResponseDTO(BaseModel):
    suspect_character_id: str
    is_supported: bool
    evaluation_notes: str
    submitted_at: str
    session_state: str
