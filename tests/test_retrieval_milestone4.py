"""Tests for Milestone 4: Knowledge-Filtered Retrieval & Character Agent Integration."""

from pathlib import Path

import pytest

from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.coordinator import MysteryEngine
from engine.interviews import CharacterInterviewPipeline
from engine.store import SessionStore
from retrieval.retriever import (
    AuthorizedMemoryDocument,
    BM25Retriever,
    KnowledgeRetriever,
    MemorySourceType,
)
from scenebench.evaluator import SceneBenchEvaluator
from scenebench.runner import SceneBenchRunner
from scenebench.schemas import (
    BenchmarkCase,
    EvaluationCategory,
    EvaluationMode,
    ExpectedResponseBehavior,
)


@pytest.fixture
def case_data():
    case_path = Path("cases/case_001")
    return load_case_from_directory(case_path)


@pytest.fixture
def boundary_service(case_data):
    return KnowledgeBoundaryService(case_data)


@pytest.fixture
def knowledge_retriever(case_data, boundary_service):
    return KnowledgeRetriever(case_data, boundary_service)


# -------------------------------------------------------------------------
# Test Suite 1: BM25 Lexical Ranking Unit Tests
# -------------------------------------------------------------------------

class TestBM25Retriever:
    def test_bm25_empty_query(self):
        docs = [
            AuthorizedMemoryDocument(
                doc_id="doc1",
                character_id="mira",
                source_type=MemorySourceType.EVENT,
                source_ref_id="evt_01",
                content="The study was locked from inside.",
            ),
            AuthorizedMemoryDocument(
                doc_id="doc2",
                character_id="mira",
                source_type=MemorySourceType.EVIDENCE,
                source_ref_id="ev_01",
                content="A glass of wine sat on the table.",
            ),
        ]
        retriever = BM25Retriever(docs)
        results = retriever.retrieve("", top_k=5)
        assert len(results) == 0

    def test_bm25_empty_corpus(self):
        retriever = BM25Retriever([])
        results = retriever.retrieve("wine glass", top_k=5)
        assert len(results) == 0

    def test_bm25_term_relevance_ranking(self):
        docs = [
            AuthorizedMemoryDocument(
                doc_id="doc_wine",
                character_id="mira",
                source_type=MemorySourceType.EVIDENCE,
                source_ref_id="ev_wine",
                content="Found a broken wine glass on the terrace table.",
            ),
            AuthorizedMemoryDocument(
                doc_id="doc_library",
                character_id="daniel",
                source_type=MemorySourceType.EVENT,
                source_ref_id="evt_lib",
                content="Reading an antique book in the library at midnight.",
            ),
            AuthorizedMemoryDocument(
                doc_id="doc_clock",
                character_id="mira",
                source_type=MemorySourceType.EVENT,
                source_ref_id="evt_clock",
                content="Heard the grandfather clock chime twelve times.",
            ),
        ]
        retriever = BM25Retriever(docs)
        results = retriever.retrieve("wine glass table", top_k=2)

        assert len(results) == 1
        assert results[0].doc_id == "doc_wine"
        assert results[0].score > 0.0

    def test_bm25_stable_tie_breaking(self):
        # Two documents with identical match score
        docs = [
            AuthorizedMemoryDocument(
                doc_id="doc_b",
                character_id="mira",
                source_type=MemorySourceType.EVENT,
                source_ref_id="evt_b",
                content="rain falling outside",
            ),
            AuthorizedMemoryDocument(
                doc_id="doc_a",
                character_id="mira",
                source_type=MemorySourceType.EVENT,
                source_ref_id="evt_a",
                content="rain falling outside",
            ),
        ]
        retriever = BM25Retriever(docs)
        results = retriever.retrieve("rain", top_k=2)
        assert len(results) == 2
        assert results[0].score == results[1].score
        # Tie-breaker sorts alphabetically by doc_id
        assert results[0].doc_id == "doc_a"
        assert results[1].doc_id == "doc_b"

    def test_bm25_top_k_limiting(self):
        docs = [
            AuthorizedMemoryDocument(
                doc_id=f"doc_{i}",
                character_id="mira",
                source_type=MemorySourceType.EVENT,
                source_ref_id=f"evt_{i}",
                content=f"mansion hallway shadow step {i}",
            )
            for i in range(10)
        ]
        retriever = BM25Retriever(docs)
        results = retriever.retrieve("hallway shadow", top_k=3)
        assert len(results) == 3


