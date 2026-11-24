"""Hosted Gemini REST API client adapter adhering to LLMClient protocol."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

from llm.client import LLMResponse

logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL: str = "gemini-3.8-flash"


class LLMProviderError(RuntimeError):
    """Raised when a hosted LLM provider encounters an API error, rate limit, timeout, or malformed response."""


class GeminiLLMClient:
    """Lightweight hosted adapter for Google Gemini models via direct REST API using httpx.

    Zero extra SDK dependencies required. Uses header-based authentication
    (x-goog-api-key) so API keys are never exposed in URL query parameters or logs.
    """

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        api_key: str | None = None,
        default_model: str = DEFAULT_GEMINI_MODEL,
        timeout_seconds: float = 20.0,
        max_retries: int = 1,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key or not key.strip():
            raise ValueError(
                "GEMINI_API_KEY environment variable is required when using GeminiLLMClient."
            )
        self._api_key = key.strip()
        self.default_model = os.environ.get("SCENESENSE_LLM_MODEL", default_model)
        self.timeout_seconds = float(
            os.environ.get("SCENESENSE_LLM_TIMEOUT", str(timeout_seconds))
        )
        self.max_retries = min(
            int(os.environ.get("SCENESENSE_LLM_MAX_RETRIES", str(max_retries))), 2
        )
        self._transport = transport
        self.call_count: int = 0

    def __repr__(self) -> str:
        return f"GeminiLLMClient(default_model='{self.default_model}', timeout={self.timeout_seconds}s, api_key='***')"

    def _get_client(self) -> httpx.Client:
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        return httpx.Client(
            headers=headers,
            timeout=self.timeout_seconds,
            transport=self._transport,
        )

    def _sanitize_model_name(self, model: str) -> str:
        # If model is internal alias like "char-mira-agent", route to default Gemini model
        if model.startswith(("char-", "mock-")):
            return self.default_model
        return model

    def generate(
        self,
        prompt: str,
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 256,
        system: str | None = None,
    ) -> LLMResponse:
        """Call Gemini REST generateContent endpoint with bounded retry and error sanitization."""
        self.call_count += 1
        target_model = self._sanitize_model_name(model)
        url = f"{self.BASE_URL}/{target_model}:generateContent"

        # Build payload according to Gemini REST specification
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": float(temperature),
                "maxOutputTokens": int(max_tokens),
            },
        }

        if system:
            payload["system_instruction"] = {
                "parts": [{"text": system}]
            }

        start_time = time.perf_counter()
        last_error: Exception | None = None

        with self._get_client() as client:
            for attempt in range(self.max_retries + 1):
                try:
                    resp = client.post(url, json=payload)
                    if resp.status_code == 200:
                        data = resp.json()
                        return self._parse_success_response(
                            data=data,
                            target_model=target_model,
                            start_time=start_time,
                        )

                    # Transient error (rate limit or server unavailable) -> retry if attempts remain
                    if resp.status_code in (429, 503, 504) and attempt < self.max_retries:
                        time.sleep(0.5 * (2**attempt))
                        continue

                    # Unrecoverable or exhausted retries
                    error_detail = ""
                    try:
                        err_json = resp.json()
                        error_detail = err_json.get("error", {}).get("message", resp.text)
                    except (json.JSONDecodeError, ValueError):
                        error_detail = resp.text[:200]

                    raise LLMProviderError(
                        f"Gemini API returned HTTP {resp.status_code}: {error_detail}"
                    )

                except httpx.TimeoutException as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        time.sleep(0.5 * (2**attempt))
                        continue
                    raise LLMProviderError(
                        f"Gemini API request timed out after {self.timeout_seconds}s."
                    ) from exc

                except (httpx.NetworkError, httpx.RequestError) as exc:
                    last_error = exc
                    if attempt < self.max_retries:
                        time.sleep(0.5 * (2**attempt))
                        continue
                    raise LLMProviderError(
                        f"Gemini network connection failed: {exc.__class__.__name__}"
                    ) from exc

        raise LLMProviderError(
            f"Gemini API request failed after {self.max_retries} retries: {last_error}"
        )

    def _parse_success_response(
        self,
        data: dict[str, Any],
        target_model: str,
        start_time: float,
    ) -> LLMResponse:
        candidates = data.get("candidates")
        if not candidates or not isinstance(candidates, list):
            # Check prompt feedback for safety block
            feedback = data.get("promptFeedback", {})
            block_reason = feedback.get("blockReason")
            if block_reason:
                raise LLMProviderError(
                    f"Gemini blocked generation for safety: {block_reason}"
                )
            raise LLMProviderError("Gemini API returned malformed response: missing candidates list.")

        first_cand = candidates[0]
        finish_reason = first_cand.get("finishReason", "UNKNOWN")
        if finish_reason in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT"):
            raise LLMProviderError(
                f"Gemini candidate generation terminated with finishReason='{finish_reason}'."
            )

        content = first_cand.get("content", {})
        parts = content.get("parts", [])
        if not parts or not isinstance(parts, list):
            raise LLMProviderError("Gemini candidate contains no content parts.")

        text_part = parts[0].get("text", "")
        if not text_part.strip():
            raise LLMProviderError("Gemini returned empty text output.")

        # Extract token counts from usageMetadata if present
        usage = data.get("usageMetadata", {})
        input_tokens = int(usage.get("promptTokenCount", 0))
        output_tokens = int(usage.get("candidatesTokenCount", 0))

        latency_ms = (time.perf_counter() - start_time) * 1000.0

        return LLMResponse(
            text=text_part.strip(),
            model=target_model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=round(latency_ms, 3),
            cached=False,
        )
