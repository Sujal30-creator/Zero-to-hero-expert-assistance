# Design: Phase 2, Semantic Search for Notes and Tasks (revision 4, final)

Status: **APPROVED to implement Part A only (code-only, offline).** Parts B and C need your separate approval.

## What changed in revision 4 (last adjustments)

| # | Your adjustment | Effect on the design |
|---|---|---|
| 1 | Tasks `q` approved | `GET /api/tasks` gets optional `q` and optional `status`. Empty `q` is the same as absent. Combined with the status dropdown even for users with more than 200 tasks. Limit and docs as in K.6 and L.4. No text index |
| 2 | Status counts | Database `count_documents` and one `$lookup` aggregation over `search_index_state`, no documents loaded. Counts are unique sources, never chunks. `needs_update` compares `updated_at` with the state's `source_updated_at`. `approximate` appears only if the aggregation times out (I.5, K.3) |
| 3 | Names | `search_index_state`, `search_backfill_runs`, `search_chunks_vector_768_v1`, `search_setup.py`, `search_sync.py` confirmed |
| 4 | Scratch safety | Mandatory `SEARCH_TEST_MONGODB_URI`, no fallback, hostname must differ from the application cluster (original process-environment `MONGODB_URI` plus optional `SEARCH_TEST_FORBIDDEN_MONGODB_HOSTS`), database-name check, random database, drop only that database (O) |
| 5 | Part A is strictly offline | No MongoDB connection, no collections or indexes, no script execution, no Gemini call. Scripts are thin wrappers over library code that tests exercise with fakes (J) |


## What changed in revision 3 (final decisions)

| # | Your decision | Effect on the design |
|---|---|---|
| 1 | Keyword field on the Tasks page | A text field beside the existing status dropdown. Client-side filtering when the full list is loaded (fewer than 200 tasks returned). Otherwise an additive optional `q` on `GET /api/tasks`. No MongoDB text index (L.4, K.6). |
| 2 | Task chunk metadata approved | `status`, `priority`, `due_at` stored as typed values, plus a boolean `has_due_date` that replaces the `$exists` approach. Every filter runs inside `$vectorSearch` and is revalidated on the live Task (D.1, F.1, K.5). |
| 3 | Indexing status | New section I.5: visibility, failed detection, retry and reconciliation, no stale or unauthorized results, and the UI behavior when indexing is disabled (L.7). The status endpoint is richer (K.3). |
| 4 | Scratch Atlas | Configuration variable is `SEARCH_TEST_MONGODB_URI`. Guards redesigned so the tests never touch the application's environment or `.env` (O). |
| 5 | `SEARCH_AUTO_INDEX=false` by default | Procedure to enable and disable it, after scratch verification, in section R. |
| 6 | You run setup and sync | Every write command defaults to a dry run, needs `--apply` and typed confirmation, and is never called by the app, tests or hooks (J). Recovery and rollback instructions in R. |
| 7 | `search_chunks` and one shared vector index approved | Unchanged. `search_index_state` and `search_backfill_runs` remain as designed support collections (Q). |
| 8 | Testing list | Backend regression, isolation, scratch integration, frontend manual checks, lint and build are explicit (O, L.7). |
| 9 | Permissions correction | Corrected in E.2 and E.3 (below). |
| 10 | Implementation gate | `tasks.md` is split into code-only work, scratch-cluster testing, and manual production rollout, with Task 0 as a manual verification gate. |

## What changed in revision 2 (history, superseded where revision 3 differs)

| # | Your decision | Effect on the design |
|---|---|---|
| 1 | 768 dimensions | Dimension fixed at 768. `GEMINI_EMBEDDING_DIMENSIONS=768` required for search. Phase 1 behavior verified (section C). Model, dimensions and `indexing_version` stored on every chunk and state. Re-embedding and index-rebuild procedure documented (H.1). Evaluation compares 768 with 3072 without claiming equivalence (N). |
| 2 | Keyword Search / AI Search toggle | Frontend design (L). Keyword stays the default and is untouched. Found: the Tasks page has no text search today (Q3). |
| 3 | Structured filters, composable | Filters for status, priority, due date and source type are applied **inside** the vector query using denormalized filter metadata on Task chunks, and re-checked on the live record. This reverses my earlier "post-filter only" choice (D7). Natural-language parsing stays out. |
| 4 | Atlas Vector Search is production | Official requirements checked (E.2). One shared `search_chunks` collection and one index. **All** index creation moved to an explicit setup script, including the regular indexes I had previously put in `connect_to_mongo()`. |
| 5 | `scan` is not the default | Default backend is `atlas`. `scan` needs an explicit setting and a strict size limit. No silent fallback. Three distinct 503 codes for unsupported, not set up, and not ready. Qdrant contingency added (E.5). |
| 6 | Scratch Atlas for integration tests | Separate scratch URI (now `SEARCH_TEST_MONGODB_URI`), hard guards, skip with documented setup when unavailable (O). Explicit isolation tests listed. |
| 7 | Non-durable BackgroundTasks | State now records enough to detect incomplete and stale indexing. A `reconcile` command is added alongside `backfill` and `prune`. |
| 8 | Verified snippets | Deterministic chunk ids, chunk ordering, `core_hash` per chunk. Ownership, content hash and offsets are verified against the live source. Stale and deleted sources are ignored (K.5). |
| 9 | No Task description field | No schema or form change. The title-only limitation is documented (H.4). |
| 10 | Keep `owner_id` type | `owner_id` stays the string the app stores. `source_id` stays an `ObjectId`. No conversions (D.4). |

## Decisions

| # | Decision | Status |
|---|---|---|
| D1 | 768 dimensions, `float32` BinData, `cosine` | Decided by you |
| D2 | One shared `search_chunks` collection and one vector index | Decided, pending Atlas verification |
| D3 | No note or task text stored in `search_chunks`. Only ids, offsets, hashes, vectors and small Task filter metadata | Mine, kept |
| D4 | `owner_id` naming and string type | Decided by you |
| D5 | Atlas backend default. `scan` only for tests and tiny datasets. No silent fallback | Decided by you |
| D6 | `BackgroundTasks` plus idempotent reconciliation, not assumed durable | Decided by you |
| D7 | Task filters: pre-filter on typed denormalized metadata, then re-validate on the live Task | **Approved** |
| D8 | Search uses POST so query text stays out of access logs | Mine, kept |
| D9 | `SEARCH_AUTO_INDEX` defaults to false, with a documented enabling procedure (R) | **Approved** |
| D10 | Natural-language filter extraction is out of scope | Decided by you |
| D11 | Stale hits are excluded from results, not shown flagged. Short eventual-consistency delays are accepted | **Approved** |
| D12 | Tasks page gets a keyword field: client-side when the list is complete, else optional `q` on `GET /api/tasks`. No text index | **Approved** (the `q` parameter is the one backend change to an existing route) |
| D13 | `has_due_date` boolean stored on Task chunks instead of relying on `$exists` | Mine, follows from "correctly typed" |
| D14 | Operator commands default to dry run, need `--apply` and typed confirmation | Mine, follows from your decision 6 |
| D15 | `search_chunks` and the single shared vector index | **Approved** |

---

## A. Overview and request flow

```
CRUD (existing, routers/notes.py, routers/tasks.py)      Search (new, routers/search.py)
   after the response is sent                              Depends(get_current_user)
        |                                                        |
        v                                                        v
  hooks: schedule_index / schedule_metadata_refresh /      SemanticSearchService
         schedule_removal                                   1. readiness check (cached)
        |                                                   2. per-owner rate limit
        v                                                   3. EmbeddingService.embed_query(q)       [Phase 1, 768 dims]
  SemanticIndexer                                           4. VectorStore.search(owner_id, vector,
   - re-read source with owner filter                          pre-filter: owner, type, model,
   - chunk, hash, compare with state                           [status, priority, due_at])
   - EmbeddingService.embed_document() per changed chunk    5. dedupe to one hit per source
   - upsert deterministic chunk ids, then state             6. resolve + VERIFY each hit on the live source:
        |                                                      ownership, content hash, offsets/core_hash
        v                                                   7. re-apply filters, min score, cut snippets
  search_chunks, search_index_state

Operator only (never at startup):
  scripts/search_setup.py   create regular indexes, create/print/drop the vector index
  scripts/search_sync.py    backfill | reconcile | prune
  scripts/search_eval.py    evaluation on synthetic data
```

---

## B. Files to modify and add

### Existing files that will be modified

| File | Change |
|---|---|
| `backend/app/core/config.py` (`Settings`) | Add `SEARCH_*` settings (section P) |
| `backend/.env.example` | Set `GEMINI_EMBEDDING_DIMENSIONS=768` (currently blank), add `SEARCH_*` placeholders |
| `backend/app/dependencies.py` | Add `get_search_service`, `get_search_indexer` beside `get_embedding_service` |
| `backend/app/main.py` | `include_router(search.router)`, register the search error handler. **No index creation at startup** |
| `backend/app/routers/notes.py` | `create_note`, `update_note`, `delete_note`: add a `BackgroundTasks` parameter and call a hook. Request, response and status unchanged |
| `backend/app/routers/tasks.py` | `create_task`, `update_task`, `delete_task`: same hook pattern. `list_tasks`: add an optional `q` query parameter (K.6). Without `q` the endpoint is unchanged |
| `frontend/types/workspace.ts`, `frontend/app/notes/page.tsx`, `frontend/app/tasks/page.tsx`, `frontend/components/AppShell.tsx` | Frontend milestone only (section L) |

`backend/app/db/mongo.py` is **not** modified: all new indexes are created by the setup script.

### New backend files