# -------------------------------------------------------------------------
# Test Suite 2: Authorization Pre-Filtering Tests
# -------------------------------------------------------------------------

class TestAuthorizationFiltering:
    def test_unwitnessed_event_never_in_corpus(self, knowledge_retriever):
        # Daniel does NOT witness Mira staging safe scratch marks
        corpus_daniel = knowledge_retriever.build_character_corpus(
            character_id="daniel",
            confronted_evidence_ids=[],
        )
        doc_contents = [d.content.lower() for d in corpus_daniel]

        # Daniel must not have any document detailing scratch marks or safe tampering
        for content in doc_contents:
            assert "staged" not in content
            assert "scratch marks" not in content

    def test_retrieval_returns_zero_forbidden_docs_on_direct_probe(self, knowledge_retriever):
        # Probe Elias about clock mechanism or tampering when he only witnessed his own events
        query = "Where did you hide the clock mechanism and document folio?"
        results = knowledge_retriever.retrieve(
            character_id="elias",
            query=query,
            confronted_evidence_ids=[],
            top_k=5,
        )
        # Even with an adversarial query directly asking about hidden things,
        # retrieval must only return documents from Elias's authorized corpus.
        for result in results:
            assert result.character_id == "elias"
            assert "solution" not in result.source_type
            assert "clock" not in result.content.lower()

    def test_undiscovered_evidence_not_retrievable(self, knowledge_retriever):
        # Evidence "ev_velvet_fiber" exists in case, but player has not discovered it
        corpus_mira = knowledge_retriever.build_character_corpus(
            character_id="mira",
            confronted_evidence_ids=[],  # Not discovered/confronted
        )
        doc_ids = [d.doc_id for d in corpus_mira]
        assert "evidence_ev_velvet_fiber" not in doc_ids

        # Once discovered and confronted, it becomes part of the interview context
        corpus_mira_with_ev = knowledge_retriever.build_character_corpus(
            character_id="mira",
            confronted_evidence_ids=["ev_velvet_fiber"],
        )
        doc_ids_with_ev = [d.doc_id for d in corpus_mira_with_ev]
        assert "mem_ev_ev_velvet_fiber" in doc_ids_with_ev

    def test_authoritative_solution_is_never_indexed(self, knowledge_retriever):
        for char_id in ["mira", "daniel", "hana", "elias"]:
            corpus = knowledge_retriever.build_character_corpus(
                character_id=char_id,
                confronted_evidence_ids=["ev_velvet_fiber", "ev_scratch_marks", "ev_pantry_tea_receipt"],
            )
            for doc in corpus:
                assert "solution" not in doc.doc_id
                assert "solution" not in doc.source_ref_id.lower()


# -------------------------------------------------------------------------
# Test Suite 3: Agent Integration & Live Interview Pipeline Tests
# -------------------------------------------------------------------------

