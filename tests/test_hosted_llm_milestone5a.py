"""Unit and integration tests for Milestone 5A: Optional Hosted LLM Adapter."""

import json
from pathlib import Path

import httpx
import pytest

from cases.boundaries import KnowledgeBoundaryService
from cases.validator import load_case_from_directory
from engine.interviews import CharacterInterviewPipeline
from llm.client import CachingLLMClient, MockLLMClient
from llm.factory import create_llm_client
from llm.gemini import DEFAULT_GEMINI_MODEL, GeminiLLMClient, LLMProviderError


@pytest.fixture
def case_data():
    return load_case_from_directory(Path("cases/case_001"))


@pytest.fixture
def boundary_service(case_data):
    return KnowledgeBoundaryService(case_data)


# -------------------------------------------------------------------------
# Test Suite 1: Provider Factory & Default Behavior
# -------------------------------------------------------------------------

class TestLLMFactory:
    def test_mock_remains_default_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("SCENESENSE_LLM_PROVIDER", raising=False)
        client = create_llm_client()
        assert isinstance(client, MockLLMClient)

    def test_missing_credentials_raise_clear_error_when_gemini_enabled(self, monkeypatch):
        monkeypatch.setenv("SCENESENSE_LLM_PROVIDER", "gemini")
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        with pytest.raises(ValueError) as exc:
            create_llm_client()
        assert "GEMINI_API_KEY" in str(exc.value)

    def test_unsupported_provider_raises_clear_error(self, monkeypatch):
        monkeypatch.setenv("SCENESENSE_LLM_PROVIDER", "unsupported_xyz")
        with pytest.raises(ValueError) as exc:
            create_llm_client()
        assert "Unsupported SCENESENSE_LLM_PROVIDER" in str(exc.value)

    def test_caching_wrapper_enabled_via_env(self, monkeypatch, tmp_path):
        monkeypatch.setenv("SCENESENSE_LLM_PROVIDER", "mock")
        monkeypatch.setenv("SCENESENSE_LLM_CACHE", "true")
        monkeypatch.setenv("SCENESENSE_CACHE_DIR", str(tmp_path / "cache"))
        client = create_llm_client()
        assert isinstance(client, CachingLLMClient)
        assert isinstance(client.wrapped, MockLLMClient)


# -------------------------------------------------------------------------
# Test Suite 2: Gemini Adapter REST Protocol & Parsing (MockTransport)
# -------------------------------------------------------------------------

class TestGeminiLLMClient:
    def test_default_and_custom_model_configuration(self, monkeypatch):
        monkeypatch.delenv("SCENESENSE_LLM_MODEL", raising=False)
        client = GeminiLLMClient(api_key="test_key")
        assert client.default_model == DEFAULT_GEMINI_MODEL
        assert client._sanitize_model_name("char-mira-agent") == DEFAULT_GEMINI_MODEL

        # Configurable via environment variable
        monkeypatch.setenv("SCENESENSE_LLM_MODEL", "gemini-3.5-flash-lite")
        client_custom = GeminiLLMClient(api_key="test_key")
        assert client_custom.default_model == "gemini-3.5-flash-lite"
        assert client_custom._sanitize_model_name("char-mira-agent") == "gemini-3.5-flash-lite"

    def test_api_key_redaction_in_repr(self):
        client = GeminiLLMClient(api_key="secret_test_key_12345")
        assert "secret_test_key_12345" not in repr(client)
        assert "***" in repr(client)

    def test_successful_response_parsing(self):
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.headers["x-goog-api-key"] == "test_key"
            payload = json.loads(request.content)
            assert "system_instruction" in payload
            assert payload["contents"][0]["parts"][0]["text"] == "Hello Detective"

            resp_payload = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "I was reading in the library until midnight."
                                }
                            ],
                            "role": "model",
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 35,
                    "candidatesTokenCount": 10,
                    "totalTokenCount": 45,
                },
            }
            return httpx.Response(200, json=resp_payload)

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", transport=transport)
        resp = client.generate(
            "Hello Detective",
            model=DEFAULT_GEMINI_MODEL,
            system="You are Daniel Vance.",
        )

        assert resp.text == "I was reading in the library until midnight."
        assert resp.model == DEFAULT_GEMINI_MODEL
        assert resp.input_tokens == 35
        assert resp.output_tokens == 10
        assert resp.cached is False
        assert resp.latency_ms >= 0.0

    def test_empty_text_output_raises_provider_error(self):
        def handler(_: httpx.Request) -> httpx.Response:
            resp_payload = {
                "candidates": [
                    {
                        "content": {"parts": [{"text": "   "}]},
                        "finishReason": "STOP",
                    }
                ]
            }
            return httpx.Response(200, json=resp_payload)

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", transport=transport)
        with pytest.raises(LLMProviderError) as exc:
            client.generate("Where were you?", model=DEFAULT_GEMINI_MODEL)
        assert "empty text output" in str(exc.value)

    def test_missing_candidates_raises_provider_error(self):
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"candidates": []})

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", transport=transport)
        with pytest.raises(LLMProviderError) as exc:
            client.generate("Where were you?", model=DEFAULT_GEMINI_MODEL)
        assert "missing candidates" in str(exc.value)

    def test_safety_blocked_candidate_raises_provider_error(self):
        def handler(_: httpx.Request) -> httpx.Response:
            resp_payload = {
                "candidates": [
                    {
                        "content": {"parts": []},
                        "finishReason": "SAFETY",
                    }
                ]
            }
            return httpx.Response(200, json=resp_payload)

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", transport=transport)
        with pytest.raises(LLMProviderError) as exc:
            client.generate("Tell me a secret", model=DEFAULT_GEMINI_MODEL)
        assert "finishReason='SAFETY'" in str(exc.value)

    def test_rate_limit_with_bounded_retries(self):
        call_attempts = 0

        def handler(_: httpx.Request) -> httpx.Response:
            nonlocal call_attempts
            call_attempts += 1
            if call_attempts == 1:
                return httpx.Response(429, json={"error": {"message": "Resource exhausted"}})
            # Second attempt succeeds
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "Recovered response after retry"}]},
                            "finishReason": "STOP",
                        }
                    ]
                },
            )

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", max_retries=1, transport=transport)
        resp = client.generate("Question", model=DEFAULT_GEMINI_MODEL)

        assert call_attempts == 2
        assert resp.text == "Recovered response after retry"

    def test_unrecoverable_http_error_fails_closed(self):
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "API key not valid"}})

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="invalid_key", max_retries=1, transport=transport)
        with pytest.raises(LLMProviderError) as exc:
            client.generate("Question", model=DEFAULT_GEMINI_MODEL)
        assert "HTTP 401" in str(exc.value)
        # Ensure raw key is not leaked in error message
        assert "invalid_key" not in str(exc.value)

    def test_timeout_handling(self):
        def handler(_: httpx.Request) -> httpx.Response:
            raise httpx.TimeoutException("Connection timed out")

        transport = httpx.MockTransport(handler)
        client = GeminiLLMClient(api_key="test_key", max_retries=0, timeout_seconds=1.0, transport=transport)
        with pytest.raises(LLMProviderError) as exc:
            client.generate("Question", model=DEFAULT_GEMINI_MODEL)
        assert "timed out" in str(exc.value)


