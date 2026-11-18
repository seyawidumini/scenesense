"""Access control and boundaries for character knowledge and player investigation."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cases.schemas import CaseDefinition, EventDefinition, EvidenceDefinition


class KnowledgeBoundaryService:
    """Enforces strict isolation between objective world truth, character memory, and player state."""

    def __init__(self, case: CaseDefinition) -> None:
        self.case = case
        self._character_ids = {c.character_id for c in case.characters}
        self._events_by_id = {e.event_id: e for e in case.events}
        self._evidence_by_id = {ev.evidence_id: ev for ev in case.evidence}

    def get_character_events(self, character_id: str) -> list[EventDefinition]:
        """Return only events known to the specified character.

        Secrets and events not witnessed, participated in, or told to this character
        are strictly filtered out at the data layer.
        """
        if character_id not in self._character_ids:
            raise ValueError(f"Unknown character: {character_id}")

        return [e for e in self.case.events if character_id in e.known_by_character_ids]

    def get_character_evidence(self, character_id: str) -> list[EvidenceDefinition]:
        """Return only evidence pieces known to the specified character."""
        if character_id not in self._character_ids:
            raise ValueError(f"Unknown character: {character_id}")

        return [ev for ev in self.case.evidence if character_id in ev.known_by_character_ids]

    def can_character_know_event(self, character_id: str, event_id: str) -> bool:
        """Check whether a character has access to a specific event."""
        event = self._events_by_id.get(event_id)
        if not event:
            return False
        return character_id in event.known_by_character_ids

    def get_player_visible_evidence(
        self, discovered_evidence_ids: set[str] | None = None
    ) -> list[EvidenceDefinition]:
        """Return evidence currently unlocked for the player.

        A piece of evidence is accessible to the player only if:
        1. It is initially visible, OR
        2. It is in discovered_evidence_ids AND all its discovery_requirements are met.
        """
        discovered = set(discovered_evidence_ids or set())
        result: list[EvidenceDefinition] = []

        for ev in self.case.evidence:
            if ev.is_initially_visible_to_player or ev.evidence_id in discovered and all(
                req in discovered for req in ev.discovery_requirements
            ):
                result.append(ev)

        return result

    def unlock_evidence(
        self, target_evidence_id: str, current_discovered_ids: set[str]
    ) -> tuple[bool, str]:
        """Attempt to unlock an evidence item given the player's current discoveries."""
        ev = self._evidence_by_id.get(target_evidence_id)
        if not ev:
            return False, f"Unknown evidence item: {target_evidence_id}"

        unmet = [req for req in ev.discovery_requirements if req not in current_discovered_ids]
        if unmet:
            return False, f"Missing discovery requirements: {', '.join(unmet)}"

        current_discovered_ids.add(target_evidence_id)
        return True, f"Unlocked evidence: {ev.title}"
