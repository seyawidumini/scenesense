"""Factory for creating LLM clients based on environment configuration."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from llm.client import CachingLLMClient, LLMClient, MockLLMClient
from llm.gemini import GeminiLLMClient

if TYPE_CHECKING:
    import httpx


def create_llm_client(
    transport: httpx.BaseTransport | None = None,
    force_provider: str | None = None,
) -> LLMClient:
    """Instantiate the configured LLM client.

    Provider resolution:
    - Default: "mock" (offline deterministic mock, 0 network calls).
    - Hosted: "gemini" (direct REST API call via GeminiLLMClient).
    - Wrapped by CachingLLMClient if SCENESENSE_LLM_CACHE='true'.
    """
    provider = (
        force_provider
        or os.environ.get("SCENESENSE_LLM_PROVIDER", "mock")
    ).strip().lower()

    client: LLMClient
    if provider == "mock":
        client = MockLLMClient()
    elif provider == "gemini":
        client = GeminiLLMClient(transport=transport)
    else:
        raise ValueError(
            f"Unsupported SCENESENSE_LLM_PROVIDER: '{provider}'. Supported providers: 'mock', 'gemini'."
        )

    # Optional disk-based response caching
    enable_cache = os.environ.get("SCENESENSE_LLM_CACHE", "false").strip().lower() in (
        "true",
        "1",
        "yes",
    )
    if enable_cache:
        cache_dir = os.environ.get("SCENESENSE_CACHE_DIR", "llm_cache")
        client = CachingLLMClient(wrapped_client=client, cache_dir=cache_dir)

    return client