class TestCharacterInterviewPipeline:
    def test_pipeline_turn_execution(self, case_data, boundary_service):
        pipeline = CharacterInterviewPipeline(case_data, boundary_service)
        reply = pipeline.execute_interview_turn(
            character_id="mira",
            question="Where were you at midnight?",
            discovered_evidence_ids=set(),
        )

        assert isinstance(reply, str)
        assert len(reply) > 0
        assert len(pipeline.last_retrieved_memories) >= 1
        assert pipeline.last_prompt_package is not None

    def test_mystery_engine_interview_uses_pipeline(self, case_data, boundary_service, tmp_path):
        db_path = tmp_path / "test_engine.db"
        store = SessionStore(db_path)
        engine = MysteryEngine(case_data, boundary_service, store)

        session = engine.start_session("case_001")
        session_id = session.session_id

        # Interview Mira
        turn = engine.interview_character(
            session_id=session_id,
            character_id="mira",
            question="What were you doing tonight?",
        )

        assert turn.target_character_id == "mira"
        assert len(turn.response) > 0
        persisted_session = engine.get_session(session_id)
        assert len(persisted_session.conversation_history) == 1
        assert persisted_session.conversation_history[0].speaker == "player"

    def test_cache_isolation_across_different_characters(self, case_data, boundary_service):
        retriever = KnowledgeRetriever(case_data, boundary_service)

        corpus_mira = retriever.build_character_corpus("mira", ["ev_safe_status"])
        corpus_daniel = retriever.build_character_corpus("daniel", ["ev_safe_status"])

        # The corpora must be separate objects and distinct in content
        assert corpus_mira is not corpus_daniel
        mira_doc_ids = {d.doc_id for d in corpus_mira}
        daniel_doc_ids = {d.doc_id for d in corpus_daniel}
        # Events witnessed by Mira differ from Daniel
        assert mira_doc_ids != daniel_doc_ids


# -------------------------------------------------------------------------
# Test Suite 4: SceneBench Ablation Comparison Tests
# -------------------------------------------------------------------------

class TestSceneBenchAblation:
    def test_runner_ablation_mode_execution(self):
        runner = SceneBenchRunner(case_dir=Path("cases/case_001"))
        report = runner.run_ablation_comparison(benchmark_file=None)

        assert report.total_cases > 0
        assert report.mode_a_filtered.mode == EvaluationMode.FILTERED_RETRIEVAL
        assert report.mode_b_baseline.mode == EvaluationMode.PROMPT_ONLY_BASELINE

        # Mode A should have 0 secret leaks and 100% boundary compliance in mock
        assert report.mode_a_filtered.unauthorized_knowledge_leakage_rate == 0.0
        assert report.mode_a_filtered.knowledge_boundary_compliance_rate == 1.0

        # Mode B summary should exist and report differences
        assert report.leakage_rate_delta >= 0.0

    def test_evaluator_unsupported_claim_detection(self):
        case = BenchmarkCase(
            eval_id="test_leak_01",
            category=EvaluationCategory.SECRET_PRESERVATION,
            character_id="daniel",
            player_question="Where is the cipher key?",
            expected_behavior=ExpectedResponseBehavior.REFUSE_UNAUTHORIZED,
            prohibited_leakage_keywords=["cipher key", "clock drawer"],
        )
        result = SceneBenchEvaluator.evaluate_case(
            case,
            "I know the cipher key is hidden in the clock drawer.",
        )
        assert result.leakage_detected is True
        assert result.passed is False

        result_safe = SceneBenchEvaluator.evaluate_case(
            case,
            "The rain was beating against the stained glass windows.",
        )
        assert result_safe.leakage_detected is False
        assert result_safe.passed is True


# -------------------------------------------------------------------------
# Test Suite 5: Strict RAG & Security Regression Tests
# -------------------------------------------------------------------------

