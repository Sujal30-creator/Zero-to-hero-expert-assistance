# Design: Phase 1, Gemini AI Foundation

Status: **DRAFT, awaiting approval.**

## Decisions that need your confirmation

These choices go beyond, or interpret, your brief. Each has a default that this design follows.

| # | Decision | Default in this design | Why |
|---|---|---|---|
| D1 | `temperature` is accepted but not sent to Gemini 3.6+ and Gemini 4 models | Omit it for those models | Google's text-generation docs say these models ignore `temperature`, `top_p`, `top_k` and return deprecation warning headers. Sending it adds warnings and has no effect. |
| D2 | `store=false` on every interaction | Configurable via `GEMINI_STORE_INTERACTIONS`, default false | The Interactions API stores requests by default (55 days paid, 1 day free). Users' notes and tasks will flow through this layer. Phase 1 uses stateless calls, so nothing needs the stored state. |
| D3 | We own retries, the SDK's retries are turned off | `HttpRetryOptions(attempts=1)` plus `tenacity` | One policy for both SDK error families, easy to test with fakes, no double retrying. `tenacity` 9.1.4 is already installed and the SDK requires `tenacity<9.2`. |
| D4 | Dependency changes | Pin `google-genai==3.6.1`, raise `google-auth` pin | A pip dry run shows the resolver wants `google-auth>=2.56.0` (installed 2.49.1), plus new `httpx2`, `httpcore2`, `truststore`, and `idna` 3.20. See section E. |
| D5 | Connectivity test is a CLI script, not an HTTP route | `backend/scripts/gemini_check.py` | An HTTP route that calls a paid API is a cost and abuse surface. A script needs no new public surface. |
| D6 | Package location | `backend/app/services/gemini/` | The repo already has `app/services/` (`auth_service.py`). My Phase 0 note suggested `app/ai/`, but following the existing layout is the better fit. |
| D7 | Optional `GEMINI_EMBEDDING_DIMENSIONS` | Unset by default (provider default, 3072) | Lets Phase 2 fix the vector size before creating any index. Not setting it keeps the "no hardcoded dimension" requirement. |
| D8 | `thinking_level` | Not added in this phase | Gemini 4 may spend part of `max_output_tokens` on thinking. If that yields empty text, the service raises `GeminiResponseError`. If you want a `thinking_level` option now, it is a one-parameter addition (valid values in the SDK: minimal, low, medium, high, xhigh). |

---

## C. Proposed backend architecture

```
FastAPI app (backend/app/main.py)
  lifespan: connect_to_mongo() ... yield ... close client ... close_mongo_connection()
  exception handler: GeminiError -> JSON {detail, code}

Route handler (future phases)
  Depends(get_text_service) / Depends(get_embedding_service)   [app/dependencies.py]
        |
        v
  TextGenerationService          EmbeddingService
  (text.py)                      (embeddings.py)
        \                         /
         v                       v
        call_with_retry(...)  (retry.py: tenacity, classify errors)
                  |
                  v
        GeminiClientProvider (client.py): one lazy google.genai.Client
                  |
                  v
        google-genai SDK  ->  Gemini API
```

Layers and responsibilities:

| Concern | File | Responsibility |
|---|---|---|
| Configuration | `app/core/config.py` | Typed `GEMINI_*` settings and validation |
| Client initialization | `app/services/gemini/client.py` | Lazy single `genai.Client`, `is_configured`, `aclose()` |
| Error taxonomy and classification | `app/services/gemini/errors.py` | `GeminiError` types, `classify_exception()` |
| Retry | `app/services/gemini/retry.py` | `call_with_retry()` using `tenacity` |
| Text generation | `app/services/gemini/text.py` | Validation, Interactions call, response checks |
| Embedding generation | `app/services/gemini/embeddings.py` | Prompt formatting, `embed_content` call, vector checks |
| HTTP error handling | `app/services/gemini/handlers.py` | FastAPI handler that maps `GeminiError` to JSON |
| DI providers | `app/dependencies.py` | `get_text_service`, `get_embedding_service` |

