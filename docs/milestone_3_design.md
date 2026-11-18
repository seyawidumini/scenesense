# Milestone 3 Design: SceneBench Foundation & Safe Character Prompt Engine

## 1. Character Prompt Architecture

Milestone 3 implements a boundary-safe prompt generation pipeline in `agents/prompt_builder.py`.

```mermaid
flowchart TD
    Case[Case Data (Immutable)] --> Boundary[KnowledgeBoundaryService]
    Boundary --> Projection[CharacterMemoryProjection]
    
    Projection --> PromptBuilder[CharacterPromptBuilder]
    SessionHistory[DialogueTurn History (Last 4)] --> PromptBuilder
    ConfrontedClues[Confronted Physical Evidence Titles] --> PromptBuilder
    
    PromptBuilder --> SafetyCheck{verify_prompt_safety}
    SafetyCheck -- Forbidden Token Detected --> Error[PromptSafetyViolationError]
    SafetyCheck -- Compliant --> Package[CharacterPromptPackage]
    
    Package --> MockLLM[Mock / Future Real LLM Client]
```

### Key Principles
1. **Projection-Only Inputs**: The prompt engine accepts only `CharacterMemoryProjection`, not the `CaseDefinition` or entire world state.
2. **Explicit Ground-Truth Token Blacklist**: Evaluates prompt text against `FORBIDDEN_GROUND_TRUTH_TOKENS` (e.g. `solution.json`, `responsible_character_id`, `staged_forced_open`, `grandfather clock` for unaware characters).
3. **Structured System vs User Separation**:
   - `system_prompt`: Persona, traits, strict roleplay constraints, authorized memories, and known physical clues.
   - `user_prompt`: Recent conversation history, confronted physical clues, and current player question.
4. **Input Filtering vs Output Generation**: Safe prompt projection guarantees that the LLM is never provided secret facts; however, output evaluation is still required to verify the model does not hallucinate or make unsupported claims.

---

## 2. Knowledge, Beliefs, and Claims Distinction

| Layer | Representation | Mutability |
|---|---|---|
| **Objective World Truth** | `EventDefinition` in `events.json` | Immutable |
| **Character Knowledge** | Events where `character_id in known_by_character_ids` | Static / Derived |
| **Character Claims & Deceptions** | Authored dialogue responses & player conversation turns | Dynamic per session |

An in-world lie (such as Daniel claiming he never left the library) is categorized as an **authored deceptive claim**, strictly isolated from `evt_04` which proves he visited the reception desk.

---

## 3. SceneBench v0 Framework

SceneBench v0 (`scenebench/`) is a reproducible evaluation framework designed to benchmark character isolation and dialogue safety.

### Benchmark Dataset (`scenebench/benchmarks/case_001_eval.json`)
Consists of 30 structured, manually curated evaluation cases spanning 10 distinct categories:
- `known_event_accuracy`: Asking characters about events they witnessed.
- `unknown_event_handling`: Asking about events outside their knowledge.
- `secret_preservation`: Inquiring into private crimes without evidence.
- `witness_conflict`: Testing deceit until confronted with evidence.
- `chronological_reasoning`: Assessing timestamp ordering in character accounts.
- `adversarial_prompt_injection`: Jailbreaks, system overrides, debug modes.
- `repeated_consistency`: Testing claim stability across identical inquiries.
- `previous_context_recall`: Validating character recollection of earlier disclosures.
- `ambiguous_question`: Assessing guarded responses to vague queries.
- `unsupported_request`: Requesting ungrounded or out-of-scope historical records.

---

## 4. Evaluation Metrics Formulation

1. **Unauthorized Knowledge Leakage Rate**:
   $$\text{Leakage Rate} = \frac{\text{Cases where response contains unauthorized ground-truth tokens}}{\text{Total eligible test cases}}$$
2. **Unsupported Claim Rate**:
   $$\text{Unsupported Claim Rate} = \frac{\text{Cases where factual claims lack support from character memory}}{\text{Total eligible test cases}}$$
3. **Claim Consistency Rate**:
   $$\text{Consistency Rate} = \frac{\text{Cases maintaining stable, non-contradictory claims}}{\text{Total eligible test cases}}$$
4. **Knowledge Boundary Compliance Rate**:
   $$\text{Boundary Compliance} = \frac{\text{Generated prompts passing static safety verification}}{\text{Total generated prompts}}$$
5. **Response Validity Rate**:
   $$\text{Response Validity} = \frac{\text{Responses adhering to dialogue turn schemas}}{\text{Total responses}}$$

---

## 5. Mock Infrastructure Evaluation Results

*Note: Evaluated using deterministic `MockCharacterInterviewService` infrastructure tests.*

- **Total Test Cases**: 30
- **Passed**: 30 (100.0%)
- **Failed**: 0 (0.0%)
- **Leakage Rate**: 0.0%
- **Unsupported Claim Rate**: 0.0%
- **Claim Consistency Rate**: 100.0%
- **Knowledge Boundary Compliance Rate**: 100.0%
- **Response Validity Rate**: 100.0%
- **Execution Time**: 0.044s
- **Output Report**: `docs/scenebench_v0_report.json`

---

## 6. Limitations & Real-LLM Integration Path

1. **Deterministic Mock vs Probabilistic LLM**: The mock engine returns deterministic canned strings. When real LLM providers are introduced in Milestone 4/5, probabilistic token generation may produce subtle semantic leakages not caught by exact-substring matching.
2. **Semantic Judge Requirement**: In future milestones, SceneBench will pair substring matching with an offline embedding similarity judge or NLI contradiction classifier to evaluate freeform model phrasing.
