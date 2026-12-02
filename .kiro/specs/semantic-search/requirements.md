# Requirements: Phase 2, Semantic Search for Notes and Tasks (revision 4, final)

Status: **APPROVED to implement Part A only (code-only, offline).** Parts B and C need your separate approval.

Revision 4 adds your last adjustments: the optional `q` (and `status`) parameters on `GET /api/tasks`, status counts by database aggregation over unique sources, confirmed names, stronger scratch-cluster safety checks, and Part A as strictly offline development. Revision 3 added: a keyword box on the Tasks page, approved typed Task filter metadata, indexing-status visibility, a separate scratch Atlas cluster configured through `SEARCH_TEST_MONGODB_URI`, `SEARCH_AUTO_INDEX=false` by default with documented enabling, manually run setup and sync tools with confirmation, approved collection and index names, the full testing list, corrected MongoDB permission documentation, and a gate that separates code-only work from anything that touches MongoDB.

## Introduction

This phase lets signed-in users find their own Notes and Tasks by meaning, using natural-language queries, and combine that with explicit structured filters. It reuses the Phase 1 Gemini layer (`backend/app/services/gemini/`) and adds chunking, a shared vector collection, an Atlas Vector Search backend, synchronization, reconciliation, search APIs, and the frontend changes.

Baseline facts (verified in the repository, see `design.md` section C):

- Notes and Tasks are owned by `owner_id`, a **string** equal to `str(user._id)`. `get_current_user` returns it as `current_user["id"]`, and every existing query filters on it.
- Notes are plain text: `content` at most 10,000 characters, `title` at most 160, `tags` a list of free strings.
- Tasks have `title` (at most 160), optional `description` (at most 2,000), `status`, `priority`, and `due_date` (a string). The Tasks form has no description input. The schema already contains `description`, so no schema change is needed.
- `GET /api/tasks` (`list_tasks` in `routers/tasks.py`) takes **no parameters** and returns at most **200** tasks, newest first. The Tasks page loads that list into state, and its only filter is a client-side status dropdown. There is **no text search** on the Tasks page today. The Notes page has a client-side keyword box.
- The app has no durable job system. Celery and Redis are installed but unconfigured.
- Phase 1 `EmbeddingService` already sends `output_dimensionality` when `GEMINI_EMBEDDING_DIMENSIONS` is set, for both `embed_query` and `embed_document`, and rejects a response whose length differs.
- The database is hosted on Atlas, judged from the `mongodb+srv://` and `mongodb.net` classification in Phase 0. The tier, server version, remaining index quota and database-user privileges cannot be determined from code and are verified manually in Task 0.

### Glossary

- **Chunk**: one embeddable piece of a Note, or the single piece of a Task.
- **Chunk document**: one record in `search_chunks` holding a vector, identifiers, hashes and typed Task filter metadata, never note or task text.
- **Index state**: one record per source in `search_index_state`.
- **Source**: a Note or a Task.
- **Backend**: the component that ranks vectors. `atlas` runs `$vectorSearch`. `scan` is restricted (Requirement 7).
- **AI Search**: the user-facing name of semantic search.
- **Relevance score**: a relative similarity number, not a probability.
- **Indexing version**: an integer in code that changes whenever chunking or embedding-input rules change.
- **Scratch cluster**: a separate Atlas project and cluster used only for tests with synthetic data.

---

## A. Functional requirements

### Requirement 1: Notes AI Search

1. WHEN an authenticated user posts a query to the notes search endpoint, THE system SHALL return that user's Notes ranked by semantic similarity of the query to Note chunks.
2. THE ranking SHALL NOT depend on exact keyword matches.
3. THE results SHALL contain at most one entry per Note, scored by its best valid chunk.
4. EACH result SHALL include the Note id, title, a verified snippet, tags, the relevance score and timestamps.

### Requirement 2: Tasks AI Search with composable, typed structured filters