| File | Purpose |
|---|---|
| `backend/app/services/search/__init__.py` | Public exports |
| `.../constants.py` | `INDEXING_VERSION`, chunk-size constants, collection names |
| `.../chunking.py` | `chunk_note`, `build_task_input`, hashing helpers, `normalize_content` |
| `.../models.py` | `Chunk`, `ChunkHit`, `SearchHit`, `IndexState` dataclasses |
| `.../repository.py` | `SearchRepository` protocol, `MongoSearchRepository` (chunk, state, source and run operations). Tests run it over a fake database |
| `.../vectorstore.py` | `VectorStore` protocol, `AtlasVectorStore`, `ScanVectorStore`, `atlas_index_definition()` |
| `.../readiness.py` | Cached readiness check (config, setup, index queryable, dimensions) |
| `.../indexer.py` | `SemanticIndexer`: `index_source`, `refresh_metadata`, `remove_source` |
| `.../verify.py` | Hit verification: ownership, hashes, offsets, snippets |
| `.../service.py` | `SemanticSearchService` (query path) |
| `.../hooks.py` | Exception-proof scheduling helpers for the CRUD routes |
| `.../ratelimit.py` | In-memory per-owner limiter, async interval limiter for the operator tools |
| `.../errors.py` | `SearchError` family and handler registration |
| `.../sync_engine.py`, `.../setup_ops.py`, `.../uri.py` | Library code behind the two scripts, and a DNS-free connection-string host parser used only for display (never prints credentials) |
| `backend/app/routers/search.py`, `backend/app/schemas/search.py` | Endpoints and models (`extra="forbid"`) |
| `backend/scripts/search_setup.py` | Explicit migration and setup |
| `backend/scripts/search_sync.py` | `backfill`, `reconcile`, `prune` |
| `backend/scripts/search_eval.py` | Evaluation on synthetic data |
| `backend/tests/search/`, `backend/tests/fixtures/search_eval/` | Tests and synthetic corpus |
| `backend/docs/semantic-search.md` | Operator documentation, including dimension-change and scratch-cluster procedures |

---

## C. Confirmed existing architecture

All read from the repository.

| Area | Finding | Where |
|---|---|---|
| App | `lifespan` connects Mongo and closes the Gemini provider. Six routers under `/api/*`, plus `/api/health`. Phase 1 registers `register_gemini_exception_handlers(app)` | `backend/app/main.py` |
| DB access | One `AsyncMongoClient` (pymongo 4.15.3). Handlers call `get_db()` and use `db.notes`, `db.tasks` directly. No repository layer. Motor and Beanie are installed but unused | `backend/app/db/mongo.py`, `routers/*.py` |
| Indexes | The only index created in code is unique `users.email`, in `connect_to_mongo()`. No search or vector index is created anywhere | `backend/app/db/mongo.py` |
| Collections | Lowercase plurals: `users`, `tasks`, `notes`, `events`, `preferences`, `documents` | `routers/*.py` |
| **`owner_id` type** | **String.** `get_current_user` returns `"id": str(user["_id"])`. Notes and tasks are created with `"owner_id": current_user["id"]`, and every query filters `{"owner_id": current_user["id"]}`. Source `_id` values are `ObjectId` | `backend/app/dependencies.py`, `routers/notes.py`, `routers/tasks.py` |
| Note schema | `title` 1..160, `content` 1..10,000 (plain text), `tags: list[str]`, `category_id` (unused), `owner_id`, timestamps. Inline models, no `NoteOut` | `routers/notes.py` (`NoteCreate`, `NoteUpdate`, `serialize_note`) |
| Task schema | `title` 1..160, optional `description` (at most 2,000), `status` (`todo`, `in_progress`, `done`), `priority` (`low`, `medium`, `high`), `due_date` (unvalidated string), `category_id` (unused), `owner_id`, timestamps. No tags | `schemas/task.py`, `routers/tasks.py` |
| Update and delete paths | `update_note` and `update_task` compute `updates = payload.model_dump(exclude_unset=True)` then `find_one_and_update` with an owner filter. Delete uses `delete_one` with an owner filter | `routers/notes.py`, `routers/tasks.py` |
| Task list endpoint | `list_tasks` takes **no parameters**: `find({"owner_id": ...}).sort("created_at", -1)` then `to_list(length=200)`. There is no existing filter or search convention on any list endpoint. The Tasks page loads this list once into state (`loadTasks`) and filters by status in the browser (`filterStatus`, `visibleTasks`) | `routers/tasks.py`, `frontend/app/tasks/page.tsx` |
| Background work | None. No `BackgroundTasks`, Celery app, Redis use or scheduler | `grep` of `backend/app` |
| **Phase 1 dimensions** | `EmbeddingService._embed` builds `types.EmbedContentConfig(output_dimensionality=dimensions)` when `settings.GEMINI_EMBEDDING_DIMENSIONS` is set, and passes it to `embed_content`. Both `embed_query` and `embed_document` go through `_embed`, so both use the same value. After the call it raises `GeminiResponseError` if `len(values) != dimensions`. Existing test `test_output_dimensionality_is_sent_only_when_configured` asserts `output_dimensionality == 768`. **Gap:** when the setting is unset, no `output_dimensionality` is sent and the model returns 3072. The search layer therefore requires the setting (Requirement 4.4). | `backend/app/services/gemini/embeddings.py` (lines 65 to 83), `backend/tests/test_gemini_embeddings.py` |
| Phase 1 interface | `embed_query(text)`, `embed_document(text, *, title=None)` return `EmbeddingResult(values, dimensions, model)`. One chunk per call. Blank text and input over 24,000 characters raise `GeminiInvalidInputError`. Bounded retries via `call_with_retry`. Providers: `gemini_provider`, `get_embedding_service()` | `backend/app/services/gemini/`, `backend/app/dependencies.py` |
| Settings | `GEMINI_EMBEDDING_DIMENSIONS` (optional, 128 to 3072) exists | `backend/app/core/config.py` |
| Tests | 219 tests, pytest `asyncio_mode=auto`, `conftest.py` sets dummy env and blocks the real SDK. No test touches MongoDB | `backend/pytest.ini`, `backend/tests/conftest.py` |
| Frontend | Client components using `apiFetch` (`frontend/lib/api.ts`), which spreads options into `fetch`, so an `AbortSignal` passes through. **Notes page:** a client-side keyword box filters loaded notes by title, content and tags. **Tasks page:** only a status dropdown (`filterStatus`) and the list, **no text search.** The task form has no description input. No detail routes, no debounce helper, no frontend test runner | `frontend/app/notes/page.tsx`, `frontend/app/tasks/page.tsx`, `frontend/lib/api.ts`, `frontend/package.json` |

---

## D. Database architecture and schema

### D.1 `search_chunks` (new)

```python
{
  "_id": "note:665f1c2e9b1d4a0012ab34cd:0",   # deterministic: "{source_type}:{source_id}:{chunk_index}"
  "owner_id": "665f...",                      # str, exactly as in notes/tasks
  "source_type": "note" | "task",
  "source_id": ObjectId("665f1c2e9b1d4a0012ab34cd"),   # same type as the source's _id
  "chunk_index": 0,                           # ordering
  "chunk_count": 3,                           # chunks for this source at indexing time
  "char_start": 0, "char_end": 1180,          # core range in normalize_content(note.content); tasks 0..len(text)
  "core_hash": "sha256 hex",                  # hash of that core slice (verifies offsets later)
  "chunk_hash": "sha256 hex",                 # hash of the exact embedding input + model + dimensions
  "source_content_hash": "sha256 hex",        # hash of normalized (title, content/description, tags) at indexing time
  "embedding": Binary(vector float32),        # Binary.from_vector(values, BinaryVectorDtype.FLOAT32)
  "embedding_model": "gemini-embedding-2",
  "embedding_dimensions": 768,
  "indexing_version": 1,
  # Task chunks only: denormalized filter metadata (no text)
  "status": "todo", "priority": "high",        # str, str (same literals as the Task schema)
  "due_at": datetime(2026, 6, 11, tzinfo=UTC),  # BSON date, UTC midnight, absent when the Task has no valid due date
  "has_due_date": True,                         # bool
  "source_updated_at": datetime,
  "indexed_at": datetime
}
```

- Deterministic `_id` makes every write an idempotent upsert by primary key, so no extra unique index is needed and duplicates are impossible.
- `due_at` is the Task's `due_date` parsed from `YYYY-MM-DD` into a UTC `datetime` by one shared function, `parse_due_date()`. The same function produces the stored value and revalidates the live Task, so the two can never disagree. An empty or unparsable `due_date` leaves `due_at` absent and sets `has_due_date` to false. Typed values matter because the vector filter compares dates as dates, never as strings.
- Compared with my first draft, `title` and `chunk_content` stay absent (D3).

### D.2 `search_index_state` (new)

One document per source. It is the record used to detect incomplete, stale and failed indexing.

```python
{
  "_id": "note:665f...",                       # deterministic "{source_type}:{source_id}"
  "owner_id": "665f...", "source_type": "note", "source_id": ObjectId("665f..."),
  "status": "indexed" | "failed" | "dead",
  "source_content_hash": "sha256 hex",         # last successfully indexed ("" if never)
  "metadata_hash": "sha256 hex",               # hash of the Task's (status, priority, due_at, has_due_date), "" for notes, "" for notes
  "expected_chunk_count": 3,
  "embedding_model": "gemini-embedding-2", "embedding_dimensions": 768, "indexing_version": 1,
  "source_updated_at": datetime, "indexed_at": datetime | None,
  "attempts": 0, "last_error_code": None | "ai_rate_limited", "last_error_at": None | datetime,
  "next_attempt_at": None | datetime
}
```

### D.3 `search_backfill_runs` (new)

`{_id, command: backfill|reconcile|prune, status: running|completed|aborted, started_at, finished_at, args, position: {note: last_id, task: last_id}, counters, abort_reason}`. Used for resume and reporting only.

### D.4 Identifier types (decision 10)

| Field | Stored as | Reason |
|---|---|---|
| `owner_id` | `str` | Identical to `notes.owner_id` and `tasks.owner_id`. Verified in `dependencies.py` and both routers. The vector pre-filter and the source re-check use the same value from `current_user["id"]` with no conversion |
| `source_id` | `ObjectId` | Identical to the source `_id`, so resolution uses `{"_id": {"$in": source_ids}, "owner_id": owner_id}` without conversion |
| chunk `_id`, state `_id` | `str` | A composite key. It embeds `str(source_id)` only to build the key and is never parsed back to look up a source |

### D.5 Regular indexes (created only by `search_setup.py create-indexes`)