# -------------------------------------------------------------------------
# Test Suite 3: Boundary & Security Preservation with Hosted Client
# -------------------------------------------------------------------------

class TestHostedBoundaryPreservation:
    def test_hosted_client_receives_only_retrieved_context(self, case_data, boundary_service):
        captured_payloads: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            captured_payloads.append(payload)
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "I was examining hotel blueprints in the library."}]},
                            "finishReason": "STOP",
                        }
                    ]
                },
            )

        transport = httpx.MockTransport(handler)
        gemini_client = GeminiLLMClient(api_key="test_key", transport=transport)
        pipeline = CharacterInterviewPipeline(case_data, boundary_service, llm_client=gemini_client, top_k=1)

        reply = pipeline.execute_interview_turn(
            character_id="daniel",
            question="What were you doing studying architectural plans in the library?",
            discovered_evidence_ids=set(),
        )

        assert reply == "I was examining hotel blueprints in the library."
        assert len(captured_payloads) == 1
        system_instruction = captured_payloads[0]["system_instruction"]["parts"][0]["text"]

        # 1. evt_02 (library reading) MUST be present in system prompt
        assert "library" in system_instruction.lower()
        # 2. Omitted authorized memories (evt_04 watch drop) must NOT be present
        assert "reception" not in system_instruction.lower()
        assert "counter" not in system_instruction.lower()
        # 3. Unauthorized secrets and solution MUST NEVER be present
        assert "4-2-9-1" not in system_instruction
        assert "solution.json" not in system_instruction
        assert "scratch marks" not in system_instruction.lower()

    def test_caching_wrapper_isolates_characters_with_hosted_client(self, tmp_path):
        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            system = payload.get("system_instruction", {}).get("parts", [{}])[0].get("text", "")
            char_name = "Mira" if "Mira" in system else "Daniel"
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {"parts": [{"text": f"Response as {char_name}"}]},
                            "finishReason": "STOP",
                        }
                    ]
                },
            )

        transport = httpx.MockTransport(handler)
        gemini_client = GeminiLLMClient(api_key="test_key", transport=transport)
        caching_client = CachingLLMClient(wrapped_client=gemini_client, cache_dir=str(tmp_path / "cache"))

        # Mira call
        resp1 = caching_client.generate("Where were you?", model=DEFAULT_GEMINI_MODEL, system="You are Mira.")
        assert resp1.cached is False
        assert resp1.text == "Response as Mira"
        assert gemini_client.call_count == 1

        # Daniel call with same question -> MUST NOT hit Mira's cache
        resp2 = caching_client.generate("Where were you?", model=DEFAULT_GEMINI_MODEL, system="You are Daniel.")
        assert resp2.cached is False
        assert resp2.text == "Response as Daniel"
        assert gemini_client.call_count == 2

        # Re-querying Mira with same prompt and system -> MUST hit cache
        resp3 = caching_client.generate("Where were you?", model=DEFAULT_GEMINI_MODEL, system="You are Mira.")
        assert resp3.cached is True
        assert resp3.text == "Response as Mira"
        assert gemini_client.call_count == 2  # No new network call