1. WHEN an authenticated user posts a query to the tasks search endpoint, THE system SHALL return that user's Tasks ranked by semantic similarity of the query to the Task's embedded text.
2. THE system SHALL support these explicit structured filters, and only these in this phase: `status` (any of), `priority` (any of), due date (`due_before`, `due_after`, `has_due_date`), and source type (`note`, `task`, on the unified endpoint).
3. **EVERY structured filter SHALL be applied inside the Atlas `$vectorSearch` query** (pre-filter), so the top results come from the filtered set.
4. THE filter values SHALL be correctly typed: `status` and `priority` as strings from the existing literals, `source_type` as a string, `due_before` and `due_after` as BSON dates (UTC), and `has_due_date` as a boolean. The query SHALL NOT send dates as strings or rely on string comparison.
5. THE Task chunk SHALL store the same filter fields with the same types: `status` (string), `priority` (string), `due_at` (BSON date, UTC midnight of the Task's `due_date`, absent when the Task has no valid due date), and `has_due_date` (boolean).
6. **AFTER retrieval, EVERY filter SHALL be revalidated against the live Task record**, using the same parsing function that produced `due_at`, and a hit that fails SHALL be dropped.
7. Due-date filters apply to Tasks only. A due-date filter sent to the notes endpoint SHALL be rejected with 422.
8. THE system SHALL NOT embed `status`, `priority`, `due_date` or completion state into the embedding text.
9. THE system SHALL NOT interpret dates, priority or status written in the query text. Natural-language interpretation is out of scope.
10. EACH result SHALL include the Task id, title, a verified snippet (the description when present), status, priority, due date and the relevance score.
11. THE Task embedding text SHALL use only existing Task fields (`title`, `description`). THE system SHALL NOT add a Task field or change the Task schema, and the documentation SHALL state that title-only tasks give weaker semantic matches.

### Requirement 3: Unified search

1. THE system SHALL provide one endpoint that searches Notes and Tasks together and returns one ranked list, each result marked with its `type`.
2. THE caller SHALL be able to choose `note`, `task` or both, and to apply Task filters to the Task part only.
3. Notes and Tasks SHALL share one collection and one vector index.
4. WHEN Task filters are supplied together with both types, THE system SHALL run one vector query per type and merge the results, instead of relying on an `$or` filter.

### Requirement 4: Embeddings, dimensions and versioning

1. THE system SHALL generate every document embedding through `EmbeddingService.embed_document(text, title=...)` and every query embedding through `EmbeddingService.embed_query(query)`. It SHALL NOT create another Gemini client or duplicate embedding logic.
2. THE Phase 1 formats `title: {title} | text: {content}` and `task: search result | query: {query}` SHALL be preserved, and `task_type` SHALL NOT be passed.
3. THE dimension SHALL be **768**, configured as `GEMINI_EMBEDDING_DIMENSIONS=768`. Document and query embeddings SHALL use the same configured value.
4. THE search layer SHALL refuse to index or search (`search_not_configured`) when `GEMINI_EMBEDDING_DIMENSIONS` is unset, and SHALL verify that every `EmbeddingResult.dimensions` equals the configured value.
5. EVERY chunk document and index-state document SHALL store `embedding_model`, `embedding_dimensions` and `indexing_version`.
6. THE documentation SHALL state that changing the dimension or model requires re-embedding every chunk and rebuilding the vector index under a new name.
7. THE system SHALL NOT claim that 768 dimensions give the same retrieval accuracy as 3072. The evaluation (Requirement 14) measures the difference.
8. THE system SHALL embed one chunk per Gemini call, as Phase 1 requires.

### Requirement 5: Note chunking

1. A Note whose body is at most 1,800 characters SHALL produce exactly one chunk.
2. A longer Note SHALL be split at, in order of preference: Markdown-style heading lines (`#`), blank-line paragraph boundaries, sentence boundaries, then word boundaries.
3. THE chunker SHALL aim for about 1,200 characters, SHALL NOT exceed 1,800 characters of core text, and SHALL merge a trailing fragment under 200 characters into the previous chunk.
4. WHEN a cut falls inside a paragraph, THE next chunk SHALL start with the preceding sentence or sentences, at most 150 characters. No overlap SHALL be added at paragraph or heading boundaries.
5. EVERY chunk SHALL be embedded with the Note's title. The first chunk SHALL also carry the Note's tags.
6. EACH chunk SHALL record `chunk_index`, `chunk_count`, `[char_start, char_end)` of its core text within the normalized `content`, and `core_hash`, the hash of that core slice.
7. THE chunker SHALL be deterministic.
8. THE chunk identifier SHALL be deterministic: `"{source_type}:{source_id}:{chunk_index}"`.

### Requirement 6: Task embedding input

1. THE embedding title SHALL be the Task `title`, and the embedding text SHALL be the Task `description` when non-blank, otherwise the `title`.
2. A Task SHALL produce exactly one chunk, with id `"task:{source_id}:0"`.
3. `category_id` SHALL NOT be embedded.

### Requirement 7: Vector backend, collection, index and setup

1. THE production backend SHALL be MongoDB Atlas Vector Search (`$vectorSearch`), subject to the verification in Task 0.
2. THE collection SHALL be **`search_chunks`** and THERE SHALL be **one shared vector index** for Notes and Tasks, with vectors stored as BSON binary `float32`. (Both approved.)
3. THE system SHALL NOT store note or task text, titles, tags or snippets in `search_chunks` or `search_index_state`. Task chunks SHALL store the typed filter metadata of Requirement 2.5.
4. THE system SHALL NOT add embedding fields to `notes` or `tasks`.
5. THE vector index SHALL declare as filter fields every field used in a pre-filter: `owner_id`, `source_type`, `embedding_model`, `status`, `priority`, `due_at`, `has_due_date`.
6. **Index creation SHALL be an explicit setup operation, run manually by you.** THE application SHALL NEVER create, update or drop any search or vector index, or any index on the new collections, during startup, from a request handler, or from a background task.
7. THE `scan` backend SHALL NOT be the default and SHALL NOT be a silent fallback. It is allowed only for unit tests, isolated development, and datasets below a strict configurable limit (`SEARCH_SCAN_MAX_CHUNKS`, default 500, maximum 2,000), and requires `SEARCH_VECTOR_BACKEND=scan`.
8. WHEN the Atlas backend is selected and cannot be used, THE system SHALL return a clear 503 and SHALL NOT scan: `search_unsupported`, `search_not_configured` or `search_unavailable` (design E.4).
9. BOTH backends SHALL return scores on the same 0 to 1 scale, `(1 + cosine) / 2`.
10. IF the deployment cannot support Atlas Vector Search, THEN the project SHALL stop and evaluate Qdrant (design E.5) before any other backend work. Qdrant SHALL NOT be evaluated or implemented otherwise.

### Requirement 8: Synchronization and indexing status

1. THE system MAY use FastAPI `BackgroundTasks` to index after the HTTP response, and SHALL NOT assume they are durable. Short eventual-consistency delays are accepted.
2. WHEN a Note or Task is created, THE system SHALL schedule indexing.
3. WHEN a Note's `title`, `content` or `tags`, or a Task's `title` or `description`, change, THE system SHALL schedule re-embedding.
4. WHEN a Task's `status`, `priority` or `due_date` change, THE system SHALL schedule a **metadata-only refresh** of that Task's chunk (no Gemini call).
5. WHEN a Note or Task is deleted, THE system SHALL schedule removal of its chunks and state.
6. Existing endpoints SHALL keep their request shapes, response shapes and status codes. Scheduling SHALL never delay or fail a CRUD response.
7. Indexing SHALL be idempotent: it re-reads the current source, compares hashes, and skips chunks whose `chunk_hash`, model, dimensions and `indexing_version` are unchanged. Deterministic chunk ids prevent duplicates.
8. THE index state SHALL hold enough metadata to detect incomplete, stale and failed indexing (`source_content_hash`, `source_updated_at`, `expected_chunk_count`, `metadata_hash`, model, dimensions, `indexing_version`, `status`, `attempts`, `last_error_code`, `next_attempt_at`).
9. IF indexing fails after the Phase 1 bounded retries, THEN THE system SHALL record the failure with a safe error code and a next-attempt time, and SHALL NOT retry in an unbounded loop.
10. **Failed indexing SHALL be detectable**: the status endpoint (Requirement 10.9) reports failed and needs-update counts, and `scripts/search_sync.py reconcile` reports every failed or drifted source.
11. **Retry and reconciliation SHALL be supported** through `scripts/search_sync.py` (`reconcile --apply`, `backfill --retry-failed`) and through the next edit of the source.
12. THE hooks SHALL do nothing when `SEARCH_AUTO_INDEX` is false, when Gemini is not configured, or when search setup is not complete.
13. **`SEARCH_AUTO_INDEX` SHALL default to false.** THE documentation SHALL give the exact procedure to enable it: verify indexing and search on the scratch environment first, then run production setup and backfill manually, then set the flag and restart. It SHALL also give the procedure to disable it again.
14. THE system SHALL NOT trigger bulk embedding generation at application startup.

### Requirement 9: Backfill, reconciliation and operator tools

1. THE project SHALL provide `scripts/search_setup.py` and `scripts/search_sync.py` (`backfill`, `reconcile`, `prune`), implemented as thin command-line wrappers over library code in `app/services/search/`. **You run them manually.** No application code, hook, startup path or scheduler SHALL call them. Tests SHALL exercise the library code and each script's `run()` function with fakes only, and SHALL never invoke `main()` or connect to any database. I SHALL NOT run them against your configured database or any cluster.
2. **EVERY command that writes SHALL default to a dry run or report**, SHALL require an explicit `--apply`, and SHALL then print the target host and database name (never credentials) and the planned counts and ask for typed confirmation. It SHALL refuse to run non-interactively unless `--yes` is also given.
3. `backfill` SHALL process each collection in `_id` order pages, resume from a saved position, and cap Gemini usage with a concurrency limit and a requests-per-minute limit.
4. `reconcile` SHALL detect, per source: no state, changed `source_content_hash`, changed `metadata_hash`, different model, dimensions or `indexing_version`, an incomplete chunk set, orphaned chunks or state, and failed states due for retry. Without `--apply` it reports and makes no write and no Gemini call.
5. Metadata drift repairs SHALL need no Gemini call.
6. ALL commands SHALL be idempotent, bounded in retries, resumable, and SHALL stop early (saving position) on authentication failure, quota exhaustion, missing configuration, or a run of consecutive failures.
7. ALL commands SHALL print progress per page and a final summary.
8. `prune` SHALL delete chunks and states whose source no longer exists.
9. THE documentation SHALL include dry-run instructions, the confirmation steps, how to read the progress output, and recovery instructions for every abort reason, an interrupted run, failed sources, and a full rollback.
10. THE commands SHALL NOT be exposed as HTTP routes.

### Requirement 10: Search API

1. THE system SHALL add `POST /api/search/notes`, `POST /api/search/tasks`, `POST /api/search` and `GET /api/search/status`, in a new router following the existing `prefix="/api/..."` convention.
2. Search requests SHALL be POST with a JSON body, so query text does not appear in URLs or access logs.
3. `query` SHALL be trimmed and 1 to 500 characters. `limit` SHALL default to 10 and be 1 to 20. Unknown fields SHALL be rejected with 422.
4. THE endpoints SHALL NOT paginate.
5. EVERY endpoint SHALL require `get_current_user`. The owner SHALL come only from the authenticated user. A client-supplied `user_id` or `owner_id` SHALL be rejected as an unknown field.
6. WHEN nothing qualifies, THE response SHALL be 200 with an empty `results` list.
7. THE errors SHALL use the existing `{"detail": "<string>"}` shape, with `code` where the Phase 1 handler or the search handler provides it.
8. THE system SHALL return 429 with `Retry-After` when one user exceeds `SEARCH_MAX_QUERIES_PER_MINUTE`.
9. `GET /api/search/status` SHALL return, for the caller only: whether the backend is ready (with a reason code when not), whether automatic indexing is enabled, an `approximate` flag, and per source type the counts `total`, `indexed`, `not_indexed`, `needs_update`, `failed`, and `dead`. Counts SHALL represent **unique source Notes and Tasks, never chunks**, and SHALL be computed with database count and aggregation queries, **not by loading documents into application memory**. `needs_update` means the source's `updated_at` is newer than the `source_updated_at` recorded in its index state. IF the exact aggregation cannot complete (timeout or error), THEN the response SHALL set `approximate: true`, SHALL give the simple counts it could obtain, and SHALL use `null` for counts it could not compute. It SHALL never fail only because search is not set up.

### Requirement 11: Security, multi-tenancy and snippet verification

1. EVERY vector query SHALL pre-filter on the authenticated user's `owner_id` inside the query itself, using the exact string type the application stores.
2. THE vector index definition SHALL declare every pre-filter field, and a test SHALL compare the pipeline's filter fields with the generated definition.
3. AFTER retrieval, THE system SHALL load each hit's source with `{_id: source_id, owner_id: <authenticated owner>}`, SHALL re-check that the loaded `owner_id` equals the authenticated owner, and SHALL drop any hit whose source is missing or owned by someone else.
4. BEFORE returning a result, THE system SHALL verify against the live source: ownership, `source_content_hash`, and for Notes the chunk offsets and `core_hash`, and for Tasks the structured filters (Requirement 2.6). A hit failing any check is **stale** or invalid and SHALL be ignored, as SHALL hits for deleted sources. **No stale or unauthorized result SHALL be returned.**
5. Snippets SHALL be cut only from the live source after those checks, at most 240 characters.
6. THE system SHALL NOT return or log query text, note or task text, vectors or keys.
7. THE Phase 1 handler and `get_current_user` SHALL be reused unchanged.

### Requirement 12: Search quality

1. THE system SHALL retrieve at chunk level, then deduplicate to one result per source, keeping the best valid chunk.
2. THE system SHALL fetch more chunks than `limit` (five times, at most 100).
3. THE system SHALL support an optional minimum score (`SEARCH_MIN_SCORE`), unset by default and set only from evaluation results.
4. THE API and UI SHALL NOT present scores as probabilities, confidence or percentages.

### Requirement 13: Frontend

1. THE Notes and Tasks pages SHALL each get a **Keyword Search / AI Search** toggle, defaulting to Keyword Search.
2. On the Notes page, Keyword Search SHALL remain the existing client-side filter, unchanged.
3. On the Tasks page, Keyword Search SHALL add a simple text field and SHALL **preserve the existing status dropdown**. The text field and the status dropdown SHALL combine (both must match). See Requirement 17.
4. AI Search SHALL call the new endpoints with debouncing, cancellation of outdated requests, loading, empty and error states, snippets, and links back to the original record. On the Tasks page it SHALL reuse the status dropdown as the `status` filter.
5. THE UI SHALL read `GET /api/search/status` and behave as follows:
   - **Not ready** (setup not done, unsupported, index not queryable, dimensions unset): the AI Search option is disabled with the reason, and Keyword Search remains fully usable.
   - **Ready, automatic indexing disabled**: AI Search works over what is already indexed, and the page shows a persistent notice that indexing is off, so new and edited items are not searchable and results may be incomplete.
   - **Ready, indexing enabled, items failed or needing update**: a notice shows the counts and that updates can take a few seconds, or that failed items will be retried by an administrator.
   - **Approximate counts** (`approximate: true`): every count is labeled "approximately" and a count that is `null` is shown as "unknown".
6. WHEN AI Search returns an error, THE page SHALL show the reason and offer Keyword Search without losing the user's text.
7. No frontend code is written in the specification task, and none before Part A of `tasks.md` reaches it.

### Requirement 14: Evaluation

1. THE project SHALL include a synthetic evaluation corpus and labeled queries with no real user data.
2. A manual command, run by you, SHALL run it through the real embedding service at 768 and 3072 (optionally 1536), and report recall at 5, MRR at 10, nDCG at 10, per-query-class results, and the false-result rate on queries with no relevant item.
3. THE report SHALL list queries whose rank differs between dimensions, SHALL NOT state that the dimensions are equivalent, and SHALL say that a small synthetic set gives limited statistical confidence.
4. `SEARCH_MIN_SCORE` SHALL be chosen only from these results.
5. IF 768 is materially worse on a query class you care about, THEN the work SHALL stop and ask you before indexing real data.

### Requirement 15: Testing

1. THE test plan SHALL include: backend regression tests, user-isolation tests, scratch Atlas integration tests, frontend manual checks, frontend lint, and a frontend production build.
2. **Backend regression tests**: the existing 219 tests keep passing, and new tests show that existing Notes and Tasks endpoints keep their request shapes, response shapes and status codes with hooks enabled and disabled, and that `GET /api/tasks` without `q` is unchanged.
3. **Unit tests** SHALL use mocked Gemini responses and in-memory repositories, need no key and no database, and run in the default `pytest` command.
4. **User-isolation tests** SHALL be explicit (design O), covering the `scan` backend, the API, forged and orphaned chunks, owner-scoped writes, and real `$vectorSearch` on the scratch cluster.
5. **Scratch Atlas integration tests** SHALL run only when `SEARCH_TEST_MONGODB_URI` is set. That variable is **mandatory** for them: when it is missing the tests are skipped and never fall back to any other connection setting. They run against a separate Atlas project and cluster, with synthetic data only.
6. THE integration fixtures SHALL: read the scratch URI only from the process environment; NEVER fall back to `MONGODB_URI`; NEVER load `.env`, `.env.local` or the application's settings; **refuse to run if the scratch cluster hostname equals any hostname of the application's cluster**, taken from the original `MONGODB_URI` value in the process environment (if set) and from the optional `SEARCH_TEST_FORBIDDEN_MONGODB_HOSTS` list; refuse to run if the scratch cluster already contains a database named like the application's (`expert_assistant`, or the environment's `MONGODB_DB_NAME`); create only a database named `test_search_<random>`; and drop only that database afterward. THE tests SHALL NEVER run against the shared application cluster.
7. BEFORE the first index creation anywhere, the scratch cluster SHALL be used to test the actual database-user permissions for creating, listing and dropping a search index (Requirement 18.3).
8. IF no scratch cluster is available, THEN the integration tests SHALL be skipped with a clear reason and reported as not run.
9. Frontend verification SHALL be a written manual checklist (design L.7), `npm run lint`, and `npm run build`.

