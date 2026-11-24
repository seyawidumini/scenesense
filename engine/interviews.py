"""Character memory projection and retrieval-augmented character dialogue engine."""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from agents.prompt_builder import CharacterPromptBuilder, CharacterPromptPackage
from llm.client import LLMClient, LLMResponse, MockLLMClient
from retrieval.retriever import KnowledgeRetriever, RetrievalResult

if TYPE_CHECKING:
    from cases.boundaries import KnowledgeBoundaryService
    from cases.schemas import CaseDefinition, EventDefinition, EvidenceDefinition
    from engine.session import DialogueTurn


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


class ScriptedDialogueRule:
    """Deterministic in-character dialogue generation driven by retrieved facts and context."""

    @staticmethod
    def generate(
        character_id: str,
        role: str,
        retrieved_memories: list[RetrievalResult],
        question: str,
        confronted_evidence_ids: set[str],
    ) -> str:
        q_lower = question.lower()

        # 1. Mira Blackwood
        if character_id == "mira":
            # Clock & folio inquiries
            if any(w in q_lower for w in ["clock", "pendulum", "fiber", "velvet", "threads"]):
                if "ev_velvet_fiber" in confronted_evidence_ids:
                    return (
                        "Mira's composure shatters for an instant. 'Those threads... it is just an old folio. "
                        "I was merely checking the hallway clocks before retiring. You have no right to question my movements!'"
                    )
                return "Mira looks at you coolly. 'The grandfather clock? It has stood in the south corridor for fifty years. I have no reason to inspect it.'"

            # Safe & scratch inquiries
            if any(w in q_lower for w in ["safe", "combination", "scratch", "lock"]):
                if "ev_scratch_marks" in confronted_evidence_ids:
                    return (
                        "Mira narrows her eyes nervously. 'Staged marks? That is preposterous. "
                        "Someone clearly broke in to steal our family archive. Father and I are the victims here.'"
                    )
                return "The safe was broken into by an intruder shortly before midnight. I am eager for you to find whoever stole our family heirloom."

            # Bedroom alibi
            if any(w in q_lower for w in ["alibi", "bedroom", "where were you"]):
                return "I was in my private quarters upstairs from eleven o'clock until the alarm was raised. I heard nothing unusual until Hana called."

            # Inquiries with no retrieved facts or unsupported topics
            if not retrieved_memories or any(w in q_lower for w in ["banking", "ledger", "money"]):
                return "Mira Blackwood (Hotel Owner's Daughter): 'I want this matter resolved quietly and our family document returned without scandal.'"

            return "Mira Blackwood (Hotel Owner's Daughter): 'I want this matter resolved quietly and our family document returned without scandal.'"

        # 2. Daniel Vance
        if character_id == "daniel":
            # Watch inquiries
            if any(w in q_lower for w in ["watch", "pocket watch", "monogram", "reception"]):
                if "ev_silver_watch" in confronted_evidence_ids:
                    return (
                        "Daniel stiffens and touches his empty vest pocket. 'My watch... I confess, I did walk to the reception annex "
                        "at 23:15 to retrieve the Coastal Architectural Gazette. I heard someone coming and hurried back to the library. "
                        "I never touched the manager's office!'"
                    )
                return "Daniel adjusts his spectacles. 'I am studying the hotel's 1920s moldings. My movements are purely academic.'"

            # Library presence
            if any(w in q_lower for w in ["library", "where were you", "alibi", "reading", "blueprints"]):
                return "I spent the evening at the reading table in the library consulting historical blueprints."

            # Other character inquiries or unknown events
            return "Daniel Vance (Hotel Guest): 'This hotel's geometry is fascinating, though I find late-night disturbances rather uncivilized.'"

        # 3. Hana Chen
        if character_id == "hana":
            # Pantry absence
            if any(w in q_lower for w in ["pantry", "tea", "absence", "away"]):
                if "ev_pantry_tea_receipt" in confronted_evidence_ids:
                    return (
                        "Hana lowers her head, visibly relieved. 'Forgive me... I was terrified of being dismissed. "
                        "I stepped away to the pantry between 23:20 and 23:35 to brew fresh tea. While returning at 23:28, "
                        "I saw Miss Mira walking swiftly down the south corridor carrying a blue velvet document folio!'"
                    )
                return "I was on duty at the front desk all evening, monitoring guest entries and arrivals."

            # Bribe from Elias
            if any(w in q_lower for w in ["bribe", "elias", "money", "cash", "21:30"]):
                return "Mr. Thorne approached me at 21:30 offering cash for the archive keys. I immediately refused him and logged the incident."

            # Sighting / corridor / alarm
            if any(w in q_lower for w in ["corridor", "mira", "folio", "sighting", "alarm", "when did you"]):
                if "ev_hana_true_statement" in confronted_evidence_ids:
                    return "As I stated, I saw Miss Mira heading toward the south corridor with the folio at 23:28, and later found the safe open."
                return "The corridor was quiet when I checked, aside from normal ambient hotel sounds."

            return "Hana Chen (Hotel Receptionist): 'I am cooperating fully with the inquiry. Please inspect the desk log for official entries.'"

        # 4. Elias Thorne
        if character_id == "elias":
            # Bribe inquiries
            if any(w in q_lower for w in ["bribe", "cash", "hana", "key", "21:30"]):
                return (
                    "Elias smirks wryly. 'Guilty of overzealous journalism, detective. I offered the desk clerk a tip to see the archive. "
                    "She refused like a saint. But check the lounge bar receipts—I was seated there with my notebook from 22:45 onwards.'"
                )

            # Investigation reasons / historical arson
            if any(w in q_lower for w in ["letter", "arson", "1928", "scandal", "investigating", "why are you"]):
                return (
                    "Elias leans forward. 'That 1928 letter isn't just a family keepsake. It details an arson payout that saved the Blackwood estate. "
                    "Someone inside this building had a desperate motive to keep that letter from seeing the light of day.'"
                )

            # Lounge alibi
            if any(w in q_lower for w in ["alibi", "where were you", "lounge", "23:00"]):
                return "I was in the lounge reviewing municipal property records. The bartender can confirm I never left my seat."

            return "Elias Thorne (Investigative Journalist): 'Keep digging, detective. The truth about this hotel is far darker than a simple missing letter.'"

        return f"{character_id} has nothing further to say on that topic."


