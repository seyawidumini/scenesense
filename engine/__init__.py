"""Engine package for SceneSense."""

from engine.coordinator import MysteryEngine
from engine.interviews import (
    CharacterMemoryProjection,
    MockCharacterInterviewService,
    build_character_memory_projection,
)
from engine.session import (
    AccusationRecord,
    DialogueTurn,
    GameSession,
    InvalidStateTransitionError,
    InvestigationState,
    validate_transition,
)
from engine.store import SessionStore

__all__ = [
    "AccusationRecord",
    "CharacterMemoryProjection",
    "DialogueTurn",
    "GameSession",
    "InvalidStateTransitionError",
    "InvestigationState",
    "MockCharacterInterviewService",
    "MysteryEngine",
    "SessionStore",
    "build_character_memory_projection",
    "validate_transition",
]
