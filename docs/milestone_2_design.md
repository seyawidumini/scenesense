# Milestone 2 Design: Stateful Mystery Engine

## 1. Architecture Overview

Milestone 2 transitions SceneSense from a static mystery specification into a stateful, persistent, interactive investigation system.

```mermaid
flowchart TD
    Player[Player Client / API] --> Endpoints[FastAPI Endpoints /api/main.py]
    Endpoints --> Coordinator[MysteryEngine /engine/coordinator.py]
    
    Coordinator --> Store[SessionStore SQLite /engine/store.py]
    Coordinator --> Interviewer[MockCharacterInterviewService /engine/interviews.py]
    Coordinator --> Boundaries[KnowledgeBoundaryService /cases/boundaries.py]
    
    Interviewer --> Projections[CharacterMemoryProjection]
    Boundaries --> AuthoritativeCase[Authoritative Case Data (Immutable JSON)]
    Store --> SQLiteDB[(data/sessions.db)]
```

Core Tenet: **The authored ground truth JSON files remain strictly immutable.** Each player investigation creates an independent, isolated `GameSession` in SQLite.

---

## 2. Game State Machine

The investigation lifecycle progresses through strict, validated state transitions:

```mermaid
stateDiagram-v2
    [*] --> CREATED: Initialize session
    CREATED --> INVESTIGATING: Enter investigation
    INVESTIGATING --> ACCUSATION_SUBMITTED: Submit formal accusation
    INVESTIGATING --> COMPLETED: Walk away / concede
    ACCUSATION_SUBMITTED --> COMPLETED: Evaluate and finalize
    COMPLETED --> [*]
```

### Transition Enforcement
- `validate_transition(current, target)` verifies that states only advance sequentially.
- Once a session transitions to `COMPLETED`, all mutating actions (`investigate_location`, `interview_character`, `submit_accusation`) are rejected with `ValueError("terminal state")`.
- Sessions are immediately resumable across application restarts via their unique `session_id`.

---

## 3. SQLite Session Schema

Implemented in `engine/store.py` (`data/sessions.db`):

| Column | Type | Constraints | Description |
|---|---|---|---|
| `session_id` | `TEXT` | `PRIMARY KEY` | Unique session identifier (`sess_<uuid12>`). |
| `case_id` | `TEXT` | `NOT NULL` | Associated case ID (e.g. `case_001`). |
| `state` | `TEXT` | `NOT NULL` | Enum string (`CREATED`, `INVESTIGATING`, `COMPLETED`). |
| `current_scene_id` | `TEXT` | `NOT NULL` | Active scene ID (e.g. `scene_01`). |
| `current_location` | `TEXT` | `NOT NULL` | Current room (e.g. `reception_desk`). |
| `discovered_evidence_ids` | `TEXT` | `NOT NULL` | JSON array of unlocked evidence IDs. |
| `available_actions` | `TEXT` | `NOT NULL` | JSON array of currently legal player actions. |
| `conversation_history` | `TEXT` | `NOT NULL` | Serialized list of `DialogueTurn` records. |
| `accusation` | `TEXT` | `NULLABLE` | Serialized `AccusationRecord` once submitted. |
| `created_at` | `TEXT` | `NOT NULL` | ISO 8601 UTC timestamp. |
| `updated_at` | `TEXT` | `NOT NULL` | ISO 8601 UTC timestamp of last turn. |

---

## 4. Evidence Discovery & Anti-Guessing Logic

### Security Rule
**Knowing an evidence ID never allows a player to unlock or inspect evidence prematurely.**

1. `engine.get_player_evidence(session_id)` returns only evidence records whose IDs are contained in the session's verified `discovered_evidence_ids`.
2. When a player inspects a location or scene via `investigate_location(session_id, location_or_scene_id)`:
   - The engine identifies candidate evidence assigned to that scene.
   - It checks whether all prerequisites in `discovery_requirements` are already present in `discovered_evidence_ids`.
   - It unlocks newly valid items iteratively until no more dependencies can be resolved in that scene.
   - Client-side payload tampering cannot force an unlock.

---

## 5. Character Memory Projections & Safe Mock Interviews

`build_character_memory_projection` constructs a sanitized view of what a character knows:
- **Filtered Event Summaries**: Formatted solely from events where `character_id in event.known_by_character_ids`. Secret events (such as Mira opening the safe at 23:22 or hiding the letter in the grandfather clock at 23:28) are completely stripped out before reaching the character.
- **Separate In-World Claims vs World Truth**: A character's spoken denial (e.g., Daniel claiming he stayed in the library all night) is recognized as a character claim. Ground truth records in `events.json` remain unchanged.
- **Mock Interview Responses**:
  - If a player queries a suspect with evidence they haven't discovered yet, the character gives a guarded or dismissive response.
  - When confronted with concrete, unlocked evidence (such as Daniel's watch or Hana's pantry tea receipt), the suspect slips or concedes critical testimony.

---

## 6. Player-Facing REST API

Implemented in `api/main.py` with Pydantic request/response DTOs:

| Method | Route | Description |
|---|---|---|
| `GET` | `/health` | Server health check (`{"status": "ok"}`). |
| `GET` | `/case` | Public case overview (metadata only; solution is omitted). |
| `POST` | `/sessions` | Start a new independent player session. |
| `GET` | `/sessions/{id}` | Inspect player state, position, and discovered evidence IDs. |
| `GET` | `/sessions/{id}/evidence` | List full details of all discovered evidence items. |
| `POST` | `/sessions/{id}/investigate` | Move to/inspect a scene and unlock available clues. |
| `POST` | `/sessions/{id}/interview` | Ask a character a question within their knowledge boundary. |
| `POST` | `/sessions/{id}/accuse` | Submit formal accusation naming suspect and cited clues. |

---

## 7. Accusation Verification & Anti-Brute-Force Policy

- An accusation requires:
  1. `suspect_character_id`: Must be a valid character.
  2. `cited_evidence_ids`: Every cited item **must have been legitimately discovered** in the session. Attempting to cite undiscovered clues returns `400 Bad Request`.
- Evaluation criteria:
  - Validates against the authored solution in `solution.json`.
  - Guilt is deemed supported only if the correct suspect (`mira`) is identified **AND** at least 3 critical links from the solution evidence chain are cited.
  - Submitting an accusation immediately transitions the session into `COMPLETED`. A player cannot submit unlimited exploratory guesses on the same session.

---

## 8. Limitations & Future Integration

1. **Rule-Based Dialogue Matching**: The interview engine uses deterministic keyword/phrase matching based on authored character constraints. Future milestones will wrap these knowledge projections into LLM prompts.
2. **Local Single-Node Deployment**: SQLite is tuned for local, file-based execution on low-spec hardware without server process overhead. Multi-player concurrent web deployments would migrate the persistence layer to PostgreSQL.
3. **No Auth Token Layer**: Sessions are indexed by high-entropy UUIDs (`sess_<hex12>`). Authentication will be added when multi-tenant user accounts are introduced.
