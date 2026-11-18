"""Core domain schemas for SceneSense mystery definitions and validation."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class EvidenceType(str, Enum):
    WITNESS_STATEMENT = "witness_statement"
    HOTEL_RECORD = "hotel_record"
    PHYSICAL_OBJECT = "physical_object"
    WRITTEN_NOTE = "written_note"
    TIMELINE_OBSERVATION = "timeline_observation"


class CaseMetadata(BaseModel):
    case_id: str
    title: str
    version: str = "1.0.0"
    setting: str
    summary: str
    author: str
    difficulty: str = "medium"


class CharacterProfile(BaseModel):
    character_id: str
    name: str
    role: str
    background: str
    personality_traits: list[str] = Field(default_factory=list)
    initial_location: str
    secrets: list[str] = Field(default_factory=list)
    public_motive: str
    hidden_motive: str


class SceneDefinition(BaseModel):
    scene_id: str
    title: str
    location: str
    in_world_time: str
    presentation_order: int
    participants: list[str]
    narrative_description: str
    associated_event_ids: list[str] = Field(default_factory=list)
    available_evidence_ids: list[str] = Field(default_factory=list)
    knowledge_changes: list[str] = Field(default_factory=list)


class ObjectStateChange(BaseModel):
    object_id: str
    state_from: str
    state_to: str
    location_from: str
    location_to: str


class EventDefinition(BaseModel):
    event_id: str
    chronological_order: int
    in_world_time: str
    location: str
    primary_character_id: str
    witness_character_ids: list[str] = Field(default_factory=list)
    action: str
    object_state_changes: list[ObjectStateChange] = Field(default_factory=list)
    associated_evidence_ids: list[str] = Field(default_factory=list)
    known_by_character_ids: list[str] = Field(default_factory=list)
    is_secret: bool = False
    notes: str = ""


class EvidenceDefinition(BaseModel):
    evidence_id: str
    title: str
    evidence_type: EvidenceType
    description: str
    source_location: str
    associated_event_ids: list[str] = Field(default_factory=list)
    known_by_character_ids: list[str] = Field(default_factory=list)
    discovery_requirements: list[str] = Field(default_factory=list)
    supports_claims: list[str] = Field(default_factory=list)
    contradicts_claims: list[str] = Field(default_factory=list)
    is_initially_visible_to_player: bool = False


class SolutionEvidenceStep(BaseModel):
    step_number: int
    evidence_id: str
    proves_fact: str
    refutes_claim_or_alibi: str | None = None


class CaseSolution(BaseModel):
    case_id: str
    responsible_character_id: str
    motive: str
    narrative_explanation: str
    staged_details: list[str] = Field(default_factory=list)
    evidence_chain: list[SolutionEvidenceStep] = Field(default_factory=list)
    red_herrings_resolved: list[dict[str, str]] = Field(default_factory=list)


class CaseDefinition(BaseModel):
    metadata: CaseMetadata
    characters: list[CharacterProfile]
    scenes: list[SceneDefinition]
    events: list[EventDefinition]
    evidence: list[EvidenceDefinition]
    solution: CaseSolution