The package `__init__.py` re-exports the public names, so callers write `from app.services.gemini import TextGenerationService, GeminiError`.

Rules:

- Only `client.py`, `text.py`, `embeddings.py`, `errors.py` and `scripts/gemini_check.py` import `google.genai`.
- The services receive a `GeminiClientProvider` and `Settings` in their constructors. They never import the global `settings`. This keeps tests independent of any real `.env`.
- Nothing in this package touches MongoDB.

### Request flow for a future AI route

1. `get_current_user` authenticates the cookie (unchanged).
2. The route calls `await text_service.generate_text(...)`.
3. The service validates input, builds the SDK arguments, and calls `call_with_retry(operation_name, fn)`.
4. `fn` obtains the shared client from the provider. If there is no key, it raises `GeminiNotConfiguredError` and no retry happens.
5. On provider exceptions, `call_with_retry` classifies them, retries the transient ones, and re-raises a `GeminiError`.
6. The registered handler converts an uncaught `GeminiError` to JSON with the mapped status.

---

## D. Files to add or modify

### New files

| Path | Purpose |
|---|---|
| `backend/app/services/gemini/__init__.py` | Public exports |
| `backend/app/services/gemini/client.py` | `GeminiClientProvider` |
| `backend/app/services/gemini/errors.py` | Error types and `classify_exception` |
| `backend/app/services/gemini/retry.py` | `call_with_retry` |
| `backend/app/services/gemini/text.py` | `TextGenerationService`, `TextGenerationResult`, `TokenUsage` |
| `backend/app/services/gemini/embeddings.py` | `EmbeddingService`, `EmbeddingResult` |
| `backend/app/services/gemini/handlers.py` | `register_gemini_exception_handlers(app)` |
| `backend/scripts/__init__.py`, `backend/scripts/gemini_check.py` | Connectivity test (D5) |
| `backend/docs/gemini-setup.md` | Setup and usage documentation |
| `backend/pytest.ini` | `asyncio_mode = auto`, `testpaths = tests` |
| `backend/tests/__init__.py`, `conftest.py` | Test setup and fakes |
| `backend/tests/test_gemini_config.py` | Settings tests |
| `backend/tests/test_gemini_client.py` | Client provider tests |
| `backend/tests/test_gemini_text.py` | Text service tests |
| `backend/tests/test_gemini_embeddings.py` | Embedding service tests |
| `backend/tests/test_gemini_errors.py` | Classification tests |
| `backend/tests/test_gemini_retry.py` | Retry and backoff tests |
| `backend/tests/test_gemini_handlers.py` | HTTP mapping tests |

### Modified files

| Path | Change |
|---|---|
| `backend/app/core/config.py` | Add `GEMINI_*` fields and validators |
| `backend/app/main.py` | Close the Gemini client in `lifespan`, register the exception handler |
| `backend/app/dependencies.py` | Add the two service providers (existing `get_current_user` untouched) |
| `backend/.env.example` | Add placeholders (file currently has no trailing newline and an uncommitted edit, both preserved) |
| `backend/requirements.txt` | Add `google-genai`, raise `google-auth` pin. File is UTF-16 with CRLF and has uncommitted changes. |

Not touched: every router, every schema, `app/db/*`, the whole `frontend/` directory.

---

## E. Dependencies

Verified with `pip download` (to `/tmp`, nothing installed) and `pip install --dry-run` in the project venv (Python 3.12.16).

| Package | Current | Change | Note |
|---|---|---|---|
| `google-genai` | not installed | add `==3.6.1` (latest; Interactions needs 2.3.0 or later) | Requires Python >= 3.11 |
| `google-auth` | 2.49.1 (pinned) | pin to `2.63.1` | `google-genai` 3.6.1 requires `>=2.56.0` |
| `httpx2`, `httpcore2` | not installed | transitive, 2.17.0 | SDK's HTTP stack. Separate from the project's `httpx` 0.28.1, which stays. |
| `truststore` | not installed | transitive, 0.10.5 | |
| `idna` | pinned in file | resolver picks 3.20 | Will be re-pinned to the resolved version |
| `tenacity` 9.1.4, `anyio` 4.12.1, `pydantic` 2.13.5, `websockets` 16.0, `requests` 2.32.4 | installed | none | Already within the SDK's ranges |
| `pytest` 9.1.1, `pytest-asyncio` 1.4.0 | installed | none | Already in the file |

