# Milestone 1 Design: Mystery World Design and Validation (Case 001)

## 1. Mystery Synopsis & Fictional Setting

- **Case ID**: `case_001`
- **Title**: The Midnight Letter
- **Setting**: The Blackwood Hotel, an aging luxury hotel with historic architecture and 1920s heritage.
- **Narrative Premise**: Shortly before midnight, a confidential document disappears from the wall safe in the manager's private office. The document is an original 1928 handwritten letter by hotel founder Arthur Blackwood admitting to an intentional arson scheme that financed the hotel's establishment.
- **The Core Dilemma**: Four individuals are present in the hotel with conflicting agendas, suspicious timing, and incomplete perspectives.

---

## 2. Fixed Solution & Motive

- **Responsible Character**: **Mira Blackwood** (Hotel Owner's Daughter).
- **Motive**: Protecting her family's name, inheritance, and the hotel's survival. When investigative journalist Elias Thorne arrived probing the 1928 arson scandal, Mira realized the letter would ruin her family if discovered. She took the document to ensure it could never be exposed.
- **Staging & Red Herrings**:
  1. *Staged Break-In*: Mira used her authorized combination to open the safe cleanly at 23:22, placed the letter in her blue velvet folio, and then used a brass opener at 23:25 to score scratch marks across the lock plate to simulate a crude burglary.
  2. *Corridor Transfer*: At 23:28, Mira hurried down the south corridor and concealed the letter inside the lower pendulum compartment of an antique grandfather clock, snagging blue velvet fibers on the clock latch.
  3. *Guest Suspicion (Daniel Vance)*: Daniel dropped his engraved silver pocket watch behind the reception counter at 23:15 while retrieving an architectural volume from the annex cabinet, making him look like an intruder.
  4. *Journalist Suspicion (Elias Thorne)*: Elias attempted to bribe receptionist Hana Chen at 21:30 for access to the archive keys, but spent 22:45 to midnight in the lounge reviewing public records.
  5. *Receptionist Secrecy (Hana Chen)*: Hana concealed that she stepped away to brew tea in the pantry between 23:20 and 23:35 to avoid disciplinary action, but caught a brief glimpse of Mira carrying the blue folio at 23:28.

---

## 3. Character Relationships & Motive Matrix

| Character | Role | Public Motive | Hidden Motive / Secret |
|---|---|---|---|
| **Mira Blackwood** | Owner's Daughter | Cooperate with staff to locate missing heirloom. | Staged burglary and moved the letter into the grandfather clock to bury evidence of 1928 arson. |
| **Daniel Vance** | Hotel Guest | Architectural study and leisure vacation. | Conceal unauthorized snooping in reception annex blueprints; dropped watch at 23:15. |
| **Hana Chen** | Hotel Receptionist | Diligent desk duties and guest service. | Conceal 15-minute desk abandonment (pantry tea break) during which the theft occurred. |
| **Elias Thorne** | Investigative Journalist | Writing cultural article on coastal hotels. | Expose founding arson fraud; attempted earlier bribe at 21:30. |

---

## 4. Chronological Timeline vs. Presentation Order

### Authoritative World Truth Chronology (`events.json`)
1. **21:30 (`evt_01`)**: Elias attempts to bribe Hana at the reception desk with $200 for archive keys; Hana refuses.
2. **22:00 (`evt_02`)**: Daniel begins studying architectural plans in the library.
3. **22:45 (`evt_03`)**: Elias reviews public records in the hotel lounge.
4. **23:15 (`evt_04`)**: Daniel walks to the reception annex for a gazette and drops his silver watch behind the desk.
5. **23:22 (`evt_05`)**: Mira enters the private office, unlocks the safe with her authorized combination, and takes the letter.
6. **23:25 (`evt_06`)**: Mira scratches the safe plate with a letter opener to stage a break-in.
7. **23:28 (`evt_07`)**: Mira hides the letter in the grandfather clock, shedding blue velvet fibers; Hana glimpses her.
8. **23:50 (`evt_08`)**: Hana discovers the office door open and the safe ajar, sounding the internal alarm.

### Narrative Scene Presentation Order (`scenes.json`)
- **Scene 01 (`scene_01`)**: *The Morning Alarm* (Discovery of open safe and missing letter).
- **Scene 02 (`scene_02`)**: *The Reception Desk & The Dropped Watch* (Finding Daniel's watch).
- **Scene 03 (`scene_03`)**: *Interviewing Daniel in the Library* (Confronting Daniel with the watch).
- **Scene 04 (`scene_04`)**: *The Lounge Inquiries with Elias* (Discovering Elias's research and bribe attempt).
- **Scene 05 (`scene_05`)**: *Inspection of the Manager's Office* (Forensic discovery of combination entry & staged marks).
- **Scene 06 (`scene_06`)**: *The South Corridor & The Grandfather Clock* (Finding velvet fibers).
- **Scene 07 (`scene_07`)**: *Hana's Formal Statement* (Hana confesses the tea break and sighting Mira).
- **Scene 08 (`scene_08`)**: *The Final Confrontation* (Presenting the unified evidence chain to Mira).

---

## 5. Evidence Chain & Unlock Logic

```mermaid
flowchart TD
    E0[Initial Discoveries: ev_safe_status, ev_reception_log, ev_silver_watch] --> E1[ev_safe_combination_record: Legitimate combination used]
    E1 --> E2[ev_scratch_marks: Staged tool marks on open safe]
    
    E0 --> E3[ev_pantry_tea_receipt: Hana away in pantry 23:20-23:35]
    E3 --> E4[ev_hana_true_statement: Glimpsed Mira with blue folio at 23:28]
    
    E4 --> E5[ev_velvet_fiber: Blue velvet fibers on grandfather clock latch]
    E5 --> E6[ev_letter_hidden_location: 1928 letter recovered from clock]
    
    E2 & E4 & E6 --> SOL[Definitive Accusation: Mira staged theft & relocated letter]
```

### Deterministic Unlock Requirements
- `ev_letter_hidden_location` requires `ev_velvet_fiber`.
- `ev_velvet_fiber` requires `ev_hana_true_statement`.
- `ev_hana_true_statement` requires `ev_pantry_tea_receipt`.
- `ev_scratch_marks` requires `ev_safe_combination_record`.
- `ev_safe_combination_record` requires `ev_safe_status`.

---

## 6. Character Knowledge Boundary Architecture

SceneSense enforces strict boundaries at the data layer using `KnowledgeBoundaryService`:
1. **Isolated Knowledge Projections**: Character agents query `get_character_events(character_id)` and `get_character_evidence(character_id)`. Ground-truth events where `character_id not in event.known_by_character_ids` are never returned.
2. **No Leakage Through Prompts**: Secret events (such as `evt_05` and `evt_06` where Mira opens the safe) cannot leak through retrieval for Daniel or Elias because they are completely absent from their queryable domain models.
3. **In-World Lies vs Hallucinations**: Daniel's verbal claim that he "never left the library" is preserved as a character claim. The service tests that a character's claim does not overwrite `EventDefinition` world truth.
4. **Player Visibility Gate**: Undiscovered evidence cannot be retrieved by player-facing interfaces until prerequisite discovery requirements are met.

---

## 7. Deterministic Validator Rules

`CaseValidator` enforces 9 integrity constraints:
1. **Identifier Uniqueness**: No duplicate character, scene, event, or evidence IDs.
2. **Referential Integrity**: All character, event, and evidence references resolve to existing entities.
3. **Strict Chronological Sequence**: Event `chronological_order` must be strictly increasing.
4. **Physical Object State Consistency**: Objects cannot change from state A to state B unless state A was the immediately preceding state.
5. **Physical Location Continuity**: Objects cannot teleport between non-adjacent locations without an explicit intermediate event.
6. **Knowledge Consistency**: Event primary characters and witnesses are strictly required in `known_by_character_ids`.
7. **Discovery Requirement Graph**: All evidence unlock requirements must point to existing evidence IDs and form valid DAG paths.
8. **Solution Specification**: Exactly one valid culprit must be designated.
9. **Evidence Chain Soundness**: Every link in the solution chain must resolve to existing evidence with explicit proof statements.

---

## 8. Integration with Future Agents & SceneBench

In subsequent milestones:
- **Character Agents**: Will be initialized with `KnowledgeBoundaryService.get_character_events(char_id)` as their retrieval corpus.
- **RAG System**: Will index only the authorized knowledge projections, ensuring privacy boundaries at the vector/retrieval layer.
- **SceneBench**: Will run automated interrogations to verify that prompt pressure cannot induce characters to disclose facts outside their knowledge set.