### Requirement 16: Dependencies, configuration, identifiers

1. THE phase SHALL add no new runtime package. It uses `pymongo` 4.15.3 and `numpy` 2.3.5 (already pinned).
2. THE new settings SHALL have safe defaults so the app starts and every existing endpoint behaves as before with none of them set.
3. THE chunk and state documents SHALL store `owner_id` as the same string the application stores in `notes` and `tasks`. `source_id` SHALL be stored as the source's `ObjectId`. THE system SHALL NOT convert identifiers except to build the deterministic chunk key string, which is derived and never used to look up a source.

### Requirement 17: Tasks keyword search

1. THE Tasks page SHALL gain a simple keyword text field (Keyword Search mode) beside the existing status dropdown, which SHALL stay and keep its behavior.
2. THE field SHALL match case-insensitively against the Task `title` and `description`.
3. WHEN the complete task list is already loaded (`GET /api/tasks` returned fewer than 200 tasks, the existing cap), THE page SHALL filter **client-side** only, combining the text with the status dropdown.
4. WHEN the list may be incomplete (exactly 200 tasks returned), THE page SHALL use the backend. `GET /api/tasks` SHALL accept two **optional** query parameters: `q` (at most 100 characters) matched as an **escaped, case-insensitive substring** of `title` and `description`, and `status` (one of the existing task statuses). Both are applied inside the owner-scoped query, so keyword search combines correctly with the status dropdown even when the user has more than 200 tasks. The existing 200-result limit and newest-first order are kept, and the UI SHALL tell the user when the result count reaches the limit.
5. THE backend change SHALL be additive: WHEN `q` is absent, empty or whitespace-only, and `status` is absent, THE endpoint SHALL behave exactly as today and the response shape SHALL NOT change. An empty `q` SHALL be treated as absent, not as a match-nothing query.
6. THE system SHALL NOT create a MongoDB text index or any other index for this feature in this initial implementation.
7. THE field and the status dropdown SHALL combine in both modes. Without a keyword, the status dropdown keeps its existing client-side behavior over the loaded list. THE documentation SHALL describe the 200-result limit and this behavior.

