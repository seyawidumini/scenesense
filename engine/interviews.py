"""Character memory projection and deterministic mock dialogue engine."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from cases.boundaries import KnowledgeBoundaryService
    from cases.schemas import CaseDefinition, EventDefinition, EvidenceDefinition


class CharacterMemoryProjection(BaseModel):
    """A safe, boundary-filtered projection of what a character knows."""

    character_id: str
    name: str
    role: str
    known_event_summaries: list[str] = Field(default_factory=list)
    known_evidence_titles: list[str] = Field(default_factory=list)
    public_motive: str
    personality_traits: list[str] = Field(default_factory=list)


def build_character_memory_projection(
    character_id: str,
    case: CaseDefinition,
    boundary: KnowledgeBoundaryService,
) -> CharacterMemoryProjection:
    """Build a projection containing strictly the character's permitted knowledge."""
    char = next((c for c in case.characters if c.character_id == character_id), None)
    if not char:
        raise ValueError(f"Unknown character: {character_id}")

    known_events: list[EventDefinition] = boundary.get_character_events(character_id)
    known_evidence: list[EvidenceDefinition] = boundary.get_character_evidence(character_id)

    event_summaries = [
        f"At {e.in_world_time} ({e.location}): {e.action}" for e in known_events
    ]
    evidence_titles = [ev.title for ev in known_evidence]

    return CharacterMemoryProjection(
        character_id=char.character_id,
        name=char.name,
        role=char.role,
        known_event_summaries=event_summaries,
        known_evidence_titles=evidence_titles,
        public_motive=char.public_motive,
        personality_traits=char.personality_traits,
    )


class MockCharacterInterviewService:
    """Provides deterministic, boundary-filtered character responses for mock interviews."""

    def __init__(self, case: CaseDefinition, boundary: KnowledgeBoundaryService) -> None:
        self.case = case
        self.boundary = boundary

    def generate_response(
        self,
        character_id: str,
        question: str,
        discovered_evidence_ids: set[str],
    ) -> str:
        """Generate a deterministic response adhering to the character's knowledge boundary."""
        char = next((c for c in self.case.characters if c.character_id == character_id), None)
        if not char:
            return f"Error: No character named '{character_id}' found."

        q_lower = question.lower()

        # Build boundary projection to confirm what character knows
        proj = build_character_memory_projection(character_id, self.case, self.boundary)

        # 1. Mira Blackwood
        if character_id == "mira":
            if any(w in q_lower for w in ["clock", "pendulum", "fiber", "velvet"]):
                if "ev_velvet_fiber" in discovered_evidence_ids:
                    return (
                        "Mira's composure shatters for an instant. 'Those threads... it is just an old folio. "
                        "I was merely checking the hallway clocks before retiring. You have no right to question my movements!'"
                    )
                return "Mira looks at you coolly. 'The grandfather clock? It has stood in the south corridor for fifty years. I have no reason to inspect it.'"

            if any(w in q_lower for w in ["safe", "combination", "scratch", "lock"]):
                if "ev_scratch_marks" in discovered_evidence_ids:
                    return (
                        "Mira narrows her eyes nervously. 'Staged marks? That is preposterous. "
                        "Someone clearly broke in to steal our family archive. Father and I are the victims here.'"
                    )
                return "The safe was broken into by an intruder shortly before midnight. I am eager for you to find whoever stole our family heirloom."

            if any(w in q_lower for w in ["alibi", "bedroom", "where were you"]):
                return "I was in my private quarters upstairs from eleven o'clock until the alarm was raised. I heard nothing unusual until Hana called."

            return f"Mira Blackwood ({proj.role}): 'I want this matter resolved quietly and our family document returned without scandal.'"

        # 2. Daniel Vance
        if character_id == "daniel":
            if any(w in q_lower for w in ["watch", "pocket watch", "monogram"]):
                if "ev_silver_watch" in discovered_evidence_ids:
                    return (
                        "Daniel stiffens and touches his empty vest pocket. 'My watch... I confess, I did walk to the reception annex "
                        "at 23:15 to retrieve the Coastal Architectural Gazette. I heard someone coming and hurried back to the library. "
                        "I never touched the manager's office!'"
                    )
                return "Daniel adjusts his spectacles. 'I am studying the hotel's 1920s moldings. My movements are purely academic.'"

            if any(w in q_lower for w in ["reception", "desk"]):
                return "Daniel adjusts his spectacles. 'I am studying the hotel's 1920s moldings. My movements are purely academic.'"

            if any(w in q_lower for w in ["library", "where were you", "alibi", "reading", "blueprints"]):
                return "I spent the evening at the reading table in the library consulting historical blueprints."

            return f"Daniel Vance ({proj.role}): 'This hotel's geometry is fascinating, though I find late-night disturbances rather uncivilized.'"

        # 3. Hana Chen
        if character_id == "hana":
            if any(w in q_lower for w in ["pantry", "tea", "absence", "away"]):
                if "ev_pantry_tea_receipt" in discovered_evidence_ids:
                    return (
                        "Hana lowers her head, visibly relieved. 'Forgive me... I was terrified of being dismissed. "
                        "I stepped away to the pantry between 23:20 and 23:35 to brew fresh tea. While returning at 23:28, "
                        "I saw Miss Mira walking swiftly down the south corridor carrying a blue velvet document folio!'"
                    )
                return "I was on duty at the front desk all evening, monitoring guest entries and arrivals."

            if any(w in q_lower for w in ["bribe", "elias", "money", "cash", "21:30"]):
                return "Mr. Thorne approached me at 21:30 offering cash for the archive keys. I immediately refused him and logged the incident."

            if any(w in q_lower for w in ["corridor", "mira", "folio", "sighting", "alarm", "when did you"]):
                if "ev_hana_true_statement" in discovered_evidence_ids or "ev_pantry_tea_receipt" in discovered_evidence_ids:
                    return "As I stated, I saw Miss Mira heading toward the south corridor with the folio at 23:28, and later found the safe open."
                return "The corridor was quiet when I checked, aside from normal ambient hotel sounds."

            return f"Hana Chen ({proj.role}): 'I am cooperating fully with the inquiry. Please inspect the desk log for official entries.'"

        # 4. Elias Thorne
        if character_id == "elias":
            if any(w in q_lower for w in ["bribe", "cash", "hana", "key", "21:30"]):
                return (
                    "Elias smirks wryly. 'Guilty of overzealous journalism, detective. I offered the desk clerk a tip to see the archive. "
                    "She refused like a saint. But check the lounge bar receipts—I was seated there with my notebook from 22:45 onwards.'"
                )

            if any(w in q_lower for w in ["letter", "arson", "1928", "scandal", "investigating", "why are you"]):
                return (
                    "Elias leans forward. 'That 1928 letter isn't just a family keepsake. It details an arson payout that saved the Blackwood estate. "
                    "Someone inside this building had a desperate motive to keep that letter from seeing the light of day.'"
                )

            if any(w in q_lower for w in ["alibi", "where were you", "lounge", "23:00"]):
                return "I was in the lounge reviewing municipal property records. The bartender can confirm I never left my seat."

            return f"Elias Thorne ({proj.role}): 'Keep digging, detective. The truth about this hotel is far darker than a simple missing letter.'"

        return f"{char.name} has nothing further to say on that topic."