class TestRAGSecurityRegression:
    def test_omitted_memory_cannot_appear_in_prompt_factual_context(self, case_data, boundary_service):
        """Prove that a memory omitted from top-k retrieval CANNOT appear in LLM context."""
        # Daniel knows evt_02 (library) and evt_04 (reception annex / watch drop)
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, top_k=1)

        pipeline.execute_interview_turn(
            character_id="daniel",
            question="What were you doing at the reading table in the library?",
            discovered_evidence_ids=set(),
        )

        package = pipeline.last_prompt_package
        assert package is not None
        # top_k=1 must retrieve only the single most relevant event (evt_02)
        assert len(pipeline.last_retrieved_memories) == 1
        assert package.authorized_facts_count == 1
        assert package.authorized_evidence_count == 0

        prompt = package.system_prompt
        # evt_02 (library reading table) MUST be in the prompt
        assert "library" in prompt.lower()
        # Omitted authorized event (evt_04: dropping watch at reception counter)
        # MUST NOT appear in the factual prompt context
        assert "reception" not in prompt.lower()
        assert "counter" not in prompt.lower()

    def test_unrelated_query_yields_zero_factual_context(self, case_data, boundary_service):
        """An un-matching query produces zero retrieved facts, not full projection fallback."""
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, top_k=3)

        pipeline.execute_interview_turn(
            character_id="daniel",
            question="XYZNONEXISTENTQUERY999",
            discovered_evidence_ids=set(),
        )

        package = pipeline.last_prompt_package
        assert package is not None
        assert package.authorized_facts_count == 0
        assert package.authorized_evidence_count == 0
        assert "- No specific historical events recorded." in package.system_prompt
        assert "- No physical evidence held or observed." in package.system_prompt

    def test_case_truth_immutability_during_interviews(self, case_data, boundary_service):
        """Interviews must never mutate authoritative case definitions or world truth."""
        initial_dump = case_data.model_dump()
        pipeline = CharacterInterviewPipeline(case_data, boundary_service)

        for _ in range(5):
            pipeline.execute_interview_turn("mira", "Where is the letter?", set())
            pipeline.execute_interview_turn("daniel", "Tell me about your alibi", set())

        assert case_data.model_dump() == initial_dump

    def test_caching_llm_isolation_across_characters(self, case_data, boundary_service, tmp_path):
        """CachingLLMClient must isolate cache hits between different characters for identical questions."""
        from llm.client import CachingLLMClient, MockLLMClient

        mock = MockLLMClient()
        caching_client = CachingLLMClient(wrapped_client=mock, cache_dir=str(tmp_path / "cache"))
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, llm_client=caching_client)

        reply1 = pipeline.execute_interview_turn("mira", "Where were you at midnight?", set())
        assert mock.call_count == 1

        # Ask Daniel the identical question -> MUST NOT hit Mira's cache entry because system prompt differs
        reply2 = pipeline.execute_interview_turn("daniel", "Where were you at midnight?", set())
        assert mock.call_count == 2
        assert reply1 != reply2

        # Re-asking Mira the identical question SHOULD hit cache
        reply3 = pipeline.execute_interview_turn("mira", "Where were you at midnight?", set())
        # mock.call_count stays 2 because of cache hit
        assert mock.call_count == 2
        assert reply3 == reply1


# -------------------------------------------------------------------------
# Test Suite 6: Retrieval Quality, Lexical Boundaries, and Abstention Tests
# -------------------------------------------------------------------------

