# Tasks: Phase 2, Semantic Search for Notes and Tasks (revision 4, final)

Status: **Part A approved and in progress. Parts B and C are not approved.** Tasks marked `[x]` are done.

## How this plan is organized

| Part | What it is | Who runs it | Touches MongoDB data or indexes? | Gemini calls? |
|---|---|---|---|---|
| **Task 0** | Manual pre-implementation verification gate | You | Atlas UI read-only checks | No |
| **Part A** | Code implementation | I implement and run unit tests, lint, build | **No.** Unit tests use fakes. No database is contacted | Only mocked in tests |
| **Part B** | Scratch-cluster testing | **You run**, with my help reading results | Scratch cluster only, synthetic data | Small synthetic evaluation only |
| **Part C** | Manual production rollout | **You only** | Yes, your configured database | Yes, real indexing |

## Execution boundaries (binding)

- After approval I may implement **Part A** (code-only tasks). Part A does not need Task 0 to be finished.
- I will **not** execute any of the following, in any part: MongoDB setup, index creation, backfill, sync, prune or any script `main()`, any operation on your configured database or the scratch cluster, any MongoDB connection, or any Gemini call or embedding generation. Those are Parts B and C, run by you. Unit tests mock Gemini and use fake databases.
- I will not start the backend against any database. Code verification uses `pytest` with fakes, byte-compilation, `pip check`, `npm run lint`, `tsc`, and `npm run build`.
- I will never read or print `backend/.env`, `backend/.env.local`, or any connection string. The scratch URI exists only in your shell as `SEARCH_TEST_MONGODB_URI`.
- No test, hook, startup path or scheduler may call `scripts/search_setup.py` or `scripts/search_sync.py`.
- Tests first inside each task. After each Part A group run `cd backend && .venv/bin/python -m pytest -q`, and the existing 219 tests must keep passing.
- No new runtime dependency. No change to the `notes` and `tasks` schemas. Do not commit or push.
- Requirement numbers refer to `requirements.md`. Section letters refer to `design.md`.

---

## Task 0: Manual pre-implementation verification gate (you)

This is a gate for **Parts B and C only**. It does not block offline Part A development, which never touches a database. Verification of the production cluster and of the scratch cluster must be complete before Part B starts (scratch) and before Part C starts (production).

- [ ] 0.1 Verify the production cluster in the Atlas UI (read-only): tier, MongoDB version, existing search or vector indexes and remaining quota, your Atlas project role (Project Data Access Admin or Project Search Index Editor), storage headroom (design E.3)
  - _Requirements: 7.1, 18_
- [ ] 0.2 Provide the **separate scratch Atlas project and cluster**: its own database user with the database role `readWrite` (and the privilege to list databases, which the integration guard needs), its own IP allow list. Keep the connection string only in your shell as `SEARCH_TEST_MONGODB_URI`. Do not share it with me
  - _Requirements: 15.5, 15.6_
- [ ] 0.3 Answer the small open items in design Q: Q7b (support collection and script names), Q10 (the optional `q` parameter on `GET /api/tasks`), Q11 (status counts computed in memory)
- [ ] 0.4 **Atlas gate.** If 0.1 shows Atlas Vector Search cannot be used (not Atlas, version below 6.0.11 or 7.0.2, or the index cannot be created), I stop, write the Qdrant comparison from design E.5, and wait for your approval. Otherwise E.5 is never worked on
  - _Requirements: 7.10_

Note: if 0.4 fails, the Atlas-specific pieces of Part A (pipeline builder, readiness, vector-index commands in `search_setup.py`) would be set aside, while chunking, hashing, the indexer, verification, the API, the hooks, the Tasks keyword search and most of the frontend still apply.

---

## Part A: Code implementation (no MongoDB data, no index creation, no bulk Gemini)

### A1. Foundations

