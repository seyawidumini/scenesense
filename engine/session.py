"""State machine, models, and domain logic for SceneSense mystery sessions."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class InvestigationState(str, Enum):
    CREATED = "CREATED"
    INVESTIGATING = "INVESTIGATING"
    ACCUSATION_SUBMITTED = "ACCUSATION_SUBMITTED"
    COMPLETED = "COMPLETED"


class DialogueTurn(BaseModel):
    speaker: str
    target_character_id: str
    question: str
    response: str
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class AccusationRecord(BaseModel):
    suspect_character_id: str
    cited_evidence_ids: list[str]
    is_correct_suspect: bool
    is_supported: bool
    evaluation_notes: str
    submitted_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class GameSession(BaseModel):
    session_id: str
    case_id: str
    state: InvestigationState = InvestigationState.CREATED
    current_scene_id: str
    current_location: str
    discovered_evidence_ids: list[str] = Field(default_factory=list)
    available_actions: list[str] = Field(default_factory=list)
    conversation_history: list[DialogueTurn] = Field(default_factory=list)
    accusation: AccusationRecord | None = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def is_terminal(self) -> bool:
        return self.state in (InvestigationState.ACCUSATION_SUBMITTED, InvestigationState.COMPLETED)


# Valid state machine transitions
VALID_TRANSITIONS: dict[InvestigationState, set[InvestigationState]] = {
    InvestigationState.CREATED: {InvestigationState.INVESTIGATING},
    InvestigationState.INVESTIGATING: {
        InvestigationState.ACCUSATION_SUBMITTED,
        InvestigationState.COMPLETED,
    },
    InvestigationState.ACCUSATION_SUBMITTED: {InvestigationState.COMPLETED},
    InvestigationState.COMPLETED: set(),
}


class InvalidStateTransitionError(Exception):
    """Raised when an illegal transition is attempted on a game session."""


def validate_transition(current: InvestigationState, target: InvestigationState) -> None:
    allowed = VALID_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Invalid transition from state '{current.value}' to '{target.value}'. "
            f"Allowed transitions: {[s.value for s in allowed]}"
        )
