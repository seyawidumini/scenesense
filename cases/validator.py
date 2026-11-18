"""Case loader and deterministic mystery validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from cases.schemas import (
    CaseDefinition,
    CaseMetadata,
    CaseSolution,
    CharacterProfile,
    EventDefinition,
    EvidenceDefinition,
    SceneDefinition,
)


class CaseValidationError(Exception):
    """Raised when case data fails structural, relational, or logical validation."""


def load_case_from_directory(directory: str | Path) -> CaseDefinition:
    """Load and parse case JSON files from directory into typed CaseDefinition."""
    path = Path(directory)
    if not path.is_dir():
        raise FileNotFoundError(f"Case directory not found: {directory}")

    required_files = {
        "metadata.json": (CaseMetadata, "metadata"),
        "characters.json": (list[CharacterProfile], "characters"),
        "scenes.json": (list[SceneDefinition], "scenes"),
        "events.json": (list[EventDefinition], "events"),
        "evidence.json": (list[EvidenceDefinition], "evidence"),
        "solution.json": (CaseSolution, "solution"),
    }

    parsed_data: dict[str, Any] = {}

    for filename, (schema, key) in required_files.items():
        file_path = path / filename
        if not file_path.exists():
            raise FileNotFoundError(f"Missing required case file: {file_path}")
        with open(file_path, "r", encoding="utf-8") as f:
            try:
                raw_json = json.load(f)
            except json.JSONDecodeError as err:
                raise CaseValidationError(f"Invalid JSON in {filename}: {err}") from err

        try:
            if key == "characters":
                parsed_data[key] = [CharacterProfile.model_validate(item) for item in raw_json]
            elif key == "scenes":
                parsed_data[key] = [SceneDefinition.model_validate(item) for item in raw_json]
            elif key == "events":
                parsed_data[key] = [EventDefinition.model_validate(item) for item in raw_json]
            elif key == "evidence":
                parsed_data[key] = [EvidenceDefinition.model_validate(item) for item in raw_json]
            elif key == "metadata":
                parsed_data[key] = CaseMetadata.model_validate(raw_json)
            elif key == "solution":
                parsed_data[key] = CaseSolution.model_validate(raw_json)
        except ValidationError as err:
            raise CaseValidationError(f"Schema validation failed for {filename}: {err}") from err

    return CaseDefinition(**parsed_data)


class CaseValidator:
    """Validates structural, referential, chronological, knowledge, and narrative consistency."""

    def __init__(self, case: CaseDefinition) -> None:
        self.case = case
        self.errors: list[str] = []

    def validate(self) -> None:
        """Run all validation checks. Raises CaseValidationError if any check fails."""
        self.errors = []

        self._check_unique_identifiers()
        self._check_character_references()
        self._check_chronology_and_order()
        self._check_scene_references()
        self._check_event_references()
        self._check_evidence_references()
        self._check_object_state_transitions()
        self._check_knowledge_consistency()
        self._check_solution_consistency()

        if self.errors:
            error_msg = f"Case validation failed with {len(self.errors)} error(s):\n" + "\n".join(
                f"- {e}" for e in self.errors
            )
            raise CaseValidationError(error_msg)

    def _check_unique_identifiers(self) -> None:
        char_ids: set[str] = set()
        for c in self.case.characters:
            if c.character_id in char_ids:
                self.errors.append(f"Duplicate character ID: '{c.character_id}'")
            char_ids.add(c.character_id)

        scene_ids: set[str] = set()
        for s in self.case.scenes:
            if s.scene_id in scene_ids:
                self.errors.append(f"Duplicate scene ID: '{s.scene_id}'")
            scene_ids.add(s.scene_id)

        event_ids: set[str] = set()
        for e in self.case.events:
            if e.event_id in event_ids:
                self.errors.append(f"Duplicate event ID: '{e.event_id}'")
            event_ids.add(e.event_id)

        evidence_ids: set[str] = set()
        for ev in self.case.evidence:
            if ev.evidence_id in evidence_ids:
                self.errors.append(f"Duplicate evidence ID: '{ev.evidence_id}'")
            evidence_ids.add(ev.evidence_id)

    def _check_character_references(self) -> None:
        char_ids = {c.character_id for c in self.case.characters}

        for scene in self.case.scenes:
            for p in scene.participants:
                if p not in char_ids:
                    self.errors.append(
                        f"Scene '{scene.scene_id}' references unknown participant '{p}'"
                    )

        for event in self.case.events:
            if event.primary_character_id not in char_ids:
                self.errors.append(
                    f"Event '{event.event_id}' references unknown primary character '{event.primary_character_id}'"
                )
            for w in event.witness_character_ids:
                if w not in char_ids:
                    self.errors.append(
                        f"Event '{event.event_id}' references unknown witness character '{w}'"
                    )
            for k in event.known_by_character_ids:
                if k not in char_ids:
                    self.errors.append(
                        f"Event '{event.event_id}' references unknown known-by character '{k}'"
                    )

        for ev in self.case.evidence:
            for k in ev.known_by_character_ids:
                if k not in char_ids:
                    self.errors.append(
                        f"Evidence '{ev.evidence_id}' references unknown known-by character '{k}'"
                    )

    def _check_chronology_and_order(self) -> None:
        chron_orders = [e.chronological_order for e in self.case.events]
        if len(chron_orders) != len(set(chron_orders)):
            self.errors.append("Duplicate chronological_order found in events.")
        if chron_orders != sorted(chron_orders):
            self.errors.append("Events list is not strictly sorted by chronological_order.")

        pres_orders = [s.presentation_order for s in self.case.scenes]
        if len(pres_orders) != len(set(pres_orders)):
            self.errors.append("Duplicate presentation_order found in scenes.")

    def _check_scene_references(self) -> None:
        event_ids = {e.event_id for e in self.case.events}
        evidence_ids = {ev.evidence_id for ev in self.case.evidence}

        for scene in self.case.scenes:
            for ev_id in scene.associated_event_ids:
                if ev_id not in event_ids:
                    self.errors.append(
                        f"Scene '{scene.scene_id}' references unknown event '{ev_id}'"
                    )
            for evid in scene.available_evidence_ids:
                if evid not in evidence_ids:
                    self.errors.append(
                        f"Scene '{scene.scene_id}' references unknown evidence '{evid}'"
                    )

    def _check_event_references(self) -> None:
        evidence_ids = {ev.evidence_id for ev in self.case.evidence}

        for event in self.case.events:
            for evid in event.associated_evidence_ids:
                if evid not in evidence_ids:
                    self.errors.append(
                        f"Event '{event.event_id}' references unknown evidence '{evid}'"
                    )

    def _check_evidence_references(self) -> None:
        event_ids = {e.event_id for e in self.case.events}
        evidence_ids = {ev.evidence_id for ev in self.case.evidence}

        for ev in self.case.evidence:
            for eid in ev.associated_event_ids:
                if eid not in event_ids:
                    self.errors.append(
                        f"Evidence '{ev.evidence_id}' references unknown event '{eid}'"
                    )
            for req in ev.discovery_requirements:
                if req not in evidence_ids:
                    self.errors.append(
                        f"Evidence '{ev.evidence_id}' discovery requirement '{req}' is not a valid evidence ID"
                    )

    def _check_object_state_transitions(self) -> None:
        """Verify object states and locations transition logically without teleportation."""
        sorted_events = sorted(self.case.events, key=lambda e: e.chronological_order)
        object_last_state: dict[str, str] = {}
        object_last_location: dict[str, str] = {}

        for event in sorted_events:
            for change in event.object_state_changes:
                oid = change.object_id
                if oid in object_last_state:
                    prev_state = object_last_state[oid]
                    if prev_state != change.state_from:
                        self.errors.append(
                            f"Event '{event.event_id}': Invalid state transition for object '{oid}'. "
                            f"Expected state_from='{prev_state}', got '{change.state_from}'"
                        )
                if oid in object_last_location:
                    prev_loc = object_last_location[oid]
                    if prev_loc != change.location_from:
                        self.errors.append(
                            f"Event '{event.event_id}': Invalid location transition for object '{oid}'. "
                            f"Expected location_from='{prev_loc}', got '{change.location_from}'"
                        )

                object_last_state[oid] = change.state_to
                object_last_location[oid] = change.location_to

    def _check_knowledge_consistency(self) -> None:
        """Verify characters only know about events they participated in, witnessed, or learned."""
        for event in self.case.events:
            # Primary and witnesses must know about the event
            must_know = {event.primary_character_id}.union(set(event.witness_character_ids))
            for cid in must_know:
                if cid not in event.known_by_character_ids:
                    self.errors.append(
                        f"Event '{event.event_id}': Character '{cid}' was participant or witness but is missing from known_by_character_ids"
                    )

    def _check_solution_consistency(self) -> None:
        char_ids = {c.character_id for c in self.case.characters}
        evidence_ids = {ev.evidence_id for ev in self.case.evidence}

        sol = self.case.solution
        if sol.case_id != self.case.metadata.case_id:
            self.errors.append(
                f"Solution case_id '{sol.case_id}' does not match metadata case_id '{self.case.metadata.case_id}'"
            )

        if sol.responsible_character_id not in char_ids:
            self.errors.append(
                f"Solution identifies unknown responsible character '{sol.responsible_character_id}'"
            )

        if not sol.evidence_chain:
            self.errors.append("Solution evidence chain cannot be empty.")

        for step in sol.evidence_chain:
            if step.evidence_id not in evidence_ids:
                self.errors.append(
                    f"Solution evidence chain step {step.step_number} references unknown evidence '{step.evidence_id}'"
                )