- [ ] A1.1 Create `backend/tests/search/` (`__init__.py`, shared fixtures: fake embedding service on the Phase 1 `FakeProvider`, deterministic vector generator, in-memory fake database). Write tests first, then implement `constants.py` (`INDEXING_VERSION=1`, chunk constants, collection names), `chunking.py` (`normalize_content`, `chunk_note`, `build_task_input`, hashing helpers, `parse_due_date`), and `models.py`
  - Cover chunking, deterministic ids and ordering, offsets and `core_hash`, Task input, and `parse_due_date` for valid, empty, invalid and out-of-range strings
  - _Requirements: 2.4, 2.5, 5, 6_
- [ ] A1.2 Write tests, then add the `SEARCH_*` settings to `backend/app/core/config.py` (design P) and update `backend/.env.example`: `GEMINI_EMBEDDING_DIMENSIONS=768` and `SEARCH_*` placeholders, with `SEARCH_AUTO_INDEX=false`
  - Tests: defaults, `scan` limit bounds, blank `SEARCH_MIN_SCORE` unset, default backend `atlas`, nothing required for startup
  - _Requirements: 4.3, 7.7, 8.13, 16.2_
- [ ] A1.3 Test the dimension contract through the Phase 1 service with a fake provider: both `embed_query` and `embed_document` send `output_dimensionality=768`, another length raises, and search code refuses to run with dimensions unset (`search_not_configured`). If this finds a gap in Phase 1, stop and report
  - _Requirements: 4.3, 4.4_
- [ ] A1.4 Write tests, then implement `ratelimit.py` (per-owner sliding window, async interval limiter) with a fake clock
  - _Requirements: 10.8, 9.3_
- [ ] A1.5 Write tests, then implement `errors.py` (`search_unsupported`, `search_not_configured`, `search_unavailable`, `search_rate_limited`) with fixed public messages and a handler
  - _Requirements: 7.8, 10.7, 10.8_

### A2. Storage, backends, verification, indexer

- [ ] A2.1 Write repository contract tests, then implement `repository.py`: protocol, `InMemoryChunkRepository`, `MongoChunkRepository`
  - Deterministic `_id` upserts, `float32` `Binary.from_vector`, owner-scoped reads and deletes, state records, metadata refresh, `owner_id` as `str` and `source_id` as `ObjectId`, typed Task metadata
  - The same contract suite is reused in Part B against the scratch cluster
  - _Requirements: 7.2 to 7.4, 16.3_
- [ ] A2.2 Write tests, then implement `vectorstore.py`: protocol, `AtlasVectorStore` (pipeline builder only, no create or drop calls), `atlas_index_definition(dimensions)`, `ScanVectorStore`
  - Pre-filters for notes, tasks and unified search (two queries when Task filters apply, no `$or`). Type assertions: `datetime` for `due_at`, `bool` for `has_due_date`, `str` for the rest. `limit <= numCandidates <= 10000`. Every filter field is declared in the definition. Score `(1 + cos) / 2`. `scan` refuses without explicit setting and above its limit. No index creation anywhere in the `app` package
  - _Requirements: 2.3 to 2.5, 3.4, 7.5 to 7.9, 11.1, 11.2_
- [ ] A2.3 Write tests, then implement `readiness.py` (cached): dimensions configured, regular indexes present, vector index exists and is queryable, dimension and filter-field match, with the 503 mapping
  - Tests use a fake database. No code path falls back to scanning
  - _Requirements: 7.8, 4.4_
- [ ] A2.4 Write tests, then implement `verify.py`: ownership re-check, content hash, Note offsets and `core_hash`, live Task filter revalidation with `parse_due_date`, snippets
  - Cases: valid, edited after indexing, offsets out of range, `core_hash` mismatch, deleted source, forged owner, Task description or metadata changed
  - _Requirements: 2.6, 11.3 to 11.5, acceptance 6, 7_
- [ ] A2.5 Write tests, then implement `indexer.py` (`index_source`, `refresh_metadata`, `remove_source`, per-source lock, failure recording, backoff schedule) on the Phase 1 `EmbeddingService`
  - Cases: create, edit text, metadata only (no embed call), delete, repeat call no-op, crash between steps, partial failure, `dead`, model, dimension and `indexing_version` change, no duplicates, owner-scoped writes
  - _Requirements: 4, 8.7 to 8.11_

