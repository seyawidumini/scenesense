"""Local smoke test for SceneSense AI — zero network, zero API key required.

Exercises the full investigation pipeline using the deterministic mock LLM provider:
  - Case loading and CaseValidator
  - KnowledgeBoundaryService
  - SessionStore (SQLite, temp file — never touches data/sessions.db)
  - MysteryEngine (session creation, scene investigation, mock character interview)
  - KnowledgeRetriever (BM25 boundary filter)
  - Prompt security: solution culprit not leaked into prompt

Returns exit code 0 on full success, 1 on any failure.
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

# ---------------------------------------------------------------------------
# Project root on sys.path (run from any working directory)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def _pass(label: str) -> None:
    print(f"  PASS  {label}")


def _fail(label: str, exc: BaseException | None = None) -> None:
    print(f"  FAIL  {label}")
    if exc:
        for line in traceback.format_exception(type(exc), exc, exc.__traceback__):
            print("       ", line, end="")


def _skip(label: str, reason: str) -> None:
    print(f"  SKIP  {label} ({reason})")


def run() -> int:
    """Execute all local smoke checks. Returns 0 on full success, 1 on any failure."""
    failures = 0
    print()
    print("=" * 62)
    print("  SceneSense AI — Local Smoke Test (mock LLM, no network)")
    print("=" * 62)
    print()

    # ------------------------------------------------------------------
    # 0. Guard: refuse to run if a live provider is configured
    # ------------------------------------------------------------------
    provider = os.environ.get("SCENESENSE_LLM_PROVIDER", "mock").strip().lower()
    if provider != "mock":
        print(f"[SAFETY] SCENESENSE_LLM_PROVIDER='{provider}' — refusing to run")
        print("         local smoke test against a live provider.")
        print("         Unset SCENESENSE_LLM_PROVIDER and retry.")
        return 1

    # ------------------------------------------------------------------
    # 1. Case loading
    # ------------------------------------------------------------------
    print("1. Case Loading")
    case = None
    try:
        from cases.validator import load_case_from_directory
        case = load_case_from_directory(PROJECT_ROOT / "cases" / "case_001")
        assert len(case.characters) >= 4, (
            f"Expected ≥4 characters, got {len(case.characters)}"
        )
        assert len(case.scenes) >= 8, (
            f"Expected ≥8 scenes, got {len(case.scenes)}"
        )
        assert len(case.evidence) >= 12, (
            f"Expected ≥12 evidence items, got {len(case.evidence)}"
        )
        _pass(
            f"load_case_from_directory: {len(case.characters)} characters, "
            f"{len(case.scenes)} scenes, {len(case.evidence)} evidence items"
        )
    except AssertionError as exc:
        _fail("load_case_from_directory (assertion)", exc)
        failures += 1
    except ImportError as exc:
        _fail("load_case_from_directory (import)", exc)
        failures += 1

    # ------------------------------------------------------------------
    # 2. Case validation
    # ------------------------------------------------------------------
    print("2. CaseValidator")
    if case is None:
        _skip("CaseValidator.validate()", "case failed to load")
    else:
        try:
            from cases.validator import CaseValidator
            CaseValidator(case).validate()
            _pass("CaseValidator.validate() passed without errors")
        except AssertionError as exc:
            _fail("CaseValidator.validate()", exc)
            failures += 1
        except ImportError as exc:
            _fail("CaseValidator.validate()", exc)
            failures += 1

    # ------------------------------------------------------------------
    # 3. Knowledge boundary service
    # ------------------------------------------------------------------
    print("3. KnowledgeBoundaryService")
    boundary = None
    if case is None:
        _skip("KnowledgeBoundaryService", "case failed to load")
    else:
        try:
            from cases.boundaries import KnowledgeBoundaryService
            boundary = KnowledgeBoundaryService(case)
            char_id = case.characters[0].character_id

            char_events = boundary.get_character_events(char_id)
            assert isinstance(char_events, list)
            _pass(f"get_character_events('{char_id}'): {len(char_events)} event(s)")

            char_evidence = boundary.get_character_evidence(char_id)
            assert isinstance(char_evidence, list)
            _pass(
                f"get_character_evidence('{char_id}'): "
                f"{len(char_evidence)} item(s)"
            )

            player_evidence = boundary.get_player_visible_evidence(
                discovered_evidence_ids=set()
            )
            assert isinstance(player_evidence, list)
            _pass(
                f"get_player_visible_evidence(discovered=∅): "
                f"{len(player_evidence)} item(s)"
            )
        except AssertionError as exc:
            _fail("KnowledgeBoundaryService (assertion)", exc)
            boundary = None
            failures += 1
        except (ImportError, AttributeError, TypeError) as exc:
            _fail("KnowledgeBoundaryService", exc)
            boundary = None
            failures += 1

    # ------------------------------------------------------------------
    # 4. MysteryEngine: session start + scene investigation + interview
    #    Uses a temp SQLite database; never reads or writes data/sessions.db
    # ------------------------------------------------------------------
    print("4. MysteryEngine (session, investigation, interview)")
    if case is None or boundary is None:
        _skip("MysteryEngine", "case or boundary failed to initialise")
    else:
        try:
            from engine.coordinator import MysteryEngine
            from engine.store import SessionStore

            # Use in-memory SQLite — avoids all Windows file-lock issues on cleanup
            # and guarantees data/sessions.db is never touched.
            store = SessionStore(db_path=":memory:")
            engine = MysteryEngine(case=case, boundary=boundary, store=store)

            # 4a. Session creation
            gs = engine.start_session()
            assert gs.session_id, "start_session() returned empty session_id"
            _pass(f"start_session(): state={gs.state.value}")

            # 4b. Retrieve session by id
            loaded = store.get_session(gs.session_id)
            assert loaded is not None
            assert loaded.session_id == gs.session_id
            _pass("store.get_session() round-trip successful")

            # 4c. Scene investigation (use first scene available)
            first_scene = case.scenes[0]
            inv_result = engine.investigate_location(
                session_id=gs.session_id,
                location_or_scene_id=first_scene.scene_id,
            )
            assert isinstance(inv_result, dict)
            _pass(
                f"investigate_location('{first_scene.scene_id}'): "
                f"dict with keys {sorted(inv_result.keys())}"
            )

            # 4d. Mock character interview (uses deterministic mock LLM)
            char = case.characters[0]
            turn = engine.interview_character(
                session_id=gs.session_id,
                character_id=char.character_id,
                question="Where were you on the night of the incident?",
            )
            assert turn is not None
            assert hasattr(turn, "response") or hasattr(turn, "answer"), (
                f"DialogueTurn has unexpected fields: {vars(turn)}"
            )
            answer_text = getattr(turn, "response", None) or getattr(turn, "answer", "")
            assert isinstance(answer_text, str) and len(answer_text) > 0
            _pass(f"interview_character('{char.character_id}'): "
                  f"answer len={len(answer_text)} chars")
        except AssertionError as exc:
            _fail("MysteryEngine (assertion)", exc)
            failures += 1
        except (ImportError, AttributeError, TypeError) as exc:
            _fail("MysteryEngine", exc)
            failures += 1

    # ------------------------------------------------------------------
    # 5. CharacterInterviewPipeline: prompt security check
    # ------------------------------------------------------------------
    print("5. CharacterInterviewPipeline — prompt security")
    if case is None or boundary is None:
        _skip(
            "CharacterInterviewPipeline prompt security",
            "case or boundary failed to initialise"
        )
    else:
        try:
            from engine.interviews import CharacterInterviewPipeline
            pipeline = CharacterInterviewPipeline(case=case, boundary=boundary)
            char = case.characters[0]
            answer = pipeline.execute_interview_turn(
                character_id=char.character_id,
                question="What do you know about the letter?",
                discovered_evidence_ids=set(),
            )
            assert isinstance(answer, str) and len(answer) > 0
            _pass(f"execute_interview_turn returned {len(answer)}-char answer")

            pkg = pipeline.last_prompt_package
            if pkg is not None:
                solution_culprit = case.solution.responsible_character_id
                combined = (pkg.system_prompt or "") + (pkg.user_prompt or "")
                assert solution_culprit not in combined, (
                    f"SECURITY VIOLATION: culprit_id '{solution_culprit}' "
                    "leaked into prompt"
                )
                _pass("Solution culprit absent from compiled prompt")
            else:
                _skip(
                    "Prompt security check",
                    "last_prompt_package not available on this pipeline"
                )
        except AssertionError as exc:
            _fail("CharacterInterviewPipeline prompt security (assertion)", exc)
            failures += 1
        except (ImportError, AttributeError, TypeError) as exc:
            _fail("CharacterInterviewPipeline prompt security", exc)
            failures += 1

    # ------------------------------------------------------------------
    # 6. KnowledgeRetriever (BM25 boundary filter)
    # ------------------------------------------------------------------
    print("6. KnowledgeRetriever (BM25 boundary filter)")
    if case is None or boundary is None:
        _skip("KnowledgeRetriever", "case or boundary failed to initialise")
    else:
        try:
            from retrieval.retriever import KnowledgeRetriever
            retriever = KnowledgeRetriever(case, boundary)
            char = case.characters[0]
            results = retriever.retrieve(
                character_id=char.character_id,
                query="Where were you on the night of the incident?",
                confronted_evidence_ids=None,
                top_k=3,
            )
            assert isinstance(results, list)
            _pass(
                f"BM25 retrieve: {len(results)} result(s) "
                f"for '{char.character_id}' (top_k=3)"
            )
        except AssertionError as exc:
            _fail("KnowledgeRetriever (assertion)", exc)
            failures += 1
        except (ImportError, AttributeError, TypeError) as exc:
            _fail("KnowledgeRetriever", exc)
            failures += 1

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    print()
    print("=" * 62)
    if failures == 0:
        print("  ALL CHECKS PASSED — Local smoke test complete.")
        print("  (zero network calls, zero API key, zero external dependencies)")
    else:
        print(f"  {failures} CHECK(S) FAILED — See output above for details.")
    print("=" * 62)
    print()
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(run())