### Requirement 18: MongoDB permissions documentation

1. THE documentation SHALL state: the MongoDB database role **`readWrite`** provides the `createSearchIndexes` privilege for driver-based index management.
2. THE documentation SHALL state: Atlas UI management of search and vector indexes requires the Atlas project role **Project Data Access Admin** or **Project Search Index Editor**.
3. THE documentation SHALL require testing the actual permissions on the scratch cluster, with the same kind of database user, before the first index creation on any cluster.

---

## B. Non-functional requirements

1. **Latency:** one Gemini embedding call, one vector query, and one source-resolution query per search.
2. **Non-blocking:** all new database and Gemini calls are async.
3. **Storage:** a stored vector at 768 dimensions is 3,072 bytes. A free Atlas cluster has 0.5 GB.
4. **Consistency:** Atlas vector indexes are eventually consistent (seconds), and short delays for background indexing are accepted. Verification at resolution keeps results correct while the index lags.
5. **Privacy:** only vectors, identifiers, hashes and typed Task filter metadata are stored. Query and note text go to Google for embedding, as accepted in Phase 1 (`store=false`).
6. **Compatibility:** Python 3.12, FastAPI 0.141, pymongo 4.15.3 async, Pydantic 2.13, Next.js 16 (see `frontend/AGENTS.md`).
7. **Backward compatibility:** no change to existing routes (except the optional `q` on `GET /api/tasks`), response shapes, cookies, CORS, or the `notes` and `tasks` schemas.
8. **Reversibility:** dropping `search_chunks`, `search_index_state`, `search_backfill_runs` and the vector index removes the feature.