### A3. Search service and API

- [ ] A3.1 Write tests, then implement `service.py`: readiness, rate limit, query embedding, search, dedupe, verification, minimum score, snippets, indexing-status computation (design I.5)
  - Include the explicit isolation tests (1) to (5) and (8) from design O
  - _Requirements: 1, 2, 3, 10.9, 11, 12_
- [ ] A3.2 Add `schemas/search.py` (`extra="forbid"`, reuse `TaskStatus` and `TaskPriority`), write API tests, then implement `routers/search.py`. Register the router and handler in `app/main.py`, add providers to `app/dependencies.py`
  - Tests: 401 without cookie on all four endpoints, 422 for `user_id`, `owner_id`, bad dates, due filter on notes, bounds, empty results, each 503 code, Gemini error mapping, rate limit, status endpoint owner-scoped and returning 200 with `ready: false`, route set equals old paths plus four, log privacy
  - _Requirements: 10, 11_

### A4. Automatic synchronization hooks

- [ ] A4.1 Write tests, then implement `hooks.py`: no-ops when `SEARCH_AUTO_INDEX` is false, Gemini unconfigured or not ready, and exception-proof
  - _Requirements: 8.1 to 8.6, 8.12_
- [ ] A4.2 Add `BackgroundTasks` and hook calls to `create_note`, `update_note`, `delete_note` (`routers/notes.py`) and `create_task`, `update_task`, `delete_task` (`routers/tasks.py`), only for the changes in design I.2
  - **Backend regression tests** with a fake `get_db`: the same shapes and status codes for create, update, delete and list, with hooks disabled, and enabled with indexing failing
  - _Requirements: 8, 15.2_
- [ ] A4.3 Add the "no startup side effects" test (importing the app creates no index or collection, makes no embedding call). Confirm `app/db/mongo.py` is unchanged, and that nothing in `app/` imports the two scripts
  - _Requirements: 7.6, 8.14, 9.1_

### A5. Tasks keyword search (backend)

- [ ] A5.1 Write tests, then add the optional `q` parameter to `list_tasks` in `routers/tasks.py` (design K.6)
  - Tests: case-insensitive substring of title and description, regex characters escaped, owner-scoped, `max_length` 100, same sort and 200 cap, response shape unchanged, no `q` is identical to today, no index created
  - _Requirements: 17.2 to 17.6_

### A6. Operator tools and evaluation code (written, not run)

- [ ] A6.1 Write tests with fakes, then implement `scripts/search_setup.py`: `status`, `print-definition`, `create-indexes`, `create-vector-index`, `drop-vector-index`, `drop-collections`
  - Dry run by default, `--apply` required, target host and database name printed without credentials, typed confirmation, refuse without a TTY unless `--yes`, `create-vector-index` waits until queryable
  - _Requirements: 7.6, 9.1, 9.2_
- [ ] A6.2 Write tests, then implement `scripts/search_sync.py`: `backfill`, `reconcile`, `prune`, with paging, resume, throttling, early abort, `--retry-failed`, dry-run default, the same confirmation rules, progress output, and every drift class in design J
  - Tests use the in-memory repository, a fake embedding service and a fake clock. A rerun makes zero embed calls. Metadata drift is repaired with zero embed calls
  - _Requirements: 9_
- [ ] A6.3 Create the synthetic evaluation corpus and labeled queries in `backend/tests/fixtures/search_eval/`, and implement `scripts/search_eval.py` (prints the number of Gemini calls and asks for confirmation, compares 768 and 3072, writes the report from design N). **Written only. I do not run it**
  - _Requirements: 14_

### A7. Scratch integration suite (written, skipped without the variable)

