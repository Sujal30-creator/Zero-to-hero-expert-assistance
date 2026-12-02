# Requirements: Phase 1, Gemini AI Foundation

Status: **DRAFT, awaiting approval.** No application code has been written.

## Introduction

This phase adds a reusable, secure Google Gemini integration to the existing FastAPI backend (`backend/app/`). It provides configuration, a shared SDK client, a text-generation service, an embedding service, and a provider-error taxonomy. Later phases (semantic search, RAG assistant, note and task intelligence, quizzes) build on it.

Verified facts this spec relies on (checked against Google's current docs at aistudio.google.com and the `google-genai` 3.6.1 wheel, downloaded to `/tmp` for inspection only):

- The Interactions API is the documented, recommended text interface. It requires `google-genai >= 2.3.0`. `gemini-4-hydrogen` is listed as supported there.
- `gemini-embedding-2` exists, uses `client.models.embed_content`, and has an 8,192-token input limit. Its output dimension is flexible from 128 to 3072 (default 3072).
- Gemini 4 models ignore `temperature`, `top_p` and `top_k` and return deprecation headers.
- Interactions are stored server-side by default (`store=true`, 55 days on the paid tier, 1 day on the free tier).
- `google-genai 3.6.1` requires Python >= 3.11. The project venv is Python 3.12.16.

### Glossary

- **Gemini layer**: the new package `backend/app/services/gemini/`.
- **Provider error**: any exception raised by the `google-genai` SDK or its HTTP stack.
- **Configured**: `GEMINI_API_KEY` is set to a non-blank value.

---

## A. Functional requirements

### Requirement 1: Gemini configuration

**User story:** As the application owner, I want all Gemini settings in the existing Pydantic `Settings`, so that models and limits can change without code changes.

Acceptance criteria:

1. THE `Settings` class in `backend/app/core/config.py` SHALL define `GEMINI_API_KEY`, `GEMINI_TEXT_MODEL`, `GEMINI_EMBEDDING_MODEL`, `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_RETRIES`, `GEMINI_RETRY_INITIAL_DELAY_SECONDS`, `GEMINI_RETRY_MAX_DELAY_SECONDS`, `GEMINI_STORE_INTERACTIONS`, `GEMINI_DEFAULT_MAX_OUTPUT_TOKENS` and `GEMINI_EMBEDDING_DIMENSIONS`.
2. THE default for `GEMINI_TEXT_MODEL` SHALL be `gemini-4-hydrogen`, and the default for `GEMINI_EMBEDDING_MODEL` SHALL be `gemini-embedding-2`.
3. THE model identifiers SHALL be read only from `Settings`. No other module SHALL contain a hardcoded model string, except these defaults and documentation.
4. `GEMINI_API_KEY` SHALL be typed as an optional secret (`SecretStr | None`). A missing, empty or whitespace-only value SHALL be treated as not configured.
5. WHEN `GEMINI_API_KEY` is absent, THE application SHALL start, and every existing non-AI endpoint SHALL behave exactly as before.
6. IF a numeric Gemini setting is out of range (for example a negative retry count or a timeout of zero), THEN `Settings` validation SHALL fail at startup with a message that names the setting. A validation message SHALL NEVER include the API key.
7. THE API key SHALL NOT be exposed through any API response, any `NEXT_PUBLIC_*` variable, or any frontend file.

### Requirement 2: Shared Gemini client

**User story:** As a backend developer, I want one reusable async client wired into the app lifecycle, so that requests do not create a new SDK client each time.

Acceptance criteria:

1. THE Gemini layer SHALL build at most one `google.genai.Client` per process, from the `google-genai` package, and reuse it for all calls.
2. THE client SHALL be created lazily on first use, not at import time, so that startup never depends on the SDK or the network.
3. THE client SHALL be created with the key from `Settings` passed explicitly, a request timeout from `GEMINI_TIMEOUT_SECONDS`, and the SDK's own retries disabled so that the retry policy in Requirement 6 is the only one.
4. WHEN the application shuts down, THE FastAPI `lifespan` in `backend/app/main.py` SHALL close the client's async resources if a client was created.
5. WHEN a service method is called while the app is not configured, THE Gemini layer SHALL raise `GeminiNotConfiguredError` before any network activity.
6. THE services SHALL be available to route handlers through `Depends(...)` providers in `backend/app/dependencies.py`, consistent with the existing `get_current_user` convention.
7. ALL SDK calls SHALL use the async interfaces (`client.aio.interactions.create`, `client.aio.models.embed_content`). No blocking SDK call SHALL run on the event loop.

### Requirement 3: Text generation

**User story:** As a feature developer, I want a single text-generation method, so that every AI feature calls Gemini the same way.

Acceptance criteria:

1. THE `TextGenerationService.generate_text` method SHALL accept a user prompt, an optional system instruction, an optional temperature, an optional maximum output token count, and an optional model override.
2. THE service SHALL call the Interactions API (`interactions.create`), passing `model`, `input`, `system_instruction` (when given), `generation_config` (when any option applies) and `store`.
3. THE service SHALL send `store=false` unless `GEMINI_STORE_INTERACTIONS` is true.
4. WHEN `temperature` is provided AND the model accepts sampling parameters, THE service SHALL send it in `generation_config`. WHEN the model is one that ignores sampling parameters (Gemini 3.6 and later, including Gemini 4), THE service SHALL omit it and log a debug message.
5. WHEN `max_output_tokens` is not provided, THE service SHALL use `GEMINI_DEFAULT_MAX_OUTPUT_TOKENS`.
6. THE service SHALL return a `TextGenerationResult` holding the text, the model used, the interaction status, and token usage when the provider reports it.
7. IF the prompt is empty, whitespace-only, or longer than the documented maximum, THEN THE service SHALL raise `GeminiInvalidInputError` without calling the provider.
8. IF `temperature` is outside 0.0 to 2.0, or `max_output_tokens` is outside 1 to 65,536, THEN THE service SHALL raise `GeminiInvalidInputError`.
9. IF the response contains no text, only whitespace, or a non-`completed` interaction status, THEN THE service SHALL raise `GeminiResponseError`.
10. THE Interactions-specific code SHALL be isolated inside the service, so that callers depend only on `generate_text` and `TextGenerationResult`.

### Requirement 4: Embedding generation

**User story:** As a feature developer, I want correct `gemini-embedding-2` vectors for queries and documents, so that later retrieval works.

Acceptance criteria:

1. THE `EmbeddingService` SHALL expose `embed_query(text)` and `embed_document(text, *, title=None)`, each producing one embedding for one input text.
2. FOR queries, THE service SHALL embed the text `task: search result | query: {content}`.
3. FOR documents with a title, THE service SHALL embed `title: {title} | text: {content}`. FOR documents with a missing or blank title, THE service SHALL embed `title: none | text: {content}`.
4. THE service SHALL NOT pass `task_type` to `embed_content`. Titles SHALL NOT be passed through the `title` config field either, because the title is part of the text.
5. THE service SHALL send exactly one input per request, wrapped as a single `Content` object, and SHALL NOT expose any list-input method in this phase. This avoids the aggregation behavior of `gemini-embedding-2` for multiple parts.
6. THE service SHALL verify that the response contains exactly one embedding, and raise `GeminiResponseError` otherwise.
7. THE service SHALL return an `EmbeddingResult` with `values: list[float]`, `dimensions` equal to the returned length, and the model used.
8. THE service SHALL NOT assume a fixed dimension. IF `GEMINI_EMBEDDING_DIMENSIONS` is set, THE service SHALL request that `output_dimensionality` and SHALL raise `GeminiResponseError` when the returned length differs. WHEN it is unset, THE service SHALL accept whatever length the provider returns.
9. IF the input is empty, whitespace-only or longer than the documented maximum, THEN THE service SHALL raise `GeminiInvalidInputError` without calling the provider.
10. IF the returned vector is empty, contains non-numeric values, or contains NaN or infinity, THEN THE service SHALL raise `GeminiResponseError`.

### Requirement 5: Error handling

**User story:** As an API consumer, I want clear, safe error responses, so that I know what happened without seeing provider internals.

Acceptance criteria:

1. THE Gemini layer SHALL convert every provider error into one of these types, all subclasses of `GeminiError`: `GeminiNotConfiguredError`, `GeminiInvalidInputError`, `GeminiAuthError`, `GeminiModelNotFoundError`, `GeminiRateLimitError`, `GeminiQuotaExceededError`, `GeminiTimeoutError`, `GeminiConnectionError`, `GeminiServerError`, `GeminiResponseError`, `GeminiProviderError`.
2. THE layer SHALL classify both SDK error families (the `google.genai.errors.APIError` family used by `embed_content`, and the Interactions error family) and common transport exceptions through one function.
3. Each error type SHALL carry a stable machine code, an HTTP status, and a fixed public message written by this project.
4. THE HTTP mapping SHALL be: not configured 503, invalid input 400, provider auth failure 502, model not found 503, rate limit 429, quota exhausted 429, timeout 504, connection failure 502, provider server error 502, bad response 502, other provider error 502.
5. A server-side credential failure SHALL NOT be reported as HTTP 401, because the existing frontend treats 401 as "please sign in".
6. A registered exception handler for `GeminiError` SHALL return JSON `{"detail": "<public message>", "code": "<machine code>"}`. The `detail` value SHALL be a string so that `apiFetch` in `frontend/lib/api.ts` displays it unchanged.
7. Public messages and logs SHALL NOT contain the API key, the provider's raw message or body, request URLs, prompts, or response text.
8. WHEN a 429 response includes a retry delay, THE handler SHOULD return it in a `Retry-After` header.

### Requirement 6: Retries

**User story:** As an operator, I want transient failures retried safely, so that brief provider problems do not surface as errors.

Acceptance criteria:

1. THE layer SHALL retry only these errors: rate limit, timeout, connection failure and provider server error.
2. THE layer SHALL NOT retry: not configured, invalid input, auth failure, model not found, quota exhausted, bad response, other provider errors.
3. THE number of retries SHALL be at most `GEMINI_MAX_RETRIES`, so total attempts are `1 + GEMINI_MAX_RETRIES`.
4. THE delay between attempts SHALL grow exponentially with jitter, starting at `GEMINI_RETRY_INITIAL_DELAY_SECONDS` and capped at `GEMINI_RETRY_MAX_DELAY_SECONDS`.
5. WHEN all attempts fail, THE layer SHALL raise the error from the final attempt, not a generic wrapper.
6. THE retry wrapper SHALL be shared by the text and embedding services.
7. WHEN `GEMINI_MAX_RETRIES` is 0, THE layer SHALL make a single attempt.

### Requirement 7: Security and logging

Acceptance criteria:

1. THE Gemini layer SHALL log through Python's standard `logging` module under the logger name `app.gemini`.
2. A log entry for a provider call SHALL contain only: operation name, model, attempt number, outcome or error code, HTTP status when known, and elapsed milliseconds.
3. THE layer SHALL NOT log prompts, system instructions, embedding input, response text, vectors, the API key, or any environment variable value.
4. THE `Settings` representation (`repr`) SHALL NOT reveal the API key.
5. THE implementation SHALL NOT read, print, copy or commit any real `.env` or `.env.local` file. Only `backend/.env.example` is edited, with placeholders.

### Requirement 8: Documentation

Acceptance criteria:

1. `backend/.env.example` SHALL list every new `GEMINI_*` variable with a placeholder or default, and no real value.
2. A new document `backend/docs/gemini-setup.md` SHALL explain: how to get an API key from Google AI Studio, how to set it in `backend/.env`, how to install the SDK, how to change the text and embedding models, how to run the connectivity test, and the privacy note about `store`.
3. THE document SHALL state the Python requirement (3.11 or later) and that the project venv uses 3.12.

### Requirement 9: Connectivity test

Acceptance criteria:

1. A script `backend/scripts/gemini_check.py` SHALL, when run by a developer, make one small text call and one small embedding call using the real configuration, and print the model names, the output length, and the vector dimension.
2. THE script SHALL NOT print the key or any environment value, and SHALL print at most a 40-character preview of the generated text.
3. WHEN the app is not configured, THE script SHALL exit with a non-zero status and a message that names the missing setting.
4. THE script SHALL NOT be imported or run by the application or by the test suite.

### Requirement 10: Dependencies

Acceptance criteria:

1. `google-genai` SHALL be added to `backend/requirements.txt` at a pinned version, consistent with the file's existing `==` pinning style.
2. THE pinned version SHALL be one that supports the Interactions API (2.3.0 or later) and Python 3.12.
3. THE dependency change SHALL keep the existing file encoding and SHALL NOT discard the uncommitted edits already in that file.
4. AFTER the change, `pip check` in the project venv SHALL report no broken requirements introduced by this phase.

---

## B. Non-functional requirements

1. **Compatibility:** Python 3.12 (venv), FastAPI 0.141, Pydantic 2.13, pydantic-settings 2.15, pytest 9 with pytest-asyncio 1.4. The system `python3` (3.9.6) is not supported by the SDK and is out of scope.
2. **Non-blocking:** no synchronous network call on the event loop.
3. **Latency bound:** worst-case time for one call is `(1 + retries) x timeout + backoff`. With defaults (60 s, 2 retries, delays 1 s and 2 s) that is about 183 s. This is documented so later phases can tune it.
4. **Isolation:** nothing outside `backend/app/services/gemini/` imports `google.genai`, except the connectivity script.
5. **Swappability:** replacing the provider SDK or the Interactions API with `generateContent` changes only `text.py` and `embeddings.py`.
6. **Backward compatibility:** no change to existing routes, collections, response shapes, cookies or CORS.
7. **Testability:** the services take their client and settings as constructor arguments, so tests need no network and no real key.
8. **Maintainability:** no new abstraction layers beyond the files listed in design.md. New runtime dependencies are limited to `google-genai` and what pip resolves for it.
9. **Cost safety:** the layer logs token usage when the provider reports it, so later phases can add budgets. No quota enforcement in this phase.

---

## Out of scope for this phase

Semantic search APIs, vector database or Atlas Vector Search, MongoDB indexes, indexing of notes or tasks, RAG, conversations, note and task intelligence, quiz generation, any frontend change, any database schema change, streaming responses, structured-output helpers, function calling, usage-quota enforcement, per-user rate limiting.

---

## L. Acceptance criteria (phase level)

The phase is complete when all of the following hold:

1. With no `GEMINI_API_KEY` set, the app starts, `GET /api/health` returns 200 (with a reachable database), and the existing notes, tasks, events, preferences, documents and auth endpoints behave as before.
2. With no key, calling `generate_text`, `embed_query` or `embed_document` raises `GeminiNotConfiguredError`, and the handler turns it into HTTP 503 with code `ai_not_configured`.
3. `Settings` exposes all ten `GEMINI_*` fields with the defaults in Requirement 1, and the two model IDs are overridable from the environment.
4. `generate_text` with a mocked SDK returns the mocked text and sends the expected `model`, `input`, `system_instruction`, `generation_config` and `store=false`.
5. For a Gemini 4 model, `temperature` is not sent. For an older model, it is sent.
6. `embed_query("x")` sends exactly `task: search result | query: x`. `embed_document("c", title="T")` sends `title: T | text: c`. `embed_document("c")` sends `title: none | text: c`. No `task_type` is sent.
7. A mocked embedding response with 0, 2 or malformed vectors raises `GeminiResponseError`. A response with a vector of any length is returned with `dimensions` equal to that length.
8. Mocked 401, 403, `API key not valid` 400, 404, 429 (rate limit), 429 (daily quota), timeout, connection failure, 500 and 503 errors map to the types and HTTP statuses in Requirement 5.4.
9. Retryable errors are retried up to the configured limit, with backoff, and non-retryable errors are raised after one attempt.
10. No log record or error response produced in tests contains the test API key string.
11. The test suite passes with no network access and no real key, and with the real `backend/.env` absent or present.
12. `pip check` reports nothing new, and `google-genai` is pinned in `requirements.txt`.
13. `backend/.env.example` and `backend/docs/gemini-setup.md` are updated, and `git diff` shows no real secret.
14. `git status` shows no changes to the frontend, to any existing router, or to any database code.