class CharacterInterviewLLMClient:
    """Scripted LLM client that produces in-character responses driven by the prompt package."""

    def __init__(self, fallback_client: LLMClient | None = None) -> None:
        self.fallback_client = fallback_client or MockLLMClient()
        self.call_count: int = 0
        self.last_prompt: str = ""
        self.last_system: str | None = None

    def generate(
        self,
        prompt: str,
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 256,
        system: str | None = None,
    ) -> Any:
        self.call_count += 1
        self.last_prompt = prompt
        self.last_system = system

        # Extract character ID and question from system and user prompts
        character_id = "unknown"
        if system:
            for cid in ["mira", "daniel", "hana", "elias"]:
                if f"You are {cid.capitalize()}" in system or f"You are {cid}" in system.lower():
                    character_id = cid
                    break

        # Extract detective question
        q_match = re.search(r'Detective asks:\s*"([^"]+)"', prompt)
        question = q_match.group(1) if q_match else prompt

        # Check for confronted evidence
        confronted_evidence_ids = set()
        if system and "The detective presents: " in system:
            for line in system.splitlines():
                if "The detective presents: " in line:
                    if "silver pocket watch" in line.lower() or "watch" in line.lower():
                        confronted_evidence_ids.add("ev_silver_watch")
                    if "boiler" in line.lower() or "tea" in line.lower():
                        confronted_evidence_ids.add("ev_pantry_tea_receipt")
                    if "velvet" in line.lower():
                        confronted_evidence_ids.add("ev_velvet_fiber")
                    if "scratch" in line.lower():
                        confronted_evidence_ids.add("ev_scratch_marks")
                    if "deposition" in line.lower() or "confession" in line.lower():
                        confronted_evidence_ids.add("ev_hana_true_statement")

        # Fake empty retrieval result list if no memories in system prompt
        has_memories = "YOUR AUTHORIZED MEMORIES AND KNOWLEDGE:" in (system or "") and "- No specific historical events recorded." not in (system or "")

        dummy_retrieval = [RetrievalResult(
            doc_id="mem_simulated",
            character_id=character_id,
            source_type="event",
            source_ref_id="",
            content=system or "",
            score=1.0,
        )] if has_memories else []

        response_text = ScriptedDialogueRule.generate(
            character_id=character_id,
            role="",
            retrieved_memories=dummy_retrieval,
            question=question,
            confronted_evidence_ids=confronted_evidence_ids,
        )

        return LLMResponse(
            text=response_text,
            model=model,
            input_tokens=len(prompt.split()) + (len(system.split()) if system else 0),
            output_tokens=len(response_text.split()),
            latency_ms=1.5,
            cached=False,
        )