- [ ] A7.1 Write the suite under `backend/tests/search/integration/` with `@pytest.mark.atlas_vector`, skipped unless `SEARCH_TEST_MONGODB_URI` is set. Include the guard (no `.env` loading, never `MONGODB_URI`, refuse when the cluster has the application's database name, `test_search_<random>` database, drop only that database) with network-free unit tests of the guard logic. Order: permissions test first, then isolation, typed filters, `limit` and `numCandidates`, index lag, queryable status, unsupported-stage error. Run the shared repository contract tests against the scratch cluster
  - **Verify here that the suite is skipped cleanly with no variable set.** I do not set the variable and do not run it against any cluster
  - _Requirements: 15.4 to 15.8, 18.3, acceptance 5, 12_

### A8. Documentation

- [ ] A8.1 Write `backend/docs/semantic-search.md` covering: architecture summary, setup order, **corrected permissions text** (database role `readWrite` provides `createSearchIndexes` for driver-based management; Atlas UI management needs Project Data Access Admin or Project Search Index Editor; test on the scratch cluster before the first index creation), the index definition, `GEMINI_EMBEDDING_DIMENSIONS=768` and the dimension-change procedure, the title-only Task limitation, eventual consistency and the UI states, the Tasks `q` parameter, how to create the scratch project, how to run the integration tests, **dry-run instructions**, the confirmation steps, how to read progress output, **recovery and rollback** (design J.2), and **how to enable and disable `SEARCH_AUTO_INDEX`** (design R)
  - Add a test that the document contains the corrected permission statements
  - _Requirements: 4.6, 8.13, 9.9, 18_

### A9. Frontend code (starts after A3 so the API contract is fixed)

- [ ] A9.1 Read `frontend/node_modules/next/dist/docs/` for Next.js 16 client components, `useSearchParams` with Suspense, and `cacheComponents` (per `frontend/AGENTS.md`) before writing frontend code
- [ ] A9.2 Add search types to `frontend/types/workspace.ts`, and a debounced, abortable `useSemanticSearch` hook and a status hook in `frontend/lib/`
  - _Requirements: 13_
- [ ] A9.3 **Notes page:** add the Keyword Search / AI Search toggle (Keyword default and unchanged), AI Search results using the existing note card, loading, empty and error states, fallback to Keyword Search, and the indexing-state notices from design L.7
  - _Requirements: 13.1, 13.2, 13.4 to 13.6_
- [ ] A9.4 **Tasks page:** add the toggle, the new keyword text field beside the **unchanged status dropdown** (client-side when fewer than 200 tasks were returned, else `GET /api/tasks?q=`), AI Search with the status dropdown reused, priority and due-before controls, and the indexing-state notices
  - _Requirements: 13.3, 13.4, 17_
- [ ] A9.5 (Optional) `frontend/app/search/page.tsx`, the `AppShell.tsx` nav entry, and `?focus=<id>` highlighting
  - _Requirements: 3, 13_
- [ ] A9.6 Run `npm run lint` and `npm run build` and fix what they report. These need no database
  - _Requirements: 15.9, acceptance 17_

### A10. Code-only verification

- [ ] A10.1 Full backend test suite (existing 219 plus new), byte-compile, `pip check`
  - _Requirements: acceptance 1, 12_
- [ ] A10.2 `git diff` review: no secret, no text stored in chunk or state documents, `notes` and `tasks` schemas untouched, no index creation outside `search_setup.py`, `app/db/mongo.py` unchanged, `google.genai` imported only under `services/gemini/` and `scripts/`, route set as expected, only the optional `q` changed in an existing route's signature
  - _Requirements: 7, 11, 16, acceptance 9, 15_
- [ ] A10.3 Report what ran and what did not (integration suite, evaluation, frontend manual checks are **not run**), and stop. Do not start Part B or C

---

## Part B: Scratch-cluster testing (you run; needs Task 0.1, 0.2, 0.4)

All commands run in your shell. Nothing here uses the production URI. I help read results.

- [ ] B1 **Permissions test, before any index creation anywhere.** With the scratch database user, run the permissions test: `cd backend && SEARCH_TEST_MONGODB_URI="<scratch uri>" .venv/bin/python -m pytest -m atlas_vector -k permissions -q`. Confirm the `readWrite` user can create, list, update and drop a search index (`createSearchIndexes`)
  - _Requirements: 15.7, 18.3_
- [ ] B2 **Integration suite.** Run `pytest -m atlas_vector -q`. Verifies real `$vectorSearch` ordering, user isolation with identical vectors, typed `due_at` range and `has_due_date` filters, `limit` versus `numCandidates`, index lag, and the unsupported error. Share failures. I adjust `readiness.py` and the pipeline to what the scratch cluster actually does, as code-only changes
  - _Requirements: 7, 11, 15.4 to 15.6, acceptance 5, 12_
- [ ] B3 **Evaluation.** Run `python -m scripts.search_eval`. It prints the number of Gemini calls (synthetic data only) and asks for confirmation. Review the 768 versus 3072 report with me. Choose `SEARCH_MIN_SCORE` from it. If 768 is materially worse on a query class you care about, stop and decide before any real indexing
  - _Requirements: 14, 12.3_
- [ ] B4 **Scratch rehearsal of the real app and tools** (design R.1): start the backend with environment overrides pointing at the scratch cluster and a scratch database name, run `search_setup.py` dry run then `--apply`, create synthetic users and items, run `search_sync.py backfill` dry run then `--apply`, run searches, call `GET /api/search/status`, then rehearse `SEARCH_AUTO_INDEX=true`, `reconcile`, an interrupted `backfill --resume`, a forced failure and `--retry-failed`, and `drop-vector-index` rollback
  - _Requirements: 8, 9, 10.9_
- [ ] B5 **Frontend manual checklist** against the scratch-backed app (design L.7): Notes keyword unchanged, Tasks keyword field plus status dropdown, AI Search on both, loading, empty, error, rapid typing, mode switch, each indexing state (not ready, indexing off, pending, failed), second-user isolation, mobile layout
  - _Requirements: 13, 17, 15.9_
- [ ] B6 **Exit criteria:** B1 to B5 pass or have recorded, accepted exceptions. The evaluation report, the chosen `SEARCH_MIN_SCORE`, and the verified permissions are written into `backend/docs/semantic-search.md`

---

## Part C: Manual production rollout (you only; I do not execute any of it)

Follow `backend/docs/semantic-search.md` and design R.2. Every write command defaults to a dry run, shows the target host and database name, and asks you to type the database name before it writes.

- [ ] C1 Re-confirm Task 0.1 on the production cluster, and confirm Part B passed
- [ ] C2 `search_setup.py status` and `print-definition`, review. Then `create-indexes --apply`, then `create-vector-index --apply` (or create it in the Atlas UI from the printed definition). Wait until queryable
  - _Requirements: 7.6_
- [ ] C3 `search_sync.py backfill` (dry run, review the expected Gemini calls), then `backfill --apply --max-per-minute 30`. Use `--resume` and `--retry-failed` for recovery (design J.2)
  - _Requirements: 9_
- [ ] C4 Try AI Search, check `GET /api/search/status`, and sign in as a second user to confirm isolation
  - _Requirements: 11, acceptance 5_
- [ ] C5 **Enable automatic indexing:** set `SEARCH_AUTO_INDEX=true` in `backend/.env`, restart, then create, edit, change the status of, and delete a note and a task, and confirm status and search. Run `reconcile` and confirm no drift
  - _Requirements: 8.13_
- [ ] C6 **To disable:** set `SEARCH_AUTO_INDEX=false` and restart. The UI shows the indexing-off notice. After re-enabling, run `reconcile --apply`
- [ ] C7 **Rollback if needed:** `drop-vector-index` and `drop-collections` (both confirmed by typing the database name). `notes` and `tasks` are untouched

---

## Suggested order

`Task 0 (manual)` and `Part A` can proceed in parallel. `Part B` starts when Task 0 and Part A are complete. `Part C` starts only after Part B passes.

Within Part A: `A1 -> A2 -> A3 -> A4 -> A5 -> A6 -> A7 -> A8 -> A9 -> A10`. A5 can be done any time after A1.
