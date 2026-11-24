"""Engine package for SceneSense."""

from engine.coordinator import MysteryEngine
from engine.interviews import (
    CharacterInterviewLLMClient,
    CharacterInterviewPipeline,
    CharacterMemoryProjection,
    MockCharacterInterviewService,
    ScriptedDialogueRule,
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
    "CharacterInterviewLLMClient",
    "CharacterInterviewPipeline",
    "CharacterMemoryProjection",
    "DialogueTurn",
    "GameSession",
    "InvalidStateTransitionError",
    "InvestigationState",
    "MockCharacterInterviewService",
    "MysteryEngine",
    "ScriptedDialogueRule",
    "SessionStore",
    "build_character_memory_projection",
    "validate_transition",
]