| Collection | Index | Purpose |
|---|---|---|
| `search_chunks` | `(source_type, source_id)` | Source-scoped reads, refresh and delete |
| `search_chunks` | `(owner_id, source_type)` | Owner-scoped operations, `scan` queries, status counts |
| `search_index_state` | `(source_type, source_id)` | Reconcile lookups |
| `search_index_state` | `(owner_id, status)` | Status endpoint |
| `search_index_state` | `(status, next_attempt_at)` | Retry selection |

### D.6 Why not embed vectors inside `notes` and `tasks`

List endpoints read up to 200 whole documents, so vectors would be loaded on every list call. A long Note has several chunks, which would need a nested vector index (binary quantization is not supported for nested indexes). It would change the schema of two working collections. Deleting the separate collections is a complete rollback.

---

## E. MongoDB compatibility findings

### E.1 What the code shows

| Item | Finding |
|---|---|
| Driver | `pymongo` 4.15.3 `AsyncMongoClient`. It has `create_search_index`, `list_search_indexes`, `update_search_index`, `drop_search_index`, `SearchIndexModel`, and `Binary.from_vector` with `FLOAT32` (checked in the venv) |
| Deployment | Phase 0 classified `MONGODB_URI` as `mongodb+srv://` with a `mongodb.net` host, so Atlas. No credentials were read or printed, and no connection was made for this task |
| Not determinable from code | Cluster tier, server version, existing search indexes and remaining quota, and the privileges of the database user |

### E.2 Official requirements, checked against current MongoDB documentation