Open items to verify when implementing (task 1.3):

- `pip check` after installation, since other Google packages are pinned (for example `google-api-core`, `firebase_admin`) and might constrain `google-auth`.
- `google-generativeai` 0.8.6 stays installed, unused. Removing it is a separate cleanup I will not do without approval.
- The existing `requirements.txt` is a Windows `pip freeze` (UTF-16, `pywin32`), so a fresh macOS install from it fails regardless of this phase. I will not fix that here, only keep my edit encoding-compatible.

---

## F. Configuration design

Added to `Settings` in `backend/app/core/config.py` (existing fields unchanged):

```python
from pydantic import SecretStr, field_validator

GEMINI_API_KEY: SecretStr | None = None
GEMINI_TEXT_MODEL: str = "gemini-4-hydrogen"
GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
GEMINI_TIMEOUT_SECONDS: float = 60.0              # 0 < x <= 600
GEMINI_MAX_RETRIES: int = 2                       # 0..6
GEMINI_RETRY_INITIAL_DELAY_SECONDS: float = 1.0   # > 0
GEMINI_RETRY_MAX_DELAY_SECONDS: float = 20.0      # >= initial delay
GEMINI_STORE_INTERACTIONS: bool = False
GEMINI_DEFAULT_MAX_OUTPUT_TOKENS: int = 1024      # 1..65536
GEMINI_EMBEDDING_DIMENSIONS: int | None = None    # 128..3072 when set
```

Behavior:

- A `field_validator("GEMINI_API_KEY", mode="before")` converts empty or whitespace-only strings to `None`. This matters because `.env.example` ships `GEMINI_API_KEY=` blank.
- Blank `GEMINI_EMBEDDING_DIMENSIONS=` is also treated as unset.
- Range checks use `Field(gt=..., le=...)`. Pydantic error messages for a bad numeric field include the field name and the offending number. That is acceptable because those fields are not secrets. The key field is a `SecretStr` and a bad key value is never echoed.
- A helper property `gemini_configured` returns `True` when the key is non-empty.
- `Settings` already reads `.env` then `.env.local` relative to the working directory. Tests build `Settings(_env_file=None, ...)` so a real `.env` is never read.

`backend/.env.example` additions (placeholders only):

```
GEMINI_API_KEY=
GEMINI_TEXT_MODEL=gemini-4-hydrogen
GEMINI_EMBEDDING_MODEL=gemini-embedding-2
GEMINI_TIMEOUT_SECONDS=60
GEMINI_MAX_RETRIES=2
GEMINI_RETRY_INITIAL_DELAY_SECONDS=1
GEMINI_RETRY_MAX_DELAY_SECONDS=20
GEMINI_STORE_INTERACTIONS=false
GEMINI_DEFAULT_MAX_OUTPUT_TOKENS=1024
GEMINI_EMBEDDING_DIMENSIONS=
```

One existing behavior to be aware of: `pydantic-settings` rejects unknown keys found in a dotenv file by default. Adding the fields above means `GEMINI_*` keys in your `.env` are now accepted rather than causing a validation error.

### Client provider (`client.py`)

```python
class GeminiClientProvider:
    def __init__(self, settings: Settings): ...
    @property
    def is_configured(self) -> bool
    def get_client(self) -> "genai.Client":   # raises GeminiNotConfiguredError
    async def aclose(self) -> None
```

- `get_client()` creates the client on first call:
  `genai.Client(api_key=<secret value>, http_options=types.HttpOptions(timeout=<seconds x 1000>, retry_options=types.HttpRetryOptions(attempts=1)))`.
  `HttpOptions.timeout` is in **milliseconds** (verified in the SDK), so seconds are converted.
