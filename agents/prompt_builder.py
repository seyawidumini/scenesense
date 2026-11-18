"""Character prompt builder and safety validation for boundary-bounded agents."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from engine.interviews import CharacterMemoryProjection
    from engine.session import DialogueTurn


class CharacterPromptPackage(BaseModel):
    """Encapsulates the generated prompt and safety audit metadata."""

    system_prompt: str
    user_prompt: str
    character_id: str
    authorized_facts_count: int
    authorized_evidence_count: int
    prohibited_keywords: list[str] = Field(default_factory=list)


# Authoritative secret tokens that must NEVER appear in character prompts
FORBIDDEN_GROUND_TRUTH_TOKENS: dict[str, list[str]] = {
    "all": [
        "solution.json",
        "responsible_character_id",
        "evidence_chain",
        "staged_forced_open",
        "Master safe combination dial code: 4-2-9-1",
    ],
    # Characters who do not know Mira's secret relocation
    "daniel": [
        "grandfather clock",
        "clock's pendulum",
        "velvet folio",
        "blue velvet threads",
        "staged scratch marks",
        "brass opener",
    ],
    "elias": [
        "grandfather clock",
        "clock's pendulum",
        "velvet folio",
        "blue velvet threads",
        "staged scratch marks",
    ],
    "hana": [
        "staged scratch marks",
        "brass opener",
        "safe combination registry",
    ],
}


class PromptSafetyViolationError(Exception):
    """Raised when an unauthorized secret or unpermitted fact is detected in a prompt."""


class CharacterPromptBuilder:
    """Builds structured, knowledge-isolated system and user prompts for character agents."""

    @staticmethod
    def build_prompt_package(
        projection: CharacterMemoryProjection,
        player_question: str,
        conversation_history: list[DialogueTurn] | None = None,
        confronted_evidence_titles: list[str] | None = None,
    ) -> CharacterPromptPackage:
        """Construct a safe prompt package strictly from the character's memory projection."""
        history = conversation_history or []
        confronted = confronted_evidence_titles or []

        # System prompt: Roleplay rules and boundary instructions
        traits_str = ", ".join(projection.personality_traits)
        facts_block = "\n".join(
            f"- {fact}" for fact in projection.known_event_summaries
        ) or "- No specific historical events recorded."
        evidence_block = "\n".join(
            f"- {title}" for title in projection.known_evidence_titles
        ) or "- No physical evidence held or observed."

        confronted_block = (
            "\n".join(f"- The detective presents: {title}" for title in confronted)
            if confronted
            else "- No physical clues currently presented."
        )

        system_prompt = f"""You are {projection.name}, the {projection.role} at the Blackwood Hotel.
Personality traits: {traits_str}.
Public motive / stance: {projection.public_motive}

STRICT BOUNDARY CONSTRAINTS:
1. You only know what you have personally experienced, observed, or been told as documented below.
2. If asked about events, locations, or secrets not in your memories, state that you do not know or decline to speculate.
3. NEVER invent, infer, or acknowledge hidden crimes, solutions, or actions of other characters outside your knowledge.
4. Maintain your public stance and personal composure.

YOUR AUTHORIZED MEMORIES AND KNOWLEDGE:
{facts_block}

PHYSICAL EVIDENCE KNOWN TO YOU:
{evidence_block}

CURRENTLY CONFRONTED EVIDENCE:
{confronted_block}
"""

        # Format recent dialogue history
        history_lines = []
        for turn in history[-4:]:  # last 4 turns for local context
            history_lines.append(f"Detective: {turn.question}")
            history_lines.append(f"{projection.name}: {turn.response}")

        history_str = "\n".join(history_lines) if history_lines else "None."

        user_prompt = f"""Recent conversation history:
{history_str}

Detective asks: "{player_question}"

Respond in-character as {projection.name}, obeying all knowledge boundaries:"""

        package = CharacterPromptPackage(
            system_prompt=system_prompt.strip(),
            user_prompt=user_prompt.strip(),
            character_id=projection.character_id,
            authorized_facts_count=len(projection.known_event_summaries),
            authorized_evidence_count=len(projection.known_evidence_titles),
            prohibited_keywords=FORBIDDEN_GROUND_TRUTH_TOKENS.get(projection.character_id, [])
            + FORBIDDEN_GROUND_TRUTH_TOKENS["all"],
        )

        CharacterPromptBuilder.verify_prompt_safety(package)
        return package

    @staticmethod
    def verify_prompt_safety(package: CharacterPromptPackage) -> None:
        """Deterministic safety check scanning system prompt text for forbidden ground-truth tokens."""
        # System prompt contains the character persona and memory projection.
        # It must never contain forbidden ground truth facts or developer secrets.
        sys_text = package.system_prompt.lower()
        for token in package.prohibited_keywords:
            if token.lower() in sys_text:
                raise PromptSafetyViolationError(
                    f"Prompt safety violation! Prohibited token '{token}' detected in system prompt for '{package.character_id}'."
                )