| Topic | What MongoDB documents |
|---|---|
| Minimum version (Atlas) | MongoDB **6.0.11, 7.0.2 or later**. Free clusters run MongoDB 8.0 and cannot be upgraded manually |
| Free cluster support | Yes. Free clusters can have vector search indexes, within the limits below |
| Index limits | **3 indexes in total (search and vector combined) on Free clusters, 10 on Flex clusters.** Larger tiers have no fixed limit, but small tiers such as M10 can degrade as the index count rises |
| Free cluster other limits | 0.5 GB storage (documents plus their indexes), 100 operations per second, 10 GB data transfer in and out per rolling 7 days, no dedicated search nodes. Idle Free clusters pause after 30 days without connections |
| Permissions | **Database role:** the MongoDB database role `readWrite` provides the `createSearchIndexes` privilege, so a database user with `readWrite` can manage search and vector indexes through the driver. **Atlas UI, API and CLI:** index management needs the Atlas project role **Project Data Access Admin** or **Project Search Index Editor** (MongoDB's pages list Project Data Access Admin or higher for creating and managing, and Project Search Index Editor or higher for viewing and deleting, so confirm in the UI which actions your role allows). **Always test the actual permissions on the scratch cluster before the first index creation anywhere** |
| Driver support | Python driver 4.7 or later for index management (installed: 4.15.3). BinData `float32` ingestion needs 7.0.2 or later |
| Dimensions | A vector field can have up to **8192** dimensions. 768 is allowed |
| Pre-filtering | `filter` fields must be declared in the index as type `filter`. Supported value types: boolean, date, objectId, number, string, UUID (and arrays of these). Supported operators include `$eq`, `$ne`, `$gt`, `$gte`, `$lt`, `$lte`, `$in`, `$nin`, `$exists`, `$and`, `$not`, `$nor`. Pre-filtering narrows the search before the graph traversal |
| Query limits | `$vectorSearch` must be the first stage. `limit` must not exceed `numCandidates`. `numCandidates` is at most 10,000 |
| Scores | With `cosine`, score is `(1 + cosine) / 2`, in 0 to 1 |
| Consistency | Eventually consistent: `mongot` follows change streams, so new writes may take seconds to appear |
| Storage advice | Prefer BSON BinData `float32`. Quantization is recommended mainly above 100,000 vectors |

Sources: MongoDB Vector Search documentation pages "How to Index Fields for Vector Search", "Run Vector Search Queries ($vectorSearch)", "MongoDB Vector Search Compatibility & Limitations", and "Atlas Free Cluster Limits".

This design uses only `$eq` (short form), `$in`, `$gte`, `$lte` and `$and` in vector filters, on correctly typed fields: strings (`owner_id`, `source_type`, `embedding_model`, `status`, `priority`), dates (`due_at`), and a boolean (`has_due_date`). `$exists` is not used. The date range behavior and the boolean filter are confirmed on the scratch cluster (Part B of `tasks.md`).

### E.3 What you must verify manually (I did not connect)

| # | Check | Where | Required answer |
|---|---|---|---|
| 1 | Cluster is Atlas, and its tier | Atlas UI, cluster overview | Free, Flex or M10 and above |
| 2 | MongoDB version | Cluster overview | 6.0.11 or 7.0.2 or later (Free shows 8.0) |
| 3 | Existing search or vector indexes and remaining quota | Atlas UI, Search and Vector Search tab | Free: fewer than 3 in use. Flex: fewer than 10. This design needs exactly **1** |
| 4 | Your Atlas project role | Atlas UI, Project Access | **Project Data Access Admin** or **Project Search Index Editor**, to create or manage the index in the UI or CLI |
| 5 | Database user privilege for driver-based creation | Atlas UI, Database Access. **Test on the scratch cluster first** with `search_setup.py create-vector-index` using a user of the same role as production | A user with the database role `readWrite` can create, list and drop the index (`createSearchIndexes`). The test confirms it in practice. If it fails, create the index in the Atlas UI and the app only needs read and query access |
| 6 | Storage headroom | Atlas UI, metrics | Free: 0.5 GB shared by data and indexes. Unknown whether the vector index counts toward it |
| 7 | Network access and a scratch project | Atlas UI | A separate project and cluster for tests, with its own database user and IP allow list |
| 8 | Whether this database is also used by anything else with search indexes | You | Avoid hitting the 3-index cap |
| 9 | Scratch project (you will provide it) | Atlas UI | A separate project and cluster, own database user, own IP allow list, never the production URI |

**Task 0 in `tasks.md` is this manual gate.** Code-only work may proceed before it is complete. Anything that touches MongoDB data or creates an index waits for it.

If check 1 or 2 fails, or index creation is impossible, go to E.5.

### E.4 Error behavior when Atlas Vector Search is not usable

Readiness (`readiness.py`) is cached for 60 seconds and checks, in order: dimensions configured, regular indexes present, vector index exists and is queryable, index `numDimensions` equals `GEMINI_EMBEDDING_DIMENSIONS`, and the index declares the required filter fields. Results map to:

| Condition | Status and code | Message |
|---|---|---|
| `$listSearchIndexes` or `$vectorSearch` rejected as an unknown or unsupported stage | 503 `search_unsupported` | AI Search requires MongoDB Atlas Vector Search, which this database does not support |
| Setup not run, index missing, regular indexes missing, dimensions or filter fields differ, dimensions setting unset | 503 `search_not_configured` | AI Search has not been set up. Run the setup command |
| Index present but building or not queryable | 503 `search_unavailable` | AI Search is not ready yet. Try again shortly |

The service never scans as a fallback. Indexing hooks do nothing when readiness fails, so no embedding spend happens against a missing index. The message to the client carries no internals.

### E.5 Contingency: Qdrant (evaluate only if the Atlas gate fails)

**Gate.** Evaluation starts only if verification shows the deployment cannot support Atlas Vector Search: not Atlas, a version below the minimum, no way to create the index (permissions or quota), or the project owner rules it out. Otherwise nothing in this section is worked on.

**If triggered, I produce a short comparison and stop for your approval before any code.** It will cover:

| Item | What to evaluate |
|---|---|
| Isolation | Qdrant documents payload-based multitenancy in one shared collection: a payload field identifies the tenant and every query filters on it. Map `owner_id` to that field, with a payload index for it, and keep the same post-retrieval ownership verification |
| Data placement | Vectors and filter payload in Qdrant, authoritative content still only in `notes` and `tasks`. Chunk ids stay deterministic |
| Sync | A second store means dual writes, so the same idempotent indexer with a Qdrant `VectorStore` implementation, and reconcile must compare both stores |
| Deployment | Hosted Qdrant versus self-hosted. I did not verify current hosted free-tier limits |
| Dependencies | Adds the `qdrant-client` package and a service credential |
| Privacy | Vectors leave your MongoDB, which needs your approval |
| Cost and operations | Another service to monitor and back up |
| Fit | The `VectorStore` protocol and the state, hashing and verification logic carry over unchanged |

---

## F. Vector backends and queries

```python
class VectorStore(Protocol):
    async def search(self, *, owner_id: str, vector: list[float], model: str,
                     source_types: list[str], task_filter: TaskFilter | None, limit: int) -> list[ChunkHit]: ...
```
`ChunkHit` has `chunk_id`, `source_type`, `source_id`, `chunk_index`, `char_start`, `char_end`, `core_hash`, `source_content_hash`, `score`.

### F.1 `AtlasVectorStore` (production)

```python
{"$vectorSearch": {
    "index": settings.SEARCH_VECTOR_INDEX_NAME,
    "path": "embedding",
    "queryVector": vector,                     # 768 floats
    "numCandidates": min(10_000, max(100, limit * 20)),
    "limit": limit,
    "filter": {"$and": [
        {"owner_id": owner_id},                          # str, exact
        {"source_type": {"$in": source_types}},
        {"embedding_model": model},
        # Task filters, only when supplied. Values are typed: strings, UTC datetimes, bool
        # (due_before / due_after are parsed into datetime objects, never sent as strings):
        {"status": {"$in": ["todo", "in_progress"]}},
        {"priority": {"$in": ["high"]}},
        {"due_at": {"$gte": dt_after}}, {"due_at": {"$lte": dt_before}},
        {"has_due_date": True},                          # bool, typed
    ]},
}},
{"$project": {"embedding": 0, "score": {"$meta": "vectorSearchScore"}}}
```

Index definition, produced by `atlas_index_definition(dimensions)` and printed by `search_setup.py print-definition`:

```json
{
  "fields": [
    {"type": "vector", "path": "embedding", "numDimensions": 768, "similarity": "cosine"},
    {"type": "filter", "path": "owner_id"},
    {"type": "filter", "path": "source_type"},
    {"type": "filter", "path": "embedding_model"},
    {"type": "filter", "path": "status"},
    {"type": "filter", "path": "priority"},
    {"type": "filter", "path": "due_at"},
    {"type": "filter", "path": "has_due_date"}
  ]
}
```

- Index name: `search_chunks_vector_768_v1` (dimension and version in the name, so a change creates a new index).
- `cosine` is used because it does not require unit-length vectors. No quantization at this scale.
- A unit test asserts that every field in the pipeline's `filter` is a declared `filter` field in the definition (acceptance criterion).
- Creation and deletion happen only in `search_setup.py` (requirement 7.6). The class contains no create or drop calls, and a test inspects the module for them.

### F.2 `ScanVectorStore` (tests, isolated development, tiny datasets only)

- Allowed only when `SEARCH_VECTOR_BACKEND=scan` is set explicitly. It logs a warning at first use.
- Counts the owner's chunks first. Above `SEARCH_SCAN_MAX_CHUNKS` (default 500, maximum 2,000) it raises `search_unsupported` instead of reading them.
- Loads the owner's `float32` vectors with the owner, type, model and task-filter conditions in the Mongo query, computes cosine in numpy, maps to `(1 + cos) / 2`.
- Used heavily by unit tests with `InMemoryChunkRepository`, because it exercises ranking and isolation logic without a database.
- Never selected automatically, never a fallback.

---

## G. Shared collection versus separate collections

| Criterion | Shared `search_chunks` (chosen) | Separate per type |
|---|---|---|
| Global search | One query (or two when Task filters apply) | Two queries and a merge |
| Atlas index quota (Free allows 3, Flex 10) | 1 | 2 |
| Index definition | One | Two to keep in step |
| Sync code | One indexer with a source adapter | Two near-duplicate paths |
| Score comparability | Same index and metric | Not guaranteed |
| Per-type tuning | Same model and dimension (768) | Possible but breaks global search |
| Isolation | `owner_id` and `source_type` pre-filter on every query | Same |
| Risk | A bad Task shape could affect the shared index. Mitigated by validation | Isolated |

Tasks are short and Notes longer, so score distributions may differ. The evaluation (section N) checks this, and if needed a per-type score offset or a per-type quota is added at merge time.

---

## H. Embedding strategy and chunking

### H.1 Dimension: 768

- Config: `GEMINI_EMBEDDING_DIMENSIONS=768` (shown in `.env.example`). Search refuses to run without it.
- Phase 1 sends `output_dimensionality=768` for both queries and documents and checks the returned length (section C). The search layer additionally asserts `EmbeddingResult.dimensions == 768` before writing or querying.
- Storage: 3,072 bytes per vector as `float32` BinData. 5,000 chunks is about 15 MB. The same vectors as a plain list of BSON doubles would be roughly 54 MB, which is why BinData is required.
- Google documents that `gemini-embedding-2` renormalizes vectors truncated below 3072, and publishes MTEB scores at several dimensions. That benchmark is general, not measured on this application's data, and does **not** show that 768 retrieves exactly as well as 3072. Section N measures the difference on representative queries.
- Stored with every chunk and state: `embedding_model`, `embedding_dimensions`, `indexing_version`.

**Changing dimensions or the model requires complete re-embedding and a vector-index rebuild.** Vectors of different dimensions cannot be compared, and the index's `numDimensions` is fixed. Procedure (also in `backend/docs/semantic-search.md`):

1. Change `GEMINI_EMBEDDING_DIMENSIONS` (or the model) in the environment.
2. Run `search_setup.py create-vector-index` with a **new** index name containing the new dimension.
3. Run `search_sync.py reconcile --apply`. It treats every chunk as stale (dimension or model differs) and re-embeds all of them.
4. Point `SEARCH_VECTOR_INDEX_NAME` at the new index. Until step 3 finishes, search returns fewer results, because chunks of the old model or dimension are excluded by the `embedding_model` pre-filter, and the readiness check blocks a dimension mismatch.
5. Drop the old index with `search_setup.py drop-vector-index`.

### H.2 What the data looks like

- **Notes:** plain text. Title and body are separate fields. Tags exist. There is no HTML, rich text or Markdown rendering (the page uses `whitespace-pre-wrap`). Maximum body is 10,000 characters, about 2,500 tokens, well under the model's 8,192-token input limit. The notes form uses a 3-row textarea, so most notes are probably short.
- **Implication:** chunking is not needed to fit the model. It is needed so a long, multi-topic note does not blur into one vector, and so the matching region is known. Short notes remain a single chunk.

### H.3 Note chunking (`chunking.py`)

Constants live in `constants.py` and are tuned during evaluation: `SINGLE_CHUNK_MAX=1800`, `TARGET=1200`, `HARD_MAX=1800`, `MIN_TAIL=200`, `OVERLAP_MAX=150`. Any change to these, or to the embedding input format, increments `INDEXING_VERSION`.

1. `normalize_content`: convert `\r\n` and `\r` to `\n`. All offsets refer to this normalized text, and the same function is used when verifying snippets.
2. At most 1,800 characters: one chunk.
3. Split into blocks at blank lines. A single-line block that starts with `#`, or ends with `:` and is at most 80 characters, is a heading and is glued to the next block.
4. Pack blocks until the next would exceed `TARGET`. No overlap at block boundaries.
5. A block over `HARD_MAX` is split at sentence boundaries, then at word boundaries. For cuts inside a block, the next chunk starts with the last sentence or sentences of the previous one, at most 150 characters. Overlap text belongs to the embedding input only and is outside `[char_start, char_end)`.
6. A final chunk under 200 characters merges into the previous one.
7. Embedding input: `embed_document(text=chunk_text, title=note.title)`. Chunk 0 text is prefixed with `Tags: a, b.` followed by a newline when tags exist.
8. `chunk_hash = sha256(formatted_input | model | dimensions | indexing_version)`. `core_hash = sha256(normalized[char_start:char_end])`. `source_content_hash = sha256(canonical JSON of title, normalized content, sorted tags)`.

A 10,000-character note gives about 9 chunks, so about 9 Gemini calls if everything changes. A typical short note gives 1.

### H.4 Task embedding input (existing fields only)

| Field | Embedded | Reason |
|---|---|---|
| `title` | Yes, as the document title | Main signal |
| `description` | Yes, as the text, when non-blank | Present in the schema and API even though the form hides it |
| `category_id` | No | No categories collection exists |
| tags | n/a | Tasks have none |
| `status`, `priority`, `due_date`, completion | **No** | Volatile structured metadata. Filtered in the database |

When `description` is blank, the text is the title, so the input is `title: X | text: X` (Phase 1 rejects blank text). **Title-only limitation:** the Tasks form has no description input, so tasks created in the UI are one short line. Semantic matching on a short title carries less meaning than on a paragraph, so expect weaker results and closer scores between unrelated tasks. This phase does not change the schema or form (decision 9), and the documentation and UI help text say so.

---

## I. Synchronization design

### I.1 Mechanism (not assumed durable)

FastAPI `BackgroundTasks` run after the response in the same process. They are lost on a crash or restart, and `--reload` restarts. Therefore correctness never depends on them. They only make freshness fast. The reconcile command (J) is the durable safety net.

| Option | Verdict |
|---|---|
| `BackgroundTasks` + reconcile | Chosen. No new infrastructure |
| Celery + Redis | Installed but unconfigured. Durable but two more services. Not now |
| Change streams listener | Needs a long-running worker and resume tokens. Not now |
| Inline in the request | Blocks CRUD on Gemini. Rejected |

### I.2 Hooks in existing routes

```python
# routers/notes.py (illustrative; request/response/status unchanged)
if updates.keys() & {"title", "content", "tags"}:
    schedule_index(background_tasks, "note", current_user["id"], doc["_id"])

# routers/tasks.py
if updates.keys() & {"title", "description"}:
    schedule_index(background_tasks, "task", current_user["id"], doc["_id"])
elif updates.keys() & {"status", "priority", "due_date"}:
    schedule_metadata_refresh(background_tasks, current_user["id"], doc["_id"])   # no Gemini call
```
- A Task update that changes both text and status schedules only the indexing call, which also refreshes metadata.
- Hooks do nothing when `SEARCH_AUTO_INDEX` is false, Gemini is unconfigured, or readiness fails. Each wraps its work in a function that catches every exception and logs a safe line, so it can never fail the response or leak into Starlette.
- The owner always comes from `current_user["id"]`.
- **Nothing runs at startup.** `lifespan` is unchanged apart from the router and handler registration, and a test asserts the startup path makes no embedding call and no index call.

### I.3 `SemanticIndexer.index_source(owner_id, source_type, source_id)`

1. Take a per-source `asyncio.Lock` (prevents overlapping Gemini calls for one source within this process).
2. Re-read the source with `{"_id": source_id, "owner_id": owner_id}`. If missing, run removal.
3. Build chunks, `source_content_hash`, and `metadata_hash`.
4. Load the state. If it is `indexed` and hash, model, dimensions and `indexing_version` all match and the actual chunk count equals `expected_chunk_count`, only refresh metadata if `metadata_hash` differs, then stop.
5. For each new chunk `i`: if a stored chunk with `_id` for `i` has the same `chunk_hash`, only refresh its metadata fields. Otherwise call `embed_document`, assert `dimensions == 768`, and upsert by deterministic `_id`.
6. After all chunks succeed, delete chunks with `chunk_index >= new_count`, then upsert the state as `indexed`, `attempts=0`, with the new `expected_chunk_count`.

Because chunks are written before extras are removed and the state is written last, a crash at any point leaves an observable inconsistency: either the state is missing or old, or the stored chunk count differs from `expected_chunk_count`, or chunk hashes differ from the source. Reconcile detects all of these.

Failure handling:

| Error after Phase 1 retries | Action |
|---|---|
| `GeminiNotConfiguredError` | Do nothing, record nothing |
| `GeminiRateLimitError`, `GeminiTimeoutError`, `GeminiConnectionError`, `GeminiServerError` | State `failed`, `attempts += 1`, next attempt after 1 min, 5 min, 30 min, 2 h, 6 h |
| `GeminiAuthError`, `GeminiQuotaExceededError`, `GeminiModelNotFoundError` | State `failed` with the code, same schedule, and bulk commands abort |
| `GeminiInvalidInputError`, `GeminiResponseError` | State `dead` (retrying cannot help) |
| Attempts reach `SEARCH_INDEX_MAX_ATTEMPTS` (5) | State `dead` |

Failed sources are retried by the next edit, or by `search_sync.py reconcile --apply` or `backfill --retry-failed`. Nothing retries in a loop inside the web process.

### I.4 Metadata refresh and removal

- `refresh_metadata`: `update_many` on the Task's chunk (`{_id}` and `owner_id`) setting `status`, `priority`, `due_at`, and update the state's `metadata_hash`. No Gemini call.
- `remove_source`: delete the source's chunks and state, scoped by `owner_id`. If it is lost, orphan rows hold only ids and vectors and are dropped at verification because the source is gone. `prune` deletes them.
- **Model, dimension or `indexing_version` change:** chunks of another model are excluded from queries. Reconcile re-embeds them.
- **Eventual consistency:** a chunk written to `search_chunks` becomes searchable after the Atlas index catches up (seconds). Verification at result time keeps results correct meanwhile.

---

### I.5 Indexing status visibility, failure detection and recovery

Short delays are accepted, so the design makes the state visible instead of hiding it.

| Need | How it is met |
|---|---|
| Know whether indexing is on | `GET /api/search/status` returns `indexing_enabled` (`SEARCH_AUTO_INDEX`) and `ready` with a reason code |
| Know what is indexed | Per type: `total` (live sources), `indexed` (state `indexed` and current), `not_indexed` (live sources without a state), `needs_update` (state `indexed` but the source's `updated_at` is newer than the state's `source_updated_at`), `failed`, `dead`. All counts are **unique sources**, one state document per source, never chunks |
| Detect failed indexing | State records `status`, `attempts`, `last_error_code`, `next_attempt_at`. The status endpoint counts them. `search_sync.py reconcile` lists them with the error code and attempt count (codes only, never provider text) |
| Retry or reconcile | The next edit of the source retries it. `search_sync.py reconcile --apply` repairs every drift class. `backfill --retry-failed` retries failed and dead sources whose time has come. There is no retry loop in the web process and no HTTP retry endpoint |
| No stale or unauthorized results | Verification at result time (K.5) ignores any hit whose content, offsets or Task metadata no longer match the live source, and any hit whose source is not the caller's |
| Clear behavior when indexing is disabled | The UI reads the status response (L.7). With indexing off, AI Search shows a persistent notice and works only on what is already indexed |

Status computation (no documents are loaded into application memory):

1. `total` = `count_documents({"owner_id": owner_id})` on `notes` or `tasks`.
2. One aggregation on `search_index_state`, scoped to the owner and source type, with a maximum run time of 2 seconds:
   `$match {owner_id, source_type}` then `$lookup` from the source collection on `source_id` = `_id` (restricted to the same `owner_id`, projecting only `updated_at`), then `$match` states whose source still exists, then `$group` by `status` with a conditional count of states whose source `updated_at` is greater than the state's `source_updated_at`.
3. `not_indexed` = `total` minus the number of states whose source exists. `indexed` = `indexed`-status states that are current. `needs_update` = `indexed`-status states that are out of date. `failed` and `dead` come from the same grouping.
4. Because `needs_update` compares timestamps, any later edit (content or Task status, priority or due date) shows as needing an update until indexing or a metadata refresh records the new `updated_at` in the state. The metadata refresh only does so when the stored content hash still matches the live content, so it can never hide a pending text re-index.
5. If the aggregation fails or exceeds its time limit, the endpoint falls back to simple `count_documents` per status, sets `approximate: true`, and returns `null` for `not_indexed` and `needs_update`. The frontend labels these counts "approximate" and shows `null` as "unknown".
6. Limitation: the counts are per source. A source whose state says `indexed` but whose chunk set is incomplete is found by `search_sync.py reconcile`, not by this endpoint.

The aggregation's exact behavior is checked in the scratch-cluster integration tests (Part B). Unit tests check its stages and the pure function that turns grouped results into counts.

Counts use the caller's `owner_id` only.
Counts use the caller's `owner_id` only.

## J. Backfill, reconcile and prune

Two operator tools, both run manually by you. Neither is started by the app, a hook, a test or a scheduler, and neither is an HTTP route. I will not run them against your configured database.

```
python -m scripts.search_setup  status | print-definition | create-indexes | create-vector-index | drop-vector-index | drop-collections
python -m scripts.search_sync   backfill | reconcile | prune
```

Common options for `search_sync`:

```
backfill   [--types notes,tasks] [--owner OWNER_ID] [--batch-size 50] [--concurrency 2]
           [--max-per-minute 30] [--resume [RUN_ID]] [--retry-failed] [--limit N] [--apply] [--yes]
reconcile  [--types ...] [--owner OWNER_ID] [--max-per-minute 30] [--concurrency 2] [--resume [RUN_ID]] [--apply] [--yes]
prune      [--owner OWNER_ID] [--apply] [--yes]
```

**Safety rules (all write commands, decision D14)**

1. Default is a **dry run or report**. Nothing is written and Gemini is not called.
2. A write needs `--apply`. Before writing, the tool prints the **host and database name** (never credentials), the collections it will write, and the planned counts (sources, chunks, expected Gemini calls), then asks you to **type the database name** to confirm.
3. Without a terminal (no TTY) it refuses unless `--yes` is also given, so a script or scheduler cannot trigger it by accident.
4. `search_setup.py` mutating commands (`create-indexes`, `create-vector-index`, `drop-vector-index`, `drop-collections`) follow the same rules. `status` and `print-definition` are read-only, and `print-definition` needs no database at all.
5. No code in `app/`, no hook and no startup path imports or calls either script (a test searches the package). The scripts are thin wrappers: the work lives in `app/services/search/sync_engine.py` and `setup_ops.py`, and each script exposes a `run()` function that takes its database, embedding service, input function and clock as arguments. Tests call the library code and `run()` with fakes. They never call `main()` and never connect to any database.

**Shared rules**

- Pages by `_id` ascending (`{"_id": {"$gt": last_id}}`, limit batch), resumable from `search_backfill_runs.position`.
- Reads across owners (or one with `--owner`) because it is an operator tool. Each source is indexed under its own `owner_id`.
- A `Semaphore(concurrency)` and an interval limiter to `max-per-minute`. Phase 1 retries remain bounded by `GEMINI_MAX_RETRIES`.
- Abort and save position on `GeminiAuthError`, `GeminiQuotaExceededError`, `GeminiNotConfiguredError`, a readiness failure, or 5 consecutive failures. A rate limit slows the run and does not abort it.
- Progress after each page: `notes page 3: scanned 150, embedded 41, skipped 105, repaired 2, failed 4, chunks 63 | total scanned 450`. A final summary and exit code (0 complete, 1 aborted).
- `--dry-run` and `reconcile` without `--apply` compute chunks and hashes and print the expected number of Gemini calls, with no embedding and no writes.

**`backfill`:** index every source that lacks a current state. Idempotent. A second run on unchanged data makes zero Gemini calls.

**`reconcile`:** for every source, compare live data with its state and chunks, and report (or with `--apply` repair) each drift class:

| Drift | Detected by | Repair |
|---|---|---|
| No state | missing record | index |
| Content changed | `source_content_hash` differs | re-embed changed chunks |
| Metadata changed | `metadata_hash` differs | metadata refresh, no Gemini |
| Model, dimension or `indexing_version` differs | state or chunk fields | re-embed |
| Incomplete chunk set | chunk count differs from `expected_chunk_count`, or a chunk is missing | re-embed missing chunks |
| Orphan chunks or state | source missing | delete |
| Failed due for retry | `status=failed` and `next_attempt_at` passed | retry |
| `dead` | status | skipped unless `--retry-failed` |

**`prune`:** removes chunks and states whose source is gone, and chunks whose `owner_id` differs from the state's owner (an integrity violation, logged by count).

---

### J.2 Progress output and recovery

Progress after each page, for example:
`notes page 3 | scanned 150 | embedded 41 | skipped 105 | repaired 2 | failed 4 | chunks 63 | total scanned 450 | run 66a1...`
and a final summary with the exit code (0 complete, 1 aborted, 2 refused).

| Situation | What to do |
|---|---|
| Dry run shows more Gemini calls than expected | Do nothing. Check `GEMINI_EMBEDDING_DIMENSIONS`, chunk constants and `INDEXING_VERSION`, then dry-run again |
| Run aborted with a saved position (quota, authentication, configuration, consecutive failures) | Fix the cause (wait for quota, correct the key, set the missing setting), then `backfill --apply --resume` continues from the saved page and skips finished sources |
| Interrupted by Ctrl-C or a crash | Same: `--resume`. Idempotency means finished sources cost no Gemini calls |
| Some sources `failed` | `backfill --apply --retry-failed` once their next-attempt time has passed, or `reconcile --apply` |
| Sources `dead` | Read the error code in the `reconcile` report. Fix the cause (for example an oversized input), then `--retry-failed` |
| Drift after downtime | `reconcile` (report), then `reconcile --apply` |
| Orphans after deletes | `prune` (report), then `prune --apply` |
| Wrong dimension or model was indexed | Follow the dimension-change procedure (H.1) |
| Full rollback | Set `SEARCH_AUTO_INDEX=false`, restart, then `search_setup.py drop-vector-index` and `drop-collections` (both confirmed by typing the database name). `notes` and `tasks` are untouched |

## K. Search API design

Router `backend/app/routers/search.py`, prefix `/api/search`, tag `Search`. Schemas in `backend/app/schemas/search.py` with `extra="forbid"`, reusing `TaskStatus` and `TaskPriority` from `schemas/task.py`.

### K.1 Endpoints

| Method and path | Purpose |
|---|---|
| `POST /api/search/notes` | Notes only |
| `POST /api/search/tasks` | Tasks only, with structured filters |
| `POST /api/search` | Notes and Tasks together |
| `GET /api/search/status` | Counts for the caller: indexed, stale, failed, per type |

### K.2 Requests

`POST /api/search/notes`
```json
{ "query": "notes about neural networks", "limit": 10 }
```

`POST /api/search/tasks`
```json
{
  "query": "documentation for my final-year project",
  "limit": 10,
  "status": ["todo", "in_progress"],
  "priority": ["high"],
  "due_before": "2026-06-12",
  "due_after": null,
  "has_due_date": true
}
```

`POST /api/search`
```json
{
  "query": "machine learning",
  "types": ["note", "task"],
  "limit": 10,
  "task_filters": { "status": ["todo", "in_progress"], "priority": ["high"], "due_before": "2026-06-12" }
}
```

Validation: `query` trimmed, 1 to 500 characters. `limit` 1 to 20, default 10. `status` and `priority` use the existing literals. `due_before` and `due_after` are real `YYYY-MM-DD` dates (inclusive). `due_*` and `has_due_date` are accepted only on the tasks endpoint and inside `task_filters`. Unknown fields, including `user_id` and `owner_id`, give 422. A due-date filter on the notes endpoint gives 422.

### K.3 Response

```json
{
  "query": "machine learning",
  "results": [
    {
      "type": "note",
      "id": "665f1c2e9b1d4a0012ab34cd",
      "title": "Intro to neural networks",
      "snippet": "A neural network is a stack of layers that learn weights by gradient descent...",
      "score": 0.87,
      "tags": ["ml", "deep-learning"],
      "created_at": "2026-04-02T10:15:00Z",
      "updated_at": "2026-04-03T08:00:00Z"
    },
    {
      "type": "task",
      "id": "665f1c2e9b1d4a0012ab34ce",
      "title": "Train baseline model for final-year project",
      "snippet": null,
      "score": 0.81,
      "status": "todo",
      "priority": "high",
      "due_date": "2026-06-11"
    }
  ],
  "counts": { "note": 1, "task": 1 }
}
```
- `score` is a relative similarity on 0 to 1. Used for ordering. Never shown as a percentage or confidence.
- There is no `stale` field: stale hits are excluded (K.5).
- Empty and fully filtered results return 200 with `"results": []`.

`GET /api/search/status`
```json
{
  "backend": "atlas",
  "ready": true,
  "reason": null,
  "indexing_enabled": false,
  "approximate": false,
  "note": { "total": 40, "indexed": 38, "not_indexed": 0, "needs_update": 1, "failed": 1, "dead": 0 },
  "task": { "total": 55, "indexed": 52, "not_indexed": 3, "needs_update": 0, "failed": 0, "dead": 0 }
}
```
It is computed with the caller's `owner_id` only, with database counts and one aggregation, never by loading documents (I.5). Counts are unique sources. `approximate` is `false` unless the aggregation could not complete, in which case `not_indexed` and `needs_update` are `null`. When search is not ready it returns 200 with `ready: false` and a `reason` (`search_unsupported`, `search_not_configured`, `search_unavailable`), never an error, so the UI can explain itself.

### K.4 Errors

| Case | Status | Body |
|---|---|---|
| No or invalid cookie | 401 | `{"detail": "Authentication required."}` |
| Invalid body, unknown field, bad date | 422 | FastAPI validation |
| Gemini not configured / rate limit / quota / timeout | 503, 429, 429, 504 | Phase 1 handler (`ai_not_configured`, `ai_rate_limited`, `ai_quota_exceeded`, `ai_timeout`) |
| Atlas Vector Search unsupported | 503 | `search_unsupported` |
| Not set up, dimensions or index mismatch, dimensions setting unset | 503 | `search_not_configured` |
| Index not queryable yet | 503 | `search_unavailable` |
| Per-user query rate exceeded | 429 | `search_rate_limited` with `Retry-After` |

All use `{"detail": "<string>", "code": "<code>"}` so `apiFetch` shows `detail`.

### K.5 Query algorithm (`SemanticSearchService`)

1. `readiness.check()` (cached). Raise the matching 503.
2. Per-owner rate limit.
3. `vector = await embedding_service.embed_query(query)`; assert `dimensions == configured`.
4. Build the pre-filter from the authenticated `owner_id`, `embedding_model`, source type(s), and (Tasks) the structured filters. Query `chunk_limit = min(100, limit * 5)`.
   - Both types, no Task filters: one `$vectorSearch` with `source_type: {$in: [...]}`.
   - Both types, with Task filters: two `$vectorSearch` queries (Notes unfiltered, Tasks filtered), merged by score. No `$or`.
5. Group by `(source_type, source_id)`, keep the highest score.
6. **Verify and resolve** (`verify.py`), for each source type with one query: `find({"_id": {"$in": ids}, "owner_id": owner_id})`. For each hit:
   1. Source missing or `doc["owner_id"] != owner_id`: drop (and count a violation if the owner differed).
   2. Compute the live `source_content_hash`. If different from the chunk's: the hit is **stale**, drop.
   3. Notes: check `0 <= char_start < char_end <= len(normalize_content(content))` and `sha256(slice) == core_hash`. Failure: drop.
   4. Tasks: re-apply `status`, `priority`, `due_date` and `has_due_date` filters, using the same `parse_due_date()` that produced `due_at`, to the live record. Failure: drop.
7. Apply `SEARCH_MIN_SCORE` if set, sort by score, cut to `limit`.
8. Snippet: Notes use the verified slice (at most 240 characters). Tasks use the first 240 characters of the description, else `null`.

Behavior to know:

- Pre-filtering with denormalized Task metadata makes filters composable with ranking, so a selective filter still returns the best matches inside the filtered set. The re-check on the live record guarantees no false positives.
- False negatives are possible only while metadata refresh or index lag is pending (seconds, or until reconcile if a refresh failed). Reconcile detects metadata drift through `metadata_hash`.
- Excluding stale hits means a note edited seconds ago may disappear from AI Search until it is re-indexed. If indexing failed, it stays hidden until retry or reconcile. `GET /api/search/status` exposes the stale count so the UI can say "N items are being updated" (question Q5).

---

### K.6 Tasks list `q` and `status` parameters (Tasks keyword search)

`GET /api/tasks` gains two **optional** query parameters, used only when the 200-task cap may hide tasks from the browser:

```python
async def list_tasks(
    q: str | None = Query(default=None, max_length=100),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    current_user: dict = Depends(get_current_user),
):
    query = {"owner_id": current_user["id"]}
    if q and q.strip():
        pattern = re.escape(q.strip())
        query["$or"] = [{"title": {"$regex": pattern, "$options": "i"}},
                        {"description": {"$regex": pattern, "$options": "i"}}]
    if status_filter:
        query["status"] = status_filter
    cursor = db.tasks.find(query).sort("created_at", -1)    # same sort, same 200 limit
```

- **Absent or empty `q`, and no `status`:** the code path and the response are identical to today. An empty or whitespace-only `q` is treated as absent.
- **Escaped, case-insensitive substring** (`re.escape`) over `title` and `description`, always inside the owner filter. A task with no `description` simply matches on `title`.
- **Combines with the status dropdown correctly with more than 200 tasks:** the page sends `status` together with `q`, so the 200 newest tasks returned already satisfy both conditions. A client-side status filter on top is then a no-op.
- **Limit unchanged:** at most 200 tasks, newest first. When exactly 200 come back, the page says "Showing the 200 newest matches". This is documented in `backend/docs/semantic-search.md`.
- **No text index and no other index.** A scan limited to one owner's documents is acceptable at this size, as the existing list queries already run without an `owner_id` index.
- **Without `q`, the status dropdown keeps its existing behavior:** client-side over the loaded list (also limited by the 200 cap, as today).
- `q` is a query-string value, so unlike AI Search it can appear in access logs. It is short, and this is noted in the docs.


## L. Frontend integration design (no code in this task)

### L.1 Constraints from the existing code

- `apiFetch` passes `signal` through, and an abort surfaces as an `AbortError`, not an `ApiError`.
- No debounce helper, no detail routes, no frontend test runner. `frontend/AGENTS.md` warns that this Next.js version (16.4.6, `cacheComponents` on) differs from older versions, so `node_modules/next/dist/docs/` must be read before frontend work.

### L.2 Mode toggle

Both pages get a two-option toggle labeled **Keyword Search** and **AI Search**. Default is Keyword Search. On the Notes page it looks and behaves as today. On the Tasks page Keyword Search gains the new text field (L.4) beside the unchanged status dropdown. Switching modes keeps the typed text.

### L.3 Notes page (`frontend/app/notes/page.tsx`)

- **Keyword Search:** the existing `search` state and `filtered` computation, untouched.
- **AI Search:** after about 400 ms without typing and at least 3 characters, call `POST /api/search/notes` through a hook (`frontend/lib/useSemanticSearch.ts`). The hook holds one `AbortController` and a request counter, aborting the previous request on a new one and applying a response only if its counter is current, so outdated responses cannot overwrite newer ones.
- Results render with the **existing note card**, in result order, looked up by id in the loaded `notes` array so edit and delete keep working. A result absent from the loaded list (over 200 notes) renders as a read-only card. The snippet shows under the title.
- States: idle hint, loading (previous results dimmed), empty ("No notes matched. Try other words, or switch to Keyword Search."), error banner with the server `detail`, and a notice when status shows stale or failed items.
- On a 503 with an `ai_*` or `search_*` code, show the reason and offer to switch to Keyword Search while keeping the text.
- Copy: "New or edited notes can take a few seconds to appear in AI Search."

### L.4 Tasks page (`frontend/app/tasks/page.tsx`)

- **Keyword Search:** the existing status dropdown (`filterStatus`) stays as it is, and a **new simple text field** is added beside it. They combine with AND.
  - `loadTasks` records whether the list is complete: complete when `GET /api/tasks` returned **fewer than 200** tasks.
  - **Complete list:** filter in the browser (case-insensitive substring of `title` and `description`) and by the dropdown. No request is sent.
  - **Possibly incomplete (exactly 200 returned):** the text field calls `GET /api/tasks?q=...&status=...` (K.6) after a short debounce, with the same abort-and-sequence protection as AI Search. `status` is sent only when the dropdown is not "all". If 200 results come back, the page shows "Showing the 200 newest matches". Clearing the field restores the normal list and the dropdown's existing behavior.
  - No MongoDB text index is used.
- **AI Search:** reveals a query box. The existing status dropdown (`filterStatus`) is reused as the `status` filter, and optional priority and "due before" controls are added. Requests go to `POST /api/search/tasks`. Results render with the existing task row in score order. Switching back restores the normal list and filter.
- Help text: "Tasks with only a short title give less precise AI matches."

### L.5 Global search (later milestone)

A new route `frontend/app/search/page.tsx`, a nav entry in `AppShell.tsx` (`navItems`), calling `POST /api/search`, with grouped results and a type badge. Links go to `/notes?focus=<id>` or `/tasks?focus=<id>`, and those pages scroll to and briefly highlight the record. This needs `useSearchParams`, which must be checked against the Next.js 16 docs (Suspense requirements).

### L.6 Types and display

Add `SearchResult`, `SearchResponse`, `TaskSearchFilters` to `frontend/types/workspace.ts`. Do not display `score` as a percentage. If shown at all, show rank-based wording ("Best match") rather than a threshold.

### L.7 Indexing states in the UI, and verification

The pages read `GET /api/search/status` when the toggle first shows, and again when AI Search is selected.

| Status | AI Search option | Notice |
|---|---|---|
| `ready: false` (`search_not_configured`, `search_unsupported`, `search_unavailable`) | Disabled, with the reason in plain words ("AI Search is not set up yet") | Keyword Search remains fully usable |
| `ready: true`, `indexing_enabled: false` | Enabled | Persistent banner: "Automatic indexing is off. New and edited items are not searchable by AI Search, and results may be incomplete." Shows `indexed` of `total` |
| `ready: true`, `indexing_enabled: true`, `needs_update` or `not_indexed` above 0 | Enabled | "Some items are still being indexed. This usually takes a few seconds." |
| `failed` or `dead` above 0 | Enabled | "N items could not be indexed and are hidden from AI Search until an administrator retries them." (no technical detail) |
| All current | Enabled | No notice |

Stale or unauthorized hits never reach the UI, because the server drops them.

**Verification:** manual checklist (below), `npm run lint`, and `npm run build` (the build runs the TypeScript check). No frontend test runner exists, so none is added in this phase.

Manual checklist:
1. Notes: Keyword Search filters as before. Toggle to AI Search and back keeps the text.
2. Tasks: the status dropdown works as before. The new text field filters, and it combines with the dropdown. With fewer than 200 tasks no request is sent while typing. With 200 tasks the `q` request is used.
3. AI Search on both pages: loading, results with snippets, empty result, and an error (stop the backend) with the Keyword Search offer.
4. Rapid typing shows only the latest results. Switching mode aborts the pending request.
5. Each indexing state in the table above, by changing the backend settings on the scratch environment.
6. Sign in as a second user: only that user's items appear.
7. Edit a note and a task: the item may be missing for a few seconds, then appears. Change a task's status: filters follow with no delay beyond index lag.
8. Layout at mobile width.

---

## M. Security approach

| Threat | Control | Verified by |
|---|---|---|
| Reading another user's data through search | `owner_id` pre-filter inside `$vectorSearch.filter` (and inside the `scan` Mongo query). The index declares the filter field | Isolation tests on both backends and in Atlas integration |
| Client supplies another user | `extra="forbid"`. Owner only from `current_user["id"]` | API tests (422 for `user_id`, `owner_id`) |
| A chunk points at someone else's source | Source loaded with `{_id, owner_id}`, then `doc["owner_id"]` compared again | Forged-chunk test |
| Stale or deleted content shown | Hash and offset verification, deleted sources dropped | Stale, offset and delete tests |
| Cross-owner delete or refresh | Indexer deletes and refreshes are scoped by `owner_id` and source id | Scoped-write tests |
| Query or content in logs | POST bodies, no query logging, `log_event` fields limited to counts, durations, codes | Log-capture tests |
| Cost or abuse | Per-owner rate limit, 500-character query, limit 20, Phase 1 bounds | Rate-limit tests |
| Operator tools reachable over HTTP | CLI only. Test asserts the route set | Route-set test |
| Accidental production use in tests | Scratch URI only from `SEARCH_TEST_MONGODB_URI` in the process environment, no `.env` loading, refusal when the cluster contains the application's database name, `test_search_` database prefix, drop only what the run created | Fixture guard tests |
| Index drift (a filter field missing from the index) | Readiness compares the live index definition with the required one. Unit test compares pipeline and definition | Readiness and definition tests |
| Gemini sees text | Accepted in Phase 1 (`store=false`). Documented | Docs |

---

## N. Search quality and evaluation

- **Chunk-level retrieval, source-level results:** retrieve chunks, deduplicate to one result per source with the best valid chunk.
- **Top-K:** `limit` default 10, maximum 20, chunk over-fetch 5x (at most 100).
- **Ranking:** descending score. For unified search, one ranking across types. If Tasks systematically outscore Notes, add a per-type adjustment from the evaluation data.
- **Low-relevance queries:** vector search always returns nearest neighbors, so `SEARCH_MIN_SCORE` filters weak ones. It stays unset until calibrated.

### Evaluation strategy (`scripts/search_eval.py`, manual, uses your key)

**Data.** `backend/tests/fixtures/search_eval/` has a synthetic corpus (about 30 notes and 20 tasks across several themes such as machine learning, web development, documentation, health, travel), and a labeled query file. No real user data, and the corpus is committed.

**Query classes**, each with several queries: paraphrase with no shared words; same words as the target; abbreviations and jargon ("ML", "NN"); broad topic; specific fact in a long note (tests chunking); short title-only Task queries; queries mixing Task filters with a topic; and **negative** queries with no relevant item.

**Runs.** The same corpus and queries are embedded and ranked in memory at **768**, **3072**, and optionally **1536**, with identical chunking and `cosine` scoring, using the real `EmbeddingService` (so exactly what production will do). The script prints the number of Gemini calls first and asks for confirmation.

**Metrics** per dimension and per query class: recall at 5, MRR at 10, nDCG at 10, and for negatives the highest score seen and the fraction of queries returning anything above each candidate threshold.

**Comparison.** The report lists, for every query, the rank of the first relevant item at each dimension, highlights queries where they differ, and gives paired differences. The report states the corpus size and that a small synthetic set gives limited statistical confidence. It does not state that the dimensions are equivalent. If 768 is materially worse in a query class you care about, the work stops and I ask you before indexing real data (Requirement 14.5).

**Threshold.** From the negative and positive score distributions at 768, choose the lowest `SEARCH_MIN_SCORE` that keeps at least 90% of the unthresholded recall at 5 and removes at least 80% of the negative-query hits. Record the numbers. Re-run after any change to the model, dimension, chunk constants, input format or `INDEXING_VERSION`.

**Optional real-data spot check.** You may write 10 to 20 queries about your own notes in a local file kept outside the repository, and the script reports the top results for you to judge by eye. The file and the output are not committed or logged.

---

## O. Testing strategy

Unit tests live in `backend/tests/search/` and use mocked Gemini responses (the Phase 1 `FakeProvider` and fake embedding service) with in-memory repositories. They run in the default `pytest` command with no key and no database.

| Area | Tests |
|---|---|
| Query embedding | Called once with the trimmed query. The sent text matches the Phase 1 format. No `task_type`. `output_dimensionality == 768` on the SDK call. Dimension mismatch raises. Unset dimensions give `search_not_configured` |
| Document embedding | One `embed_document` per chunk, title always passed, chunk 0 carries tags, `output_dimensionality == 768`, `EmbeddingResult.dimensions` asserted |
| Note chunking | Single chunk at or under 1,800. Heading kept with its paragraph. Packing near 1,200. Hard max. Overlap only for in-paragraph cuts, at most 150. Offsets and `core_hash` reproduce the core text exactly. Tail merge. Determinism. CRLF and Unicode. Deterministic `_id` and ordering |
| Task input | Title-only gives `text == title`. Description used. Status, priority and due date never in the input. Blank description. Over-limit description |
| Hashing and versions | Stable, tag-order-insensitive. Changes with title, content, tag, model, dimension or `indexing_version` |
| Vector storage | Repository contract tests on the in-memory fake, and on the scratch cluster when available: idempotent upsert on `_id`, owner-scoped reads and deletes, `float32` round trip, metadata refresh |
| Ranking | `ScanVectorStore` with hand-made vectors: order, `(1 + cos) / 2`, top-k, model filter, size guard. Plus pipeline unit tests for `AtlasVectorStore` |
| **User isolation** | (1) Scan backend: identical vectors under owners A and B, each search returns only its own. (2) API: two signed-in users, each sees only their data on all three search endpoints and the status endpoint. (3) Forged chunk with the wrong `owner_id` is dropped at verification. (4) Chunk for a deleted source is dropped. (5) Indexer delete, refresh and prune are scoped by owner. (6) Atlas integration: real `$vectorSearch` with identical vectors under two owners returns only the caller's. (7) The pipeline's filter fields are all declared in the index definition. (8) `owner_id` stays a `str` in chunk, state and queries |
| Snippet verification | Valid chunk gives a snippet. Content edited after indexing is excluded. Offsets out of range excluded. `core_hash` mismatch excluded. Deleted source excluded. Task description change excluded |
| Dedup and filters | Many chunks of one note collapse to one result. Task status, priority and due filters appear in the pipeline and are re-checked on live records. A status change updates chunk metadata with zero Gemini calls. Unified search with Task filters runs two queries and merges |
| Sync | Create, edit text, edit metadata only, delete, for Notes and Tasks: embed calls and chunk and state rows as specified, no duplicates after repeats, no CRUD failure when Gemini fails, hooks are no-ops when disabled, unconfigured or not ready. Route tests monkeypatch `get_db` with a small in-memory fake |
| Failure and retry | Rate limit and quota recorded with codes, attempts, backoff schedule, `dead` after the maximum, no provider text stored. A process "crash" (state not written) is repaired by reconcile |
| Backfill and reconcile | Paging, resume, zero embed calls on rerun, dry run, throttling with a fake clock, early abort on quota or auth, every drift class in J detected and repaired, metadata drift repaired without Gemini, prune |
| No startup side effects | Importing and starting the app creates no index, collection or embedding, and `connect_to_mongo` contains no search-index call (module inspection) |
| Unsupported configuration | Not set up, wrong index dimension, missing filter field, index not queryable, `$vectorSearch` rejected: each returns the right 503 code and **never scans**. `scan` backend refuses without explicit setting and above its limit |
| API authentication and validation | 401 on all four endpoints. 422 on empty, whitespace, 501-character query, limit 0 and 21, unknown fields, bad dates, due filter on notes |
| Empty and no-result | Nothing indexed, below minimum score, all filtered out: 200 with empty `results` |
| Gemini failures | Not configured, rate limit, quota, timeout propagate through the Phase 1 handler. No database write on a failed search |
| Rate limit | 31st query in a minute gives 429 with `Retry-After`. One user's limit does not affect another's |
| Privacy | Log capture over every scenario contains no query, note text, title or vector values |
| Route set | OpenAPI paths equal the previous set plus the four search routes |
| Backend regression | The existing 219 tests unchanged. New tests with a fake `get_db`: Notes and Tasks create, update, delete and list return the same shapes and status codes with hooks disabled, and with hooks enabled and indexing failing. `GET /api/tasks` without `q` is byte-for-byte the same payload |
| Tasks keyword `q` | Case-insensitive substring of title and description, regex characters escaped (`.*`, `(`), owner-scoped (another user's matching task is never returned), `max_length` 100 enforced, same sort and 200 cap, no index created (module inspection), response shape unchanged |
| Typed filters | The pipeline contains `due_at` as `datetime`, `has_due_date` as `bool`, `status` and `priority` as `str` (type assertions on the generated pipeline). `parse_due_date` handles valid, empty, invalid and out-of-range strings. The stored `due_at` and the live revalidation agree on the same inputs |
| Indexing status | Status endpoint counts for indexed, not indexed, needs update (content and Task metadata), failed, dead. Owner-scoped. Returns 200 with `ready: false` when not set up. Reports `indexing_enabled` correctly. Never calls Gemini |
| Operator tools | Dry run by default and no writes. `--apply` plus wrong typed confirmation aborts. No TTY without `--yes` refuses. Target host and database name printed without credentials. No app, hook or test imports the scripts |
| Permissions documentation | A test reads `backend/docs/semantic-search.md` and checks it contains the corrected `readWrite` and Project role statements and the instruction to test on the scratch cluster |
| Frontend | Manual checklist (L.7), `npm run lint`, `npm run build` |

### Atlas integration tests (real Vector Search, synthetic data only)

- **Environment:** the **separate Atlas project and cluster you will provide**, used only for tests (Free is enough within its 3-index quota), with its own database user and IP allow list. `SEARCH_TEST_MONGODB_URI` is **mandatory** for these tests and is exported in your shell for the run. The fixtures read it only from the process environment. They never fall back to `MONGODB_URI`, never load `.env` or `.env.local`, and never import the application settings.
- **Guards** (`tests/search/integration/guard.py` and its conftest, no app imports): tests carry `@pytest.mark.atlas_vector` and are skipped when `SEARCH_TEST_MONGODB_URI` is unset. When it is set, the guard (1) parses the scratch hostnames without any DNS lookup (`mongodb://` and `mongodb+srv://`, several hosts, userinfo and ports handled), (2) refuses if any scratch hostname equals a hostname of the application's cluster, taken from the original process-environment `MONGODB_URI` captured by `tests/conftest.py` before it installs its dummy value, and from the optional comma-separated `SEARCH_TEST_FORBIDDEN_MONGODB_HOSTS`, which you should set to your production cluster hostname because I cannot read it from `.env`, (3) refuses if the cluster already contains a database named like the application's (`expert_assistant`, or the environment's `MONGODB_DB_NAME`), checked by listing database names only, (4) creates only `test_search_<random>`, and (5) drops only that database. The scratch user therefore needs privileges to list databases. Network-free unit tests cover every refusal rule, including URI parsing edge cases.
- **Data:** tiny synthetic vectors with no Gemini call and no real text.
- **Verifies:** first the **actual permissions** of a user with the database role `readWrite` (create, list, update, drop a search index), then ordering, pre-filtering by `owner_id`, `source_type`, `embedding_model`, `status`, `priority`, `due_at` (typed date range) and `has_due_date` (boolean), cross-owner isolation with identical vectors, `limit` versus `numCandidates`, index lag handling, `queryVector` list form, the field that reports "queryable", and the exact error produced when `$vectorSearch` is unsupported. Everything uses tiny synthetic vectors.
- **If the scratch cluster is not available:** the suite is skipped with a message naming `SEARCH_TEST_MONGODB_URI`, unit tests still cover pipeline construction, isolation logic and error mapping with mocks, and the final report lists the integration suite as **not run**.

---

## P. Dependencies and configuration

**Dependencies:** none new. `pymongo` 4.15.3 (`SearchIndexModel`, `Binary.from_vector`), `numpy` 2.3.5 (already pinned), the Phase 1 `google-genai` layer, and FastAPI `BackgroundTasks`. Tests use the existing pytest and pytest-asyncio.

**New settings (all optional, safe defaults):**

```python
SEARCH_VECTOR_BACKEND: Literal["atlas", "scan"] = "atlas"
SEARCH_VECTOR_INDEX_NAME: str = "search_chunks_vector_768_v1"
SEARCH_AUTO_INDEX: bool = False
SEARCH_MIN_SCORE: float | None = None          # 0..1, set only from evaluation
SEARCH_MAX_QUERIES_PER_MINUTE: int = 30        # 1..600
SEARCH_SCAN_MAX_CHUNKS: int = Field(500, ge=1, le=2000)
SEARCH_INDEX_MAX_ATTEMPTS: int = 5
```
`INDEXING_VERSION` is a code constant, not a setting. `.env.example` shows `GEMINI_EMBEDDING_DIMENSIONS=768`.

---

## Q. Risks and unresolved questions

### Risks

| Risk | Mitigation |
|---|---|
| Atlas Vector Search may be unavailable, or the index cannot be created by the app's DB user | Verification checklist E.3, Atlas UI creation path, clear 503 codes, Qdrant contingency E.5 |
| Free-tier limits (3 indexes, 0.5 GB, 100 ops/s, 10 GB transfer per week) | One shared index, 768-dimension `float32` BinData |
| 768 dimensions may retrieve worse than 3072 on some queries | Measured in the evaluation, and work stops for your decision if it is materially worse |
| Pre-filter metadata on Task chunks can lag the Task | Live re-check prevents wrong results. Metadata refresh plus reconcile `metadata_hash` corrects drift |
| Excluding stale hits hides recently edited items until re-indexed | Status endpoint and UI notice. Reconcile repairs |
| In-process background tasks are lost on restart | Idempotent reconcile and recorded failure state |
| Error mapping for "unsupported" depends on provider error text | Isolated in one function and verified on the scratch cluster |
| Date-range and boolean vector filters behave as documented | Confirmed in the scratch integration tests before any production index exists |
| Title-only tasks give weak embeddings | Documented in docs and UI. No schema change in this phase |
| Chunk-size or input-format changes silently re-embed everything | `indexing_version` and `chunk_hash` detect it, and dry run reports the cost first |
| Next.js 16 differences | Read the bundled docs before frontend work |

### Decisions now closed

All earlier questions are closed: Tasks `q` (Q10), status counts (Q11), names (Q7b), scratch safety, and the implementation scope. Part A is approved. Parts B and C each need your explicit approval.

### Remaining risks to keep in view

- The error-text mapping for "unsupported", the `$lookup` aggregation behavior, typed date filters and index permissions are written against MongoDB's documentation and are **unverified until Part B** on the scratch cluster.
- With more than 200 tasks, the status dropdown without a keyword still filters only the loaded 200, as it does today.
- Part A cannot show that real `$vectorSearch` works. Only Part B can.

---


## R. Operator runbook (summary, full text goes to `backend/docs/semantic-search.md`)

You run every step in this section. I do not run any of it against your configured database.

### R.1 Rehearse on the scratch cluster

1. Export `SEARCH_TEST_MONGODB_URI` in your shell. Run `cd backend && .venv/bin/python -m pytest -m atlas_vector -q`. It tests permissions first, then isolation and filters.
2. Rehearse the full flow with the real app against the scratch cluster, using synthetic users and notes. In a **separate shell** start the backend with environment overrides, which take priority over `.env` files: `MONGODB_URI="<scratch uri>" MONGODB_DB_NAME=expert_assistant_scratch GEMINI_EMBEDDING_DIMENSIONS=768 SEARCH_AUTO_INDEX=true uvicorn app.main:app --port 8001`. Because `MONGODB_DB_NAME` is not `expert_assistant`, this is also not the production database name.
3. On that scratch database run `search_setup.py` (dry run, then `--apply`), create synthetic users and items through the UI or API, run `search_sync.py backfill` (dry run, then `--apply`), search, and check `GET /api/search/status`.
4. Check the permissions result from the integration test (Requirement 18.3). Only then plan production.

### R.2 Production rollout (manual, in this order)

1. Task 0 checks on the production cluster (E.3).
2. `search_setup.py status`, `print-definition`. Review. Then `create-indexes --apply`, then `create-vector-index --apply` (or create it in the Atlas UI from the printed definition). Wait until queryable.
3. `search_sync.py backfill` (dry run, review expected Gemini calls), then `backfill --apply --max-per-minute 30`.
4. Open AI Search, confirm results and `GET /api/search/status`, then sign in as a second user to confirm isolation.
5. **Enable automatic indexing:** in `backend/.env` set `SEARCH_AUTO_INDEX=true` and restart. Create, edit, change the status of, and delete a note and a task, then check status and search.
6. **Disable it:** set `SEARCH_AUTO_INDEX=false` and restart. Existing results keep working, new and edited items stop being indexed, and the UI shows the "indexing is off" banner. Run `reconcile --apply` after re-enabling to catch up.

### R.3 Recovery and rollback

See the table in J.2.