class CharacterInterviewPipeline:
    """Executes the complete retrieval-augmented character interview pipeline.

    Flow:
    1. Validate character ID against case characters.
    2. Obtain authorized memory projection via KnowledgeBoundaryService.
    3. Retrieve top-k relevant authorized memories via KnowledgeRetriever (lexical BM25).
    4. Build boundary-verified CharacterPromptPackage via CharacterPromptBuilder.
    5. Generate response using LLMClient (Mock / Caching / Real).
    6. Return response text for persistence in dialogue turn.
    """

    def __init__(
        self,
        case: CaseDefinition,
        boundary: KnowledgeBoundaryService,
        llm_client: LLMClient | None = None,
        top_k: int = 3,
    ) -> None:
        self.case = case
        self.boundary = boundary
        self.retriever = KnowledgeRetriever(case, boundary)
        self.llm_client = llm_client or self._resolve_default_client()
        self.top_k = top_k
        self.last_retrieved_memories: list[RetrievalResult] = []
        self.last_prompt_package: CharacterPromptPackage | None = None

    @staticmethod
    def _resolve_default_client() -> LLMClient:
        provider = os.environ.get("SCENESENSE_LLM_PROVIDER", "mock").strip().lower()
        if provider == "mock":
            return CharacterInterviewLLMClient()
        from llm.factory import create_llm_client

        return create_llm_client()

    def execute_interview_turn(
        self,
        character_id: str,
        question: str,
        discovered_evidence_ids: set[str],
        conversation_history: list[DialogueTurn] | None = None,
    ) -> str:
        """Run the full retrieval and prompt-builder pipeline to produce the character's answer."""
        char = next((c for c in self.case.characters if c.character_id == character_id), None)
        if not char:
            return f"Error: No character named '{character_id}' found."

        # Step 1: Authorized retrieval of top-k memories
        # Confronted evidence is strictly limited to evidence the player has discovered
        retrieved_results = self.retriever.retrieve(
            character_id=character_id,
            query=question,
            confronted_evidence_ids=discovered_evidence_ids,
            top_k=self.top_k,
        )
        self.last_retrieved_memories = retrieved_results

        # Step 2: Build authorized memory projection using strictly retrieved memories
        base_proj = build_character_memory_projection(character_id, self.case, self.boundary)

        # Map retrieved memories into projection facts (strictly from top-k retrieval)
        retrieved_event_summaries = [
            r.content for r in retrieved_results if r.source_type == "event"
        ]

        # Map retrieved evidence into projection evidence titles
        retrieved_evidence_ids = {
            r.source_ref_id for r in retrieved_results if r.source_type == "evidence"
        }
        retrieved_evidence_titles = [
            ev.title for ev in self.case.evidence
            if ev.evidence_id in retrieved_evidence_ids
            and ev.evidence_id in [e.evidence_id for e in self.boundary.get_character_evidence(character_id)]
        ]

        active_proj = CharacterMemoryProjection(
            character_id=base_proj.character_id,
            name=base_proj.name,
            role=base_proj.role,
            known_event_summaries=retrieved_event_summaries,
            known_evidence_titles=retrieved_evidence_titles,
            public_motive=base_proj.public_motive,
            personality_traits=base_proj.personality_traits,
        )

        # Step 3: Determine confronted evidence titles from player's discovered evidence
        # Only evidence discovered by player and relevantly retrieved for this turn
        confronted_titles = [
            ev.title for ev in self.case.evidence
            if ev.evidence_id in discovered_evidence_ids
            and ev.evidence_id in retrieved_evidence_ids
        ]

        # Step 4: Build safe prompt package
        prompt_package = CharacterPromptBuilder.build_prompt_package(
            projection=active_proj,
            player_question=question,
            conversation_history=conversation_history or [],
            confronted_evidence_titles=confronted_titles,
        )
        self.last_prompt_package = prompt_package

        # Step 5: Invoke LLM client
        response = self.llm_client.generate(
            prompt_package.user_prompt,
            model=f"char-{character_id}-agent",
            system=prompt_package.system_prompt,
            temperature=0.0,
            max_tokens=256,
        )

        return response.text


# Backward compatibility alias for any existing imports
MockCharacterInterviewService = CharacterInterviewPipeline
