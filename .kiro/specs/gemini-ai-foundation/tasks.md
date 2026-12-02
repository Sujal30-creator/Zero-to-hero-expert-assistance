# Tasks: Phase 1, Gemini AI Foundation

Status: **IMPLEMENTED, except task 8.3 (live API check, needs your key) and the UI part of 7.3.**

Conventions for every task:

- Work only in the files named by the task. Do not touch the frontend, existing routers, schemas or `app/db/*`.
- Never open, print or copy `backend/.env` or `backend/.env.local`.
- Tests must pass with no network and no real key. Run them with `cd backend && .venv/bin/python -m pytest -q`.
- Requirement numbers refer to `requirements.md`, design sections refer to `design.md`.

## K. Implementation task breakdown

- [x] 1. Test harness and dependencies
  - [x] 1.1 Add `backend/pytest.ini` (`asyncio_mode = auto`, `testpaths = tests`) and `backend/tests/__init__.py`
    - _Requirements: 9 (testing), non-functional 7_
  - [x] 1.2 Add `backend/tests/conftest.py`
    - Set dummy `MONGODB_URI` and `JWT_SECRET_KEY` before importing `app`
    - Remove any `GEMINI_*` environment variables
    - Provide `make_settings(**overrides)` using `Settings(_env_file=None, ...)` and the test key `test-key-DO-NOT-LEAK`
    - Autouse fixture that makes `google.genai.Client` raise if constructed for real
    - Provide fake `interactions.create` and `embed_content` callables that record kwargs and return or raise scripted outcomes, and an instant-sleep patch that records requested delays
    - _Requirements: 7.5, acceptance 11_
  - [x] 1.3 Add `google-genai==3.6.1` to `backend/requirements.txt`, raise the `google-auth` pin to the resolved version, and re-pin `idna` to the resolved version
    - Preserve the file's UTF-16 encoding and CRLF endings and keep the existing uncommitted edits
    - Install into the project venv, then run `pip check` and confirm no new conflicts (watch other `google-*` packages and `firebase_admin`)
    - Report the resolved transitive versions
    - If `pip check` shows a conflict I cannot resolve with a pin change, stop and ask
    - _Requirements: 10_

- [x] 2. Configuration
  - [x] 2.1 Write `backend/tests/test_gemini_config.py` first: defaults, env overrides for both model IDs, blank key becomes `None`, missing key allowed, range failures, no key in `repr` or error text
    - _Requirements: 1.1 to 1.7_
  - [x] 2.2 Add the ten `GEMINI_*` fields, validators and the `gemini_configured` property to `backend/app/core/config.py`
    - _Requirements: 1.1 to 1.6_
  - [x] 2.3 Add the placeholders to `backend/.env.example`, keeping its existing content
    - Use empty `GEMINI_API_KEY=` and the documented defaults only
    - _Requirements: 8.1_

- [x] 3. Error taxonomy and classification
  - [x] 3.1 Write `backend/tests/test_gemini_errors.py` first: table-driven cases for every row in design section I, using real `google.genai.errors.APIError` and `ClientError` instances plus fake Interactions-style exceptions (attribute `status_code`, class names `APITimeoutError` and `APIConnectionError`)
    - Include the 400 "API key not valid" case, 429 per-minute versus per-day, `TimeoutError`, `asyncio.TimeoutError`, `OSError`, and an unknown exception
    - _Requirements: 5.1 to 5.4_
  - [x] 3.2 Implement `backend/app/services/gemini/errors.py` (`GeminiError` and subclasses with `code`, `http_status`, `public_message`, `retryable`, `provider_status`, `retry_after`; `classify_exception`)
    - No framework imports in this file
    - Public messages are fixed strings and never include provider text
    - _Requirements: 5.1 to 5.4, 5.7_

- [x] 4. Client provider and retry
  - [x] 4.1 Write `backend/tests/test_gemini_client.py` first: not configured, lazy single creation, reuse, explicit key, timeout in milliseconds, SDK retries disabled (`attempts=1`), `aclose()` behavior
    - _Requirements: 2.1 to 2.5_
  - [x] 4.2 Implement `backend/app/services/gemini/client.py` (`GeminiClientProvider`)
    - _Requirements: 2.1 to 2.5, 2.7_
  - [x] 4.3 Write `backend/tests/test_gemini_retry.py` first: success after transient failures, delay growth and cap, retry limit, zero retries, non-retryable errors raised after one attempt, `Retry-After` handling, final error type preserved
    - _Requirements: 6.1 to 6.7_
  - [x] 4.4 Implement `backend/app/services/gemini/retry.py` (`call_with_retry`) with the `app.gemini` logging helper and key redaction
    - Log only the fields listed in requirement 7.2
    - _Requirements: 6, 7.1 to 7.3_

- [x] 5. Text generation
  - [x] 5.1 Write `backend/tests/test_gemini_text.py` first: success mapping, request arguments (including `store=False` and `GEMINI_STORE_INTERACTIONS=true`), default and overridden model, default token limit, usage mapping, sampling rule for `gemini-4-hydrogen`, `gemini-3.6-flash`, `gemini-2.5-flash-lite` and an unrecognized name, input validation, empty and non-completed responses, missing key
    - _Requirements: 3.1 to 3.10_
  - [x] 5.2 Implement `backend/app/services/gemini/text.py` (`TextGenerationService`, `TextGenerationResult`, `TokenUsage`)
    - Provider-specific code stays inside this file
    - _Requirements: 3_