---

## Out of scope

AI Assistant, chat history, RAG, summarization, auto-tagging, task planning, quiz generation, natural-language date, priority or status parsing, searching uploaded documents, BM25 or hybrid ranking, tag filters, any change to Note or Task schemas or to the Tasks form's fields, a message queue or worker, automatic index creation, automatic backfill, an HTTP endpoint that triggers re-indexing, a MongoDB text index, and Qdrant (unless the Atlas gate fails).

---

## L. Acceptance criteria (phase level)

1. With all new settings unset, the app starts, the existing 219 tests plus the new regression tests pass, and nothing is created in the database at startup.
2. `GEMINI_EMBEDDING_DIMENSIONS=768` is documented in `.env.example`. A test proves both embedding paths send `output_dimensionality=768`, and unset dimensions make search return `search_not_configured`.
3. Every chunk and state document records model, dimensions and indexing version.
4. All four search endpoints return 401 without a valid cookie, and 422 when the body contains `user_id` or `owner_id`.
5. User isolation holds on the `scan` backend, in the API tests, and on the scratch cluster with real `$vectorSearch`. A forged chunk with the wrong `owner_id` and a chunk for a deleted source are dropped.
6. A stale chunk, a chunk whose offsets or `core_hash` do not match the live note, and a deleted source are excluded.
7. Every Task filter is present inside the `$vectorSearch` `filter` with the correct types (strings, BSON dates, boolean), is declared in the index definition, and is revalidated on the live Task. Changing a Task's status updates the chunk without a Gemini call.
8. Atlas unavailable or not set up yields 503 with the right code and never a scan. `scan` works only when explicitly selected and under its limit.
9. No search index is ever created outside `scripts/search_setup.py`, and neither script is ever invoked by the app, tests or hooks.
10. Rerunning `backfill` or `reconcile --apply` on unchanged data makes zero Gemini calls. An interrupted run resumes. Every write command defaults to a dry run and requires `--apply` plus confirmation.
11. `GET /api/search/status` reports readiness, indexing enabled, and per-type counts including failed and needs-update, owner-scoped.
12. The unit suite passes with no network, key or database. The scratch integration suite passes on the scratch cluster, or is reported as not run.
13. The evaluation report compares 768 and 3072 without claiming equivalence, and the minimum score cites it.
14. No query text, content or vector appears in logs or responses.
15. The Notes keyword filter is unchanged. The Tasks page has the new keyword field plus the unchanged status dropdown, and `GET /api/tasks` without `q` is unchanged. No text index exists.
16. The UI shows the correct state for not ready, indexing disabled, and failed or pending items.
17. `npm run lint` and `npm run build` pass, and the manual checklist is completed.
18. The documentation contains the corrected permissions text, the dry-run and recovery instructions, and the procedure to enable and disable `SEARCH_AUTO_INDEX`.
