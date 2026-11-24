# Hosted LLM Provider Integration Guide (Milestone 5A)

SceneSense AI uses a provider-independent `LLMClient` protocol that decouples character dialogue generation from any specific hosted API.

## Default Mode: Zero-Network Deterministic Mock

By default, SceneSense runs completely offline with **zero network calls**, zero API key requirements, and zero cost:
- `SCENESENSE_LLM_PROVIDER=mock` (or unset)
- Uses `CharacterInterviewLLMClient` for in-character dialogue and boundary enforcement.
- All unit, integration, and SceneBench CI tests execute in this mode.

## Opting In to Live Hosted Inference (Gemini)

To enable live inference through Google Gemini:

### 1. Set Environment Variables
```bash
# Windows PowerShell
$env:SCENESENSE_LLM_PROVIDER = "gemini"
$env:GEMINI_API_KEY = "AIzaSy..."  # Your actual Gemini API key
$env:SCENESENSE_LLM_MODEL = "gemini-3.8-flash"  # Default: gemini-3.8-flash (current stable Flash model)

# Optional: enable disk caching to prevent duplicate API spend
$env:SCENESENSE_LLM_CACHE = "true"
$env:SCENESENSE_CACHE_DIR = "llm_cache"
```

### 2. Run the FastAPI Application
```bash
uvicorn api.main:app --reload --port 8000
```

### 3. Run SceneBench on Live Gemini (Optional Opt-In)
```bash
python -m scenebench.runner --mode ablation --output docs/scenebench_live_ablation.json
```

## Security & Knowledge Boundary Guarantees

When hosted inference is enabled, the model is treated as an **untrusted voice layer, not the brain**:
1. **Pre-Filtered Retrieval:** The hosted model receives *only* the top-k boundary-authorized memories compiled by `KnowledgeRetriever`.
2. **Zero Ground-Truth Exposure:** `solution.json`, unobserved case events, and unrevealed clues are strictly excluded before prompt formatting.
3. **Prompt Safety Verification:** Every compiled prompt passes through `CharacterPromptBuilder.verify_prompt_safety()`, which raises `PromptSafetyViolationError` if developer secrets or forbidden tokens are present.
4. **Header-Based Authentication:** API keys are sent via the `x-goog-api-key` HTTP header, never in URLs or query strings.
5. **No Secret Logging:** `GeminiLLMClient.__repr__()` redacts API keys, and error messages sanitize credentials.

## Reliability & Failure Handling

- **Rate Limits & Transient Errors (429, 503, 504):** Bounded exponential backoff with a hard maximum of 1-2 retries (`SCENESENSE_LLM_MAX_RETRIES=1`) to prevent runaway API spend.
- **Client Errors (400, 401, 403):** Fail immediately with `LLMProviderError`; zero retries.
- **Timeouts:** Controlled by `SCENESENSE_LLM_TIMEOUT` (default: 20s).
- **FastAPI Mapping:** `LLMProviderError` maps cleanly to HTTP 502 Bad Gateway without fabricating character speech.