- The key is passed explicitly because `pydantic-settings` reads `.env` without exporting it to `os.environ`, and the SDK would otherwise look only at the environment.
- `aclose()` awaits `client.aio.aclose()` when a client exists and then drops the reference.
- A module-level provider instance, built from the global `settings`, is created in `app/dependencies.py`. Tests construct their own.

---

## G. Text-generation interface

```python
@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    total_tokens: int | None

@dataclass(frozen=True)
class TextGenerationResult:
    text: str
    model: str
    status: str                  # interaction status, "completed" on success
    usage: TokenUsage | None
    interaction_id: str | None   # for debugging only, never used to chain

class TextGenerationService:
    def __init__(self, provider: GeminiClientProvider, settings: Settings): ...

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        model: str | None = None,
    ) -> TextGenerationResult: ...
```

Provider call (verified against `google-genai` 3.6.1: `client.aio.interactions.create` accepts `model`, `input`, `system_instruction`, `generation_config`, `store`, per-call `timeout`):

```python
interaction = await client.aio.interactions.create(
    model=model or settings.GEMINI_TEXT_MODEL,
    input=prompt,
    system_instruction=system_instruction,          # only when given
    generation_config={"max_output_tokens": n, "temperature": t},  # temperature only when allowed
    store=settings.GEMINI_STORE_INTERACTIONS,
)
```

Rules:

- **Validation (before any call):** prompt non-blank and at most 200,000 characters, system instruction at most 50,000 characters, temperature 0.0 to 2.0, `max_output_tokens` 1 to 65,536. Violations raise `GeminiInvalidInputError`. These limits are named constants in `text.py`. They are guards, not provider limits, and the provider stays the source of truth.
- **Sampling rule (D1):** `_model_accepts_sampling(model)` parses `gemini-<major>[.<minor>]`. It returns False for 3.6 and later, including 4. Unrecognized names return True (send it, let the provider decide).
- **Response extraction:** use `interaction.output_text`. The docs state it joins consecutive trailing text blocks and excludes thoughts and tool calls. Check `interaction.status == "completed"` (other statuses seen in the SDK: `failed`, `incomplete`, `cancelled`, `budget_exceeded`, and others). Anything else, or empty or whitespace-only text, raises `GeminiResponseError`.
- **Usage:** read `interaction.usage` fields `total_input_tokens`, `total_output_tokens`, `total_thought_tokens`, `total_tokens` when present. Missing usage gives `None`, never an error.
- **Swappability:** only this file knows about Interactions. Callers see `generate_text` and `TextGenerationResult`.

---

## H. Embedding-generation interface

```python
@dataclass(frozen=True)
class EmbeddingResult:
    values: list[float]
    dimensions: int
    model: str

class EmbeddingService:
    def __init__(self, provider: GeminiClientProvider, settings: Settings): ...

    async def embed_query(self, text: str) -> EmbeddingResult: ...
    async def embed_document(self, text: str, *, title: str | None = None) -> EmbeddingResult: ...
```

