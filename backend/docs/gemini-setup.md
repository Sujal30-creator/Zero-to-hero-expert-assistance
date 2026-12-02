# Gemini AI setup (backend)

The backend has a reusable Google Gemini layer in `app/services/gemini/`. It adds no HTTP routes. Later features (semantic search, the AI assistant, note and task intelligence) call it from their own routes.

The Gemini key stays on the server. It is read from `backend/.env`, is never sent to the frontend, and is never logged.

## Requirements

- Python 3.11 or later. The project venv uses Python 3.12. The macOS system `python3` (3.9) cannot install the SDK.
- `google-genai==3.6.1`, pinned in `requirements.txt`. The Interactions API needs 2.3.0 or later.

## 1. Get an API key

1. Open [Google AI Studio, API keys](https://aistudio.google.com/apikey) and sign in.
2. Accept the terms. AI Studio creates a default Google Cloud project, or you can import one.
3. Click **Create API key** and copy it.

Notes from Google's current key documentation:

- New keys created in AI Studio are "auth keys". Unrestricted standard keys are rejected by the Gemini API, so use a key created in AI Studio, or restrict an older key to the Gemini API.
- The free tier has lower rate limits and a daily quota. Heavy testing can return rate-limit or quota errors (see the error table).

## 2. Configure the environment

```bash
cd backend
cp .env.example .env      # skip if you already have a .env
```

Then edit `backend/.env` yourself and set `GEMINI_API_KEY=`. Do not commit `.env`. It is already ignored by `backend/.gitignore`.

| Variable | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | empty | Your key. Empty means AI features are off and the rest of the app works normally. |
| `GEMINI_TEXT_MODEL` | `gemini-4-hydrogen` | Model for text generation (Interactions API) |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-2` | Model for embeddings |
| `GEMINI_TIMEOUT_SECONDS` | `60` | Per-request timeout (0 to 600) |
| `GEMINI_MAX_RETRIES` | `2` | Retries after the first attempt (0 to 6) |
| `GEMINI_RETRY_INITIAL_DELAY_SECONDS` | `1` | First backoff delay |
| `GEMINI_RETRY_MAX_DELAY_SECONDS` | `20` | Backoff cap. Must not be below the initial delay. |
| `GEMINI_STORE_INTERACTIONS` | `false` | See "Privacy" below |
| `GEMINI_DEFAULT_MAX_OUTPUT_TOKENS` | `1024` | Used when a caller gives no limit (1 to 65536) |
| `GEMINI_EMBEDDING_DIMENSIONS` | empty | Optional vector size (128 to 3072). Empty uses the model default, 3072. |

To change models, set `GEMINI_TEXT_MODEL` or `GEMINI_EMBEDDING_MODEL` and restart the backend. Model names are listed at <https://aistudio.google.com/docs/models>. A wrong name returns the error `ai_model_unavailable`.

Choose `GEMINI_EMBEDDING_DIMENSIONS` before you store any vectors. Vectors made with different sizes cannot be compared, and a future vector index will depend on the size.

## 3. Install the SDK

```bash
cd backend
source .venv/bin/activate        # the project venv, Python 3.12
pip install -r requirements.txt
pip check
```

`requirements.txt` is the project's existing Windows-style freeze (UTF-16, includes `pywin32`). If `pip install -r` fails on Windows-only packages on macOS, install just the SDK:

```bash
pip install google-genai==3.6.1
```

## 4. Run the connectivity test

This makes two small real API calls (one text, one embedding) and uses a little of your quota. Run it only when you intend to.

```bash
cd backend
source .venv/bin/activate
python -m scripts.gemini_check
```

Exit codes: `0` success, `1` Gemini returned an error (the error code is printed), `2` not configured. The script never prints your key or any environment value, and prints at most 40 characters of the model's reply.

Example of a healthy result:

```
[text]      model=gemini-4-hydrogen status=completed chars=2 preview='ok'
[embedding] model=gemini-embedding-2 dimensions=3072
Gemini connectivity check passed.
```

## 5. Run the unit tests

The tests use fake SDK responses. They need no key and no network, and they ignore your real `.env`.

```bash
cd backend
.venv/bin/python -m pytest -q
```

## Using the services in code

```python
from fastapi import APIRouter, Depends
from app.dependencies import get_current_user, get_embedding_service, get_text_service

@router.post("/example")
async def example(
    current_user: dict = Depends(get_current_user),
    text=Depends(get_text_service),
    embeddings=Depends(get_embedding_service),
):
    result = await text.generate_text("Summarize: ...", system_instruction="Be brief.")
    query_vector = await embeddings.embed_query("find my notes about FastAPI")
    document_vector = await embeddings.embed_document("note body", title="note title")
```

- `generate_text(prompt, *, system_instruction, temperature, max_output_tokens, model)` returns `TextGenerationResult` (`text`, `model`, `status`, `usage`, `interaction_id`).
- `embed_query(text)` and `embed_document(text, *, title=None)` each return `EmbeddingResult` (`values`, `dimensions`, `model`). They send the input formats Google documents for `gemini-embedding-2`:
  - query: `task: search result | query: {content}`
  - document: `title: {title} | text: {content}`, with `title: none` when there is no title.
- Gemini 3.6 and later models, including Gemini 4, ignore `temperature`, so the service does not send it to them.
- Routes do not need `try/except` for Gemini errors. A registered handler turns them into JSON responses.

## Errors

| Code | HTTP | Retried | Meaning |
|---|---|---|---|
| `ai_not_configured` | 503 | no | `GEMINI_API_KEY` is not set |
| `ai_invalid_input` | 400 | no | Empty, too long, or out-of-range input |
| `ai_provider_auth_failed` | 502 | no | Google rejected the server key |
| `ai_model_unavailable` | 503 | no | The configured model was not found |
| `ai_rate_limited` | 429 | yes | Rate limit. May include a `Retry-After` header. |
| `ai_quota_exceeded` | 429 | no | Daily quota reached |
| `ai_timeout` | 504 | yes | The request timed out |
| `ai_unreachable` | 502 | yes | Network failure |
| `ai_provider_error` | 502 | 5xx only | Google server error, or another provider failure |
| `ai_bad_response` | 502 | no | Empty or malformed response |

Responses look like `{"detail": "<safe message>", "code": "<code>"}`. The provider's own error text is never returned or logged.

Retries use exponential backoff with jitter, capped by `GEMINI_RETRY_MAX_DELAY_SECONDS`. The worst case for one call that keeps timing out is about `(1 + retries) x timeout`, which is about 183 seconds with the defaults.

## Privacy

By default the Gemini Interactions API stores each request on Google's side (55 days on the paid tier, 1 day on the free tier). This backend sends `store=false` unless you set `GEMINI_STORE_INTERACTIONS=true`, because notes and tasks are personal data. Review Google's terms for your tier before sending real user content.

Logs under the logger name `app.gemini` contain only the operation, model, attempt, outcome, status code and timing. They never contain prompts, document text, vectors, replies or keys.
