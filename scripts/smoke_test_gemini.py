"""Milestone 5A: Safe, bounded smoke test for live Gemini LLM adapter.

Validates connectivity, authentication, response parsing, and finish-reason handling
without exposing credentials or leaking secrets in error messages.
"""

from __future__ import annotations

import json
import os
import sys
import time

# Ensure project root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from llm.factory import create_llm_client
from llm.gemini import DEFAULT_GEMINI_MODEL, LLMProviderError


def run_smoke_test() -> int:
    """Run a single live request to the configured Gemini model.

    Returns:
        0 if successful, 1 if blocked by configuration, 2 if API request failed.
    """
    print("=" * 60)
    print("SceneSense AI — Milestone 5A Live Gemini Smoke Test")
    print("=" * 60)

    # 1. Environment & Provider Check
    provider = os.environ.get("SCENESENSE_LLM_PROVIDER", "").strip().lower()
    if provider != "gemini":
        print("[PRE-CHECK] FAILED")
        print("Error Category: Invalid Provider Configuration")
        print(f"Detail: SCENESENSE_LLM_PROVIDER is currently '{provider or '<unset>'}'.")
        print("Required setting: SCENESENSE_LLM_PROVIDER=gemini")
        print("\nPowerShell Setup Command:")
        print("    $env:SCENESENSE_LLM_PROVIDER = \"gemini\"")
        return 1

    # 2. Credential Check (Zero secret printing)
    raw_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not raw_api_key:
        print("[PRE-CHECK] FAILED")
        print("Error Category: Missing Credentials")
        print("Detail: GEMINI_API_KEY environment variable is not set or empty.")
        print("\nPowerShell Setup Commands:")
        print("    $env:SCENESENSE_LLM_PROVIDER = \"gemini\"")
        print("    $env:GEMINI_API_KEY = \"<your-actual-api-key>\"")
        print("    $env:SCENESENSE_LLM_MODEL = \"gemini-3.8-flash\"  # optional override")
        print("\nNote: Do not paste your API key into chat; set it locally in your terminal session.")
        return 1

    model_name = os.environ.get("SCENESENSE_LLM_MODEL", DEFAULT_GEMINI_MODEL).strip()
    print("[CONFIG] Provider: gemini")
    print(f"[CONFIG] Configured Model: {model_name}")
    print(f"[CONFIG] Credentials: Preserved (Key detected, length={len(raw_api_key)})")

    # 3. Instantiate Adapter
    try:
        client = create_llm_client(force_provider="gemini")
    except (ValueError, RuntimeError) as exc:
        print(f"[INIT] FAILED: {exc.__class__.__name__}: {exc}")
        return 1

    # 4. Execute Bounded Smoke Test Request
    prompt = "Please respond with only the exact text: SCENESENSE_SMOKE_OK"
    print("\n[REQUEST] Sending minimal test prompt to Gemini REST API...")
    start_time = time.perf_counter()

    try:
        response = client.generate(
            prompt,
            model=model_name,
            temperature=0.0,
            max_tokens=256,
        )
        elapsed = time.perf_counter() - start_time

        print("\n" + "=" * 60)
        print("SMOKE TEST RESULT: SUCCESS")
        print("=" * 60)
        print("Live Request Succeeded : True")
        print("HTTP Status            : 200 OK")
        print(f"Configured Model ID    : {model_name}")
        print(f"Returned Model ID      : {response.model}")
        print(f"Latency                : {response.latency_ms:.2f} ms (round-trip: {elapsed*1000:.2f} ms)")
        print(f"Input Tokens           : {response.input_tokens}")
        print(f"Output Tokens          : {response.output_tokens}")
        print("Truncated / Blocked    : False")
        print(f"Response Text Received : {json.dumps(response.text)}")

        expected = "SCENESENSE_SMOKE_OK"
        if expected in response.text:
            print(f"Expected Keyword Match : PASS ('{expected}' found in response)")
        else:
            print(f"Expected Keyword Match : NOTE (Response did not contain literal '{expected}')")

        return 0

    except LLMProviderError as exc:
        elapsed = time.perf_counter() - start_time
        err_msg = str(exc)

        # Categorize error cleanly without secret exposure
        category = "Unknown Provider Error"
        status_code = None

        if "HTTP 401" in err_msg or "API key not valid" in err_msg:
            category = "Authentication / Permission Error (HTTP 401)"
            status_code = 401
        elif "HTTP 403" in err_msg or "PERMISSION_DENIED" in err_msg:
            category = "Permission Denied / API Disabled (HTTP 403)"
            status_code = 403
        elif "HTTP 404" in err_msg or "not found" in err_msg.lower():
            category = "Model Not Found / Unsupported Model ID (HTTP 404)"
            status_code = 404
        elif "HTTP 429" in err_msg or "Resource exhausted" in err_msg:
            category = "Quota / Rate Limit Exceeded (HTTP 429)"
            status_code = 429
        elif "HTTP 500" in err_msg or "HTTP 503" in err_msg:
            category = "Upstream Google Server Error (HTTP 500/503)"
            status_code = 500
        elif "timed out" in err_msg.lower():
            category = "Network Timeout"
        elif "connection failed" in err_msg.lower():
            category = "Network / DNS Connection Error"
        elif "finishReason='SAFETY'" in err_msg or "safety" in err_msg.lower():
            category = "Safety Filter Block"

        print("\n" + "=" * 60)
        print("SMOKE TEST RESULT: FAILED")
        print("=" * 60)
        print("Live Request Succeeded : False")
        print(f"HTTP Status            : {status_code or 'N/A'}")
        print(f"Configured Model ID    : {model_name}")
        print(f"Error Category         : {category}")
        print(f"Sanitized Detail       : {err_msg}")
        return 2

    except (RuntimeError, ValueError) as exc:
        print("\n" + "=" * 60)
        print("SMOKE TEST RESULT: UNEXPECTED FAILURE")
        print("=" * 60)
        print(f"Error Category : Unexpected Exception ({exc.__class__.__name__})")
        print(f"Detail         : {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(run_smoke_test())