- [x] 6. Embedding generation
  - [x] 6.1 Write `backend/tests/test_gemini_embeddings.py` first: exact query and document formats (with title, without title, blank title, title with newline), no `task_type`, one `Content` with one part, exactly-one-embedding check, vector validation cases, dimension handling with and without `GEMINI_EMBEDDING_DIMENSIONS`, input validation, missing key
    - _Requirements: 4.1 to 4.10_
  - [x] 6.2 Implement `backend/app/services/gemini/embeddings.py` (`EmbeddingService`, `EmbeddingResult`)
    - _Requirements: 4_

- [x] 7. Application wiring
  - [x] 7.1 Write `backend/tests/test_gemini_handlers.py` first, using a small test-only FastAPI app: each `GeminiError` type returns its mapped status, `detail` is a string, `code` is present, `Retry-After` for 429 when known, and no provider text or key in the body
    - _Requirements: 5.4 to 5.8_
  - [x] 7.2 Implement `backend/app/services/gemini/handlers.py` and `backend/app/services/gemini/__init__.py`
    - Register the handler and close the provider in `lifespan` in `backend/app/main.py`
    - Add `get_text_service` and `get_embedding_service` to `backend/app/dependencies.py` without changing `get_current_user`
    - _Requirements: 2.4, 2.6, 5.6_
  - [ ] 7.3 Manual regression check with no Gemini key: start the app, call `GET /api/health`, then sign in and load notes and tasks in the existing UI
    - Requires your MongoDB, so I will ask you to confirm or run it with your approval
    - _Requirements: 1.5, acceptance 1_

- [x] 8. Documentation and connectivity script
  - [x] 8.1 Write `backend/docs/gemini-setup.md`
    - Cover: getting a key in Google AI Studio, configuring `backend/.env`, installing dependencies on Python 3.12, changing the model IDs, running the connectivity script, the `store` privacy note and the error-code table
    - _Requirements: 8.2, 8.3_
  - [x] 8.2 Implement `backend/scripts/__init__.py` and `backend/scripts/gemini_check.py`
    - Run with `python -m scripts.gemini_check` from `backend/`
    - Exit 2 when not configured, 1 on `GeminiError`, 0 on success
    - Print no secrets and at most a 40-character preview
    - _Requirements: 9.1 to 9.4_
  - [ ] 8.3 Live connectivity check with your real key
    - You run `python -m scripts.gemini_check` yourself, or approve me running it, since it uses your key and makes paid or quota-limited calls
    - Record the real 400 and 429 payload shapes if any appear, and adjust the classifier if they differ from the heuristics
    - _Requirements: 9, risk table in design_

- [x] 9. Final verification
  - [x] 9.1 Run the full test suite and `pip check`
    - _Requirements: acceptance 11, 12_
  - [x] 9.2 Review `git diff` and `git status` for the phase
    - Confirm no secret, no change to the frontend, existing routers or database code, and `google.genai` imported only where the design allows
    - Run `grep` for the literal strings `gemini-4-hydrogen` and `gemini-embedding-2` and confirm they appear only in `config.py`, `.env.example`, tests and docs
    - _Requirements: 1.3, 7.5, acceptance 13, 14_
  - [x] 9.3 Report results, remaining risks and anything deferred, then stop
    - Do not begin Phase 2 work

## Suggested order and dependencies

`1 -> 2 -> 3 -> 4 -> 5 and 6 (independent of each other) -> 7 -> 8 -> 9`

Tasks 3, 4, 5 and 6 each follow test-first order inside the task. Task 1.3 is the only step that changes the environment, and it is first so the SDK imports resolve for everything after it. Tasks 7.3 and 8.3 need your database or your key and cannot be run by the test suite.

## Implementation notes

- `[~]` means partly done. `[ ]` means not done.
- **7.3 (partly done):** the backend was started with `GEMINI_API_KEY` forced empty. `GET /api/health` returned 200 with the database connected, `GET /api/notes` returned 401 without a cookie, a bad login returned 401, and the OpenAPI path set was identical to before. Signing in and loading notes and tasks in the UI was not done.
- **8.3 (not done):** no real Gemini call has been made by anyone. The mocked tests do not prove connectivity. Run `python -m scripts.gemini_check` yourself.
- **Task order:** 1.3 (install the SDK) ran before 1.2 because the shared test fixtures import `google.genai`.
- **Daily-quota detection:** design section I listed `billing` as a marker. It was left out, because Google's generic 429 text ("check your plan and billing details") also appears for per-minute limits. Only day markers (`PerDay`, `per day`, `daily`) without a minute marker count as quota exhaustion.
- **Lazy SDK import in `embeddings.py`:** `google.genai.types` is imported inside the method, so importing the app never loads the SDK.
- **Lint and format (task 9.1):** no linter or formatter is configured in the repo and none is installed, so none was run. Python compilation, an unused-import scan, the full test suite and `pip check` were run instead.