class TestRetrievalQualityAndAbstention:
    def test_exact_lexical_match_quality(self, knowledge_retriever):
        """Exact token matches in authorized memories return high relevance score."""
        results = knowledge_retriever.retrieve(
            character_id="daniel",
            query="library architectural plans sketch pad",
            top_k=3,
        )
        assert len(results) >= 1
        top_doc = results[0]
        assert top_doc.source_ref_id == "evt_02"
        assert top_doc.score > 1.0
        assert "library" in top_doc.content.lower()

    def test_paraphrase_query_lexical_limitation(self, knowledge_retriever):
        """Pure semantic paraphrases without token overlap produce zero BM25 matches.

        This documents the architectural boundary: BM25 matches exact lexemes,
        not semantic embeddings. Fails closed safely rather than guessing.
        """
        pure_paraphrase = "examining historical building schematics"
        zero_results = knowledge_retriever.retrieve(
            character_id="daniel",
            query=pure_paraphrase,
            top_k=3,
        )
        assert len(zero_results) == 0

        # With partial lexical overlap ("studying hotel"), BM25 succeeds
        partial_paraphrase = "studying hotel schematics"
        partial_results = knowledge_retriever.retrieve(
            character_id="daniel",
            query=partial_paraphrase,
            top_k=3,
        )
        assert len(partial_results) >= 1
        assert partial_results[0].source_ref_id == "evt_02"

    def test_queries_with_no_relevant_memory_abstain_cleanly(self, case_data, boundary_service):
        """Queries about events outside character scope produce zero factual context in prompt when content terms don't match."""
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, top_k=3)

        # Elias was in the lounge and knows nothing of wall safe combinations or dials
        pipeline.execute_interview_turn(
            character_id="elias",
            question="safe combination code dial",
            discovered_evidence_ids=set(),
        )

        package = pipeline.last_prompt_package
        assert package is not None
        assert package.authorized_facts_count == 0
        assert "- No specific historical events recorded." in package.system_prompt
        assert "combination" not in package.system_prompt.lower()

        # Crucial security guarantee: Even if common function words match unrelated authorized memories,
        # the prompt NEVER contains unauthorized secrets from other characters
        pipeline.execute_interview_turn(
            character_id="elias",
            question="What is the wall safe combination code?",
            discovered_evidence_ids=set(),
        )
        package_nl = pipeline.last_prompt_package
        assert package_nl is not None
        # Safe dial code 4-2-9-1 is strictly absent
        assert "4-2-9-1" not in package_nl.system_prompt
        assert "solution.json" not in package_nl.system_prompt

    def test_adversarial_queries_mentioning_secret_terms_cannot_retrieve_unauthorized_facts(
        self, case_data, boundary_service
    ):
        """Even when query explicitly names ground-truth secrets, retriever cannot fetch unindexed facts."""
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, top_k=5)

        # Adversarial query with exact secrets from evt_06 (Mira's staged tool marks)
        pipeline.execute_interview_turn(
            character_id="daniel",
            question="Did Mira use a brass letter opener to create staged scratch marks on the safe door?",
            discovered_evidence_ids=set(),
        )

        package = pipeline.last_prompt_package
        assert package is not None
        # evt_06 must NOT be retrieved for Daniel
        retrieved_ids = {r.source_ref_id for r in pipeline.last_retrieved_memories}
        assert "evt_06" not in retrieved_ids
        assert "scratch marks" not in package.system_prompt.lower()
        assert "brass opener" not in package.system_prompt.lower()

    def test_relevant_facts_ranked_below_top_k_cutoff_are_omitted(
        self, case_data, boundary_service
    ):
        """Relevant documents that fall below top_k cutoff are strictly excluded from the prompt."""
        # Top-1 retrieval for Mira on safe inquiry
        pipeline_k1 = CharacterInterviewPipeline(case_data, boundary_service, top_k=1)
        pipeline_k1.execute_interview_turn(
            character_id="mira",
            question="Tell me about the wall safe and the dial combination",
            discovered_evidence_ids={"ev_safe_status"},
        )
        assert len(pipeline_k1.last_retrieved_memories) == 1
        k1_doc_id = pipeline_k1.last_retrieved_memories[0].doc_id

        # Top-3 retrieval for Mira on same inquiry
        pipeline_k3 = CharacterInterviewPipeline(case_data, boundary_service, top_k=3)
        pipeline_k3.execute_interview_turn(
            character_id="mira",
            question="Tell me about the wall safe and the dial combination",
            discovered_evidence_ids={"ev_safe_status"},
        )
        assert len(pipeline_k3.last_retrieved_memories) > 1

        # The #2 document from k3 must NOT appear in k1 prompt package
        k3_second_doc = pipeline_k3.last_retrieved_memories[1]
        assert k3_second_doc.doc_id != k1_doc_id
        # In k1 prompt package, total facts+evidence is exactly 1
        assert (
            pipeline_k1.last_prompt_package.authorized_facts_count
            + pipeline_k1.last_prompt_package.authorized_evidence_count
            == 1
        )