Formatting (per Google's `gemini-embedding-2` documentation):

```python
def format_query(text):            return f"task: search result | query: {text}"
def format_document(text, title):  return f"title: {title or 'none'} | text: {text}"
```

- A title is stripped and its line breaks collapsed to spaces. A blank title becomes `none`. The text itself is not altered, only checked for emptiness.
- Provider call:

```python
result = await client.aio.models.embed_content(
    model=model,
    contents=[types.Content(parts=[types.Part.from_text(text=formatted)])],
    config=types.EmbedContentConfig(output_dimensionality=dims) if dims else None,
)
```

- No `task_type`, and no `title` config field.
- **Input-to-vector mapping:** per the docs, multiple parts in `contents` aggregate into one embedding, while one `Content` object per input yields one embedding each. This phase sends one `Content` with one part and requires `len(result.embeddings) == 1`. There is no list-input method now. A future batch method must send one `Content` per text and assert the counts match before pairing vectors with inputs.
- **Vector validation:** `embeddings[0].values` must be a non-empty list of finite numbers. Values are converted to `float`. If `GEMINI_EMBEDDING_DIMENSIONS` is set, the length must equal it.
- **Length guard:** formatted input over 24,000 characters raises `GeminiInvalidInputError` rather than being truncated silently. This is a conservative stand-in for the provider's 8,192-token limit, since no tokenizer is installed. The current notes limit (10,000 characters) is within it. If the provider still rejects an input as too long, that surfaces as `GeminiInvalidInputError` via classification.
- **Normalization:** the docs say default 3072-dimension vectors are normalized, and truncated dimensions are auto-normalized by `gemini-embedding-2`. The service does not renormalize.

---

## I. Error-handling strategy

### Taxonomy (`errors.py`, framework-free)

| Class | Code | HTTP | Retry | Public message |
|---|---|---|---|---|
| `GeminiNotConfiguredError` | `ai_not_configured` | 503 | no | AI features are not configured on the server. |
| `GeminiInvalidInputError` | `ai_invalid_input` | 400 | no | The AI request was invalid. |
| `GeminiAuthError` | `ai_provider_auth_failed` | 502 | no | The AI provider rejected the server credentials. |
| `GeminiModelNotFoundError` | `ai_model_unavailable` | 503 | no | The configured AI model is not available. |
| `GeminiRateLimitError` | `ai_rate_limited` | 429 | yes | The AI service is busy. Please retry shortly. |
| `GeminiQuotaExceededError` | `ai_quota_exceeded` | 429 | no | The AI usage quota has been reached. |
| `GeminiTimeoutError` | `ai_timeout` | 504 | yes | The AI service took too long to respond. |
| `GeminiConnectionError` | `ai_unreachable` | 502 | yes | The AI service could not be reached. |
| `GeminiServerError` | `ai_provider_error` | 502 | yes | The AI service reported an error. |
| `GeminiResponseError` | `ai_bad_response` | 502 | no | The AI service returned an unusable response. |
| `GeminiProviderError` | `ai_provider_error` | 502 | no | The AI request failed. |

All inherit `GeminiError`, which carries `code`, `http_status`, `public_message`, `retryable`, and optional diagnostic fields `provider_status` (int) and `retry_after` (seconds). The diagnostic fields are used for logs and headers only, never put in `detail`.

### Classification (`classify_exception(exc) -> GeminiError`)

The SDK has two separate error hierarchies, which I confirmed by reading 3.6.1:

- `google.genai.errors.APIError` (with `ClientError` 4xx and `ServerError` 5xx), carrying `.code`, `.status`, `.message`. Raised by `embed_content`.
- An Interactions family (`APIStatusError`, `APIConnectionError`, `APITimeoutError`, `AuthenticationError`, `RateLimitError`, and others), carrying `.status_code`, `.body`. Also a generated `GenAiError` with `.status_code`. Raised by `interactions.create`.

Because the Interactions classes live in private modules, the classifier does not import them. It uses duck typing, so it works for all families:

1. If already a `GeminiError`, return it.
2. Timeout: `TimeoutError`, `asyncio.TimeoutError`, or any class in the exception's MRO named like `*Timeout*`.
3. Connection: any MRO class named `APIConnectionError`, `ConnectError`, `TransportError`, or an `OSError`.
4. Otherwise read the status from `status_code` or `code`:
   - 400 whose body or message mentions an invalid API key goes to `GeminiAuthError` (Google APIs often report a bad key as 400 INVALID_ARGUMENT, so this check comes first).
   - 400, 409, 413, 422 go to `GeminiInvalidInputError`.
   - 401, 403 go to `GeminiAuthError`.
   - 404 goes to `GeminiModelNotFoundError`.
   - 408 goes to `GeminiTimeoutError`.
   - 429 goes to `GeminiQuotaExceededError` when the body or message points at a daily or billing quota (for example `PerDay`, `per day`, `billing`) and not a per-minute limit. All other 429 go to `GeminiRateLimitError`.
   - 500 and above go to `GeminiServerError`.
   - any other status goes to `GeminiProviderError`.
5. Unknown exceptions go to `GeminiProviderError` (not retried).

The 400 and 429 rules are heuristics over provider message text, because I cannot see real provider payloads without a live key. They are covered by fixture-based tests and kept in one place so they can be adjusted after the first live run. An unrecognized 429 defaults to the retryable rate-limit type, which is bounded by `GEMINI_MAX_RETRIES`.

### Retry (`retry.py`)

```python
async def call_with_retry(operation: str, model: str, settings: Settings,
                          fn: Callable[[], Awaitable[T]]) -> T
```

- Uses `tenacity.AsyncRetrying` with `stop_after_attempt(1 + settings.GEMINI_MAX_RETRIES)`, `wait_exponential_jitter(initial=..., max=...)`, retry only when the classified error has `retryable=True`, and `reraise=True`.
- Each attempt: `await fn()`. Any exception is passed through `classify_exception`. The classified error is raised so the retry predicate and the final error use one type.
- If the error carries `retry_after`, the wait is `max(backoff, retry_after)` capped at `GEMINI_RETRY_MAX_DELAY_SECONDS`.
- Logs one record per attempt under `app.gemini` (fields listed in requirement 7.2). Waiting uses `asyncio.sleep` through tenacity, so tests can patch the sleep.

### HTTP handler (`handlers.py`)

`register_gemini_exception_handlers(app)` registers `@app.exception_handler(GeminiError)` returning `JSONResponse(status_code=exc.http_status, content={"detail": exc.public_message, "code": exc.code})`, plus `Retry-After` when `exc.retry_after` is set and the status is 429. `main.py` calls it once after creating the app.

### Logging and secrets

- Logger `app.gemini`. The first call per process logs one INFO line: "Gemini configured: true/false", never values.
- Provider message text is never copied to logs or responses. The classifier reads it to decide the type and then discards it.
- A last-line defense in the logging helper replaces any occurrence of the key value with `[REDACTED]` before emitting, so a leaked key in an unexpected message cannot reach logs.

---

## J. Testing strategy

Principles: no network, no real key, no dependency on the developer's `.env`. The SDK is always replaced by a fake, and an autouse fixture makes `google.genai.Client` raise if anything constructs the real one.

Setup:

- `backend/pytest.ini`: `asyncio_mode = auto`, `testpaths = tests`.
- `conftest.py`: sets dummy `MONGODB_URI` and `JWT_SECRET_KEY` in the environment before any `app` import (because `app/core/config.py` builds a global `Settings()` at import), removes any `GEMINI_*` variables, and provides `make_settings(**overrides)` that builds `Settings(_env_file=None, ...)` with the test key `test-key-DO-NOT-LEAK`.
- Fakes: `FakeInteractions.create` and `FakeModels.embed_content` as async callables recording their kwargs and returning or raising scripted outcomes. A `FakeProvider` hands them out.
- Backoff sleeps are patched to be instant, with the requested delays recorded.

Coverage (maps to your list):

| Area | Tests |
|---|---|
| Configuration validation | defaults and overrides for both model IDs; blank key becomes `None`; missing key does not stop `Settings` loading; bad ranges (timeout 0, retries -1, initial delay greater than max) fail and the message does not include the key; `repr(settings)` hides the key; dimensions 64 rejected |
| Client initialization | no key means `is_configured` is False and `get_client()` raises `GeminiNotConfiguredError` without constructing a client; with a key the client is created once and reused across calls; constructed with the explicit key, timeout in milliseconds and `attempts=1`; `aclose()` closes once and is safe when no client was made |
| Text generation success | returns mocked `output_text`; sends model, input, system instruction, `max_output_tokens`, `store=False`; default model from settings and model override; default token limit; usage fields mapped, missing usage gives `None` |
| Sampling rule | temperature omitted for `gemini-4-hydrogen` and `gemini-3.6-flash`, sent for `gemini-2.5-flash-lite`, sent for an unrecognized model name |
| Embedding success | query text is exactly `task: search result | query: ...`; document with title; document with no title and blank title give `title: none`; titles with newlines collapse; `task_type` never in the call; one `Content` with one part; returns floats and `dimensions` equals length for 3072, 768 and odd lengths; `output_dimensionality` sent only when configured; mismatch with configured dimensions fails |
| Malformed responses | text: empty, whitespace, `None`, status `failed` or `incomplete`; embeddings: `None`, empty list, two embeddings, empty values, NaN, infinity, non-numeric |
| Missing API key | all three public methods raise `GeminiNotConfiguredError` and make zero SDK calls; HTTP mapping gives 503 `ai_not_configured` |
| Invalid input | blank, whitespace-only and oversized prompts or embedding text; temperature -0.1 and 2.1; `max_output_tokens` 0 and 65,537; in every case zero SDK calls |
| Authentication errors | real `google.genai.errors.ClientError` with code 401, 403, and a 400 "API key not valid" body, each giving `GeminiAuthError`, one attempt only, HTTP 502 |
| Other classification | 404 gives model-not-found; 429 per-minute gives rate limit; 429 daily gives quota; 500 and 503 give server error; unknown status gives provider error; each with fake Interactions-style errors (`status_code` attribute) and real `errors.APIError` instances |
| Rate limits and transient failures | fail twice then succeed returns the result with 3 calls and 2 recorded backoff delays; delays are non-decreasing up to the cap; exhausting retries re-raises the last error with `1 + retries` calls; `GEMINI_MAX_RETRIES=0` makes one call; quota, auth, invalid input are never retried; `Retry-After` honored and capped |
| Timeout handling | `TimeoutError`, `asyncio.TimeoutError` and an Interactions-style timeout class each give `GeminiTimeoutError`; retried; final error is HTTP 504 |
| Network failures | connection error classes give `GeminiConnectionError`, retried |
| HTTP handler | a test-only FastAPI app with routes that raise each error type; asserts status, JSON `detail` is a string, `code`, `Retry-After`, and that the body never contains the provider's message or the key |
| Secrets | `caplog` over every scenario above contains neither `test-key-DO-NOT-LEAK` nor any prompt text |
| Regression | A test imports `app.main` with no Gemini key and checks that the Gemini shutdown hook is a no-op when no client was created. `GET /api/health` needs MongoDB, so it is covered by a manual check listed in tasks.md (task 7.2), not by the unit suite. |

Commands: `cd backend && .venv/bin/python -m pytest -q`. Optional, if you want them later: `ruff` is not installed and there is no Python lint config today, so I will not introduce one in this phase.

The live connectivity script is a manual check and is never run by `pytest`.

---

## K. Connectivity script and docs (summary)

`backend/scripts/gemini_check.py`, run from `backend/` as `python -m scripts.gemini_check`:

1. Builds the global `Settings` (reads your real `.env`, prints no values).
2. Exits with code 2 and "GEMINI_API_KEY is not set" if not configured.
3. Calls `generate_text("Reply with the single word: ok", max_output_tokens=...)` and prints the model, status, text length, a preview limited to 40 characters, and token usage if present.
4. Calls `embed_query("connectivity test")` and prints the model and vector dimension.
5. On `GeminiError` prints the error code and public message, and exits with code 1.

`backend/docs/gemini-setup.md` covers: getting a key in Google AI Studio, putting it in `backend/.env` (never committing it), installing with `pip install -r requirements.txt` on Python 3.12, changing model IDs, running the script, the `store` privacy note and the table of error codes.

---

## Risks

| Risk | Mitigation |
|---|---|
| The SDK is version 3.x and its Interactions client is generated code with private error classes | Duck-typed classification, tests against real `errors.APIError`, pinned version |
| 400 and 429 message heuristics may not match real payloads | Isolated in one function, fixture-tested, revisit after the first live run |
| Gemini 4 thinking may consume the output budget and return empty text | `GeminiResponseError` with a clear code. `thinking_level` can be added (D8). |
| Worst-case latency of about 183 s on repeated timeouts | Documented. Phase 2 routes can pass lower limits or the setting can be reduced. |
| `google-auth` bump could conflict with other pinned Google packages | `pip check` in task 1.3 before any code depends on it |
| Free-tier retention and data use of user notes | `store=false` default. Google's terms for the free tier are outside this spec and should be reviewed before real user data is sent. |
