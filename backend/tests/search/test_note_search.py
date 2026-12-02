import copy
import re
from datetime import datetime, timezone

import pytest
from bson import ObjectId

from app.services.gemini import (
    EmbeddingResult,
    GeminiAuthError,
    GeminiInvalidInputError,
    GeminiRateLimitError,
    GeminiResponseError,
)
from app.services.search.chunking import chunk_hash, note_content_hash
from app.services.search.errors import (
    SearchRateLimitedError,
    SearchUnavailableError,
    SearchUnsupportedError,
)
from app.services.search.note_search import (
    BACKEND_ATLAS,
    BACKEND_PROTOTYPE,
    EMBED_DIMENSIONS,
    MAX_NEW_EMBEDDINGS_PER_REQUEST,
    NoteSearchService,
    make_embedding_service,
)
from app.services.search.ratelimit import SlidingWindowLimiter
from app.services.search.repository import MongoSearchRepository
from app.services.search.vectorstore import AtlasProbe
from tests.conftest import FakeProvider, make_embed_response, make_settings
from tests.search.fakedb import FakeDatabase

# --- a fake embedding model with a tiny "meaning" vocabulary -----------------------------
# Each concept lists words that mean roughly the same thing. A text maps to the concepts it
# mentions, so a query that uses DIFFERENT words from a note still lands near it. This lets the
# pipeline be tested without Gemini. It is a stand-in for meaning, not a measure of real quality.
CONCEPTS = [
    {"machine", "learning", "learn", "learns", "patterns", "predictions", "predict", "examples", "teach", "teaching", "algorithms", "historical"},
    {"neural", "network", "networks", "layers", "deep", "brain", "artificial", "neurons"},
    {"language", "text", "words", "human", "speech", "understand", "linguistic", "nlp", "sentences"},
    {"database", "databases", "mongodb", "nosql", "documents", "bson", "storing", "store", "records", "structured"},
    {"cloud", "servers", "internet", "hosting", "remote", "storage", "computing"},
    {"python", "programming", "code", "coding", "scripting", "developer"},
    {"api", "rest", "http", "endpoints", "requests", "communicate"},
    {"search", "retrieve", "retrieval", "find", "meaning", "similarity", "semantic", "query"},
]


def embed_text(text: str) -> list[float]:
    words = set(re.findall(r"[a-z]+", text.lower()))
    vec = [0.0] * EMBED_DIMENSIONS
    for i, group in enumerate(CONCEPTS):
        vec[i] = float(len(words & group))
    if not any(vec):
        vec[EMBED_DIMENSIONS - 1] = 1.0  # unrelated text: its own direction
    return vec


class FakeEmbedder:
    def __init__(self):
        self.document_calls: list[tuple[str, str | None]] = []
        self.query_calls: list[str] = []
        self.fail_for: dict[str, Exception] = {}
        self.query_error: Exception | None = None

    async def embed_document(self, text, *, title=None):
        self.document_calls.append((text, title))
        if title in self.fail_for:
            raise self.fail_for[title]
        return EmbeddingResult(values=embed_text(f"{title} {text}"), dimensions=EMBED_DIMENSIONS, model="gemini-embedding-2")

    async def embed_query(self, text):
        self.query_calls.append(text)
        if self.query_error:
            raise self.query_error
        return EmbeddingResult(values=embed_text(text), dimensions=EMBED_DIMENSIONS, model="gemini-embedding-2")


SAMPLES = [
    ("Machine Learning Fundamentals", "Machine learning allows computers to learn patterns from historical data and make predictions without explicitly programming every rule.", ["AI / ML"]),
    ("Deep Learning and Neural Networks", "Deep learning uses multiple layers of artificial neural networks to learn complex patterns from large datasets.", ["AI / ML"]),
    ("Natural Language Processing", "Natural Language Processing enables machines to understand, interpret and generate human language using computational techniques.", ["AI / ML"]),
    ("Semantic Search", "Semantic search retrieves information based on the meaning and contextual similarity of a query rather than exact keyword matches.", ["AI Engineering"]),
    ("MongoDB and NoSQL", "MongoDB is a document-oriented NoSQL database that stores information in flexible BSON documents.", ["Database"]),
    ("Python Programming", "Python is a high-level programming language widely used for automation, data science, artificial intelligence and backend development.", ["Programming"]),
    ("REST API Development", "REST APIs allow applications to communicate through HTTP methods such as GET, POST, PUT and DELETE.", ["Backend"]),
    ("Cloud Computing", "Cloud computing provides computing resources such as storage, servers and databases over the internet.", ["Cloud"]),
]

ALICE, BOB = "owner-alice", "owner-bob"


class Env:
    def __init__(self, **settings_overrides):
        self.db = FakeDatabase()
        self.repo = MongoSearchRepository(self.db)
        self.embedder = FakeEmbedder()
        self.settings = make_settings(SEARCH_VECTOR_BACKEND="scan", **settings_overrides)
        self.service = self.make_service()

    def make_service(self, **kwargs):
        return NoteSearchService(self.repo, self.embedder, self.settings, lambda: self.db, **kwargs)

    def add_note(self, owner, title, content, tags=None, note_id=None):
        doc = {
            "_id": note_id or ObjectId(), "title": title, "content": content, "tags": tags or [],
            "owner_id": owner, "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
        }
        self.db.notes.docs.append(doc)
        return doc

    def seed(self, owner=ALICE, samples=SAMPLES):
        return [self.add_note(owner, t, c, g) for t, c, g in samples]

    def chunks(self, owner=None):
        return [c for c in self.db.search_chunks.docs if owner is None or c["owner_id"] == owner]


@pytest.fixture
def env():
    return Env()


def titles(outcome):
    return [m.note["title"] for m in outcome.matches]


# --- embeddings are created once and reused ----------------------------------------------


async def test_first_search_embeds_every_note_and_second_search_reuses_them(env):
    env.seed()
    first = await env.service.search(ALICE, "how do computers learn from examples")
    assert first.embedded_now == len(SAMPLES) and len(env.embedder.document_calls) == len(SAMPLES)
    second = await env.service.search(ALICE, "storing information in flexible documents")
    assert second.embedded_now == 0
    assert len(env.embedder.document_calls) == len(SAMPLES)  # nothing re-embedded
    assert len(env.embedder.query_calls) == 2  # each query is embedded


async def test_stored_chunks_use_the_approved_shape_and_768_dimensions(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    chunk = env.chunks(ALICE)[0]
    assert chunk["owner_id"] == ALICE and isinstance(chunk["owner_id"], str)
    assert chunk["source_type"] == "note" and isinstance(chunk["source_id"], ObjectId)
    assert chunk["embedding_dimensions"] == 768 and chunk["embedding_model"] == "gemini-embedding-2"
    assert chunk["_id"] == f"note:{chunk['source_id']}:0" and chunk["chunk_index"] == 0
    assert chunk["indexing_version"] == 1 and chunk["chunk_hash"] and chunk["source_content_hash"]
    assert "content" not in chunk and "title" not in chunk  # no note text is copied
    assert len(env.chunks(ALICE)) == len(notes)
    # the vector is stored as BSON binary float32 and decodes to 768 values
    from app.services.search.repository import decode_vector
    assert len(decode_vector(chunk["embedding"])) == 768


async def test_notes_themselves_are_never_modified(env):
    notes = env.seed()
    before = copy.deepcopy(notes)
    await env.service.search(ALICE, "machine learning")
    assert env.db.notes.docs == before


async def test_changing_note_content_refreshes_only_that_embedding(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    calls_before = len(env.embedder.document_calls)
    old_chunk = next(c for c in env.chunks(ALICE) if c["source_id"] == notes[0]["_id"])

    notes[0]["content"] = "Cloud servers hosting remote storage over the internet."
    notes[0]["updated_at"] = datetime.now(timezone.utc)
    outcome = await env.service.search(ALICE, "machine learning")

    assert outcome.embedded_now == 1 and len(env.embedder.document_calls) == calls_before + 1
    new_chunk = next(c for c in env.chunks(ALICE) if c["source_id"] == notes[0]["_id"])
    assert new_chunk["chunk_hash"] != old_chunk["chunk_hash"]
    assert new_chunk["embedding"] != old_chunk["embedding"]
    assert len(env.chunks(ALICE)) == len(SAMPLES)  # replaced, not duplicated


async def test_changing_title_or_tags_also_refreshes(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    base = len(env.embedder.document_calls)
    notes[1]["title"] = "A different title"
    notes[2]["tags"] = ["new-tag"]
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.embedded_now == 2 and len(env.embedder.document_calls) == base + 2


async def test_touching_updated_at_only_does_not_re_embed(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    base = len(env.embedder.document_calls)
    notes[0]["updated_at"] = datetime(2030, 1, 1, tzinfo=timezone.utc)
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.embedded_now == 0 and len(env.embedder.document_calls) == base


async def test_a_note_edited_then_searched_shows_its_new_meaning(env):
    notes = env.seed()
    await env.service.search(ALICE, "anything")
    notes[0]["content"] = "Cloud servers hosting remote storage over the internet."
    outcome = await env.service.search(ALICE, "remote servers on the internet")
    edited = next(m for m in outcome.matches if m.note["title"] == "Machine Learning Fundamentals")
    assert edited.snippet.startswith("Cloud servers")  # matched through its NEW content
    assert titles(outcome).index("Machine Learning Fundamentals") <= 2


async def test_deleted_notes_embeddings_are_removed_and_never_returned(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    env.db.notes.docs.remove(notes[0])
    outcome = await env.service.search(ALICE, "machine learning")
    assert "Machine Learning Fundamentals" not in titles(outcome)
    assert all(c["source_id"] != notes[0]["_id"] for c in env.chunks(ALICE))


async def test_changing_the_model_re_embeds(env):
    env.seed()
    await env.service.search(ALICE, "machine learning")
    base = len(env.embedder.document_calls)
    env.settings = make_settings(SEARCH_VECTOR_BACKEND="scan", GEMINI_EMBEDDING_MODEL="another-model")
    env.service = env.make_service()
    await env.service.search(ALICE, "machine learning")
    assert len(env.embedder.document_calls) == base + len(SAMPLES)


async def test_long_notes_are_chunked_and_the_snippet_is_the_matching_part(env):
    ml = "Machine learning algorithms learn patterns from historical data examples. " * 22
    cloud = "Cloud servers host remote storage over the internet for many users. " * 22
    env.add_note(ALICE, "Mixed topics", ml + "\n\n" + cloud)
    outcome = await env.service.search(ALICE, "remote hosting on the internet")
    assert len(env.chunks(ALICE)) >= 2
    assert outcome.matches[0].snippet.startswith("Cloud servers")


# --- ranking by meaning ---------------------------------------------------------------------


@pytest.mark.parametrize("query,expected_top", [
    ("teaching algorithms from examples to predict outcomes", "Machine Learning Fundamentals"),
    ("artificial brain with many layers", "Deep Learning and Neural Networks"),
    ("storing records in flexible documents", "MongoDB and NoSQL"),
    ("remote hosting on the internet", "Cloud Computing"),
    ("finding things by their meaning and similarity", "Semantic Search"),
    ("communicating through endpoints over http", "REST API Development"),
])
async def test_queries_with_different_words_find_the_note_with_the_same_meaning(env, query, expected_top):
    env.seed()
    outcome = await env.service.search(ALICE, query)
    assert titles(outcome)[0] == expected_top
    assert outcome.matches[0].score >= outcome.matches[-1].score


async def test_results_are_ranked_by_score_and_limited_to_five(env):
    env.seed()
    outcome = await env.service.search(ALICE, "machine learning from data")
    assert len(outcome.matches) == 5
    scores = [m.score for m in outcome.matches]
    assert scores == sorted(scores, reverse=True)
    assert all(0.0 <= s <= 1.0 for s in scores)


async def test_each_result_has_title_snippet_and_score(env):
    env.seed()
    match = (await env.service.search(ALICE, "machine learning")).matches[0]
    assert match.note["title"] and match.snippet and isinstance(match.score, float)
    assert len(match.snippet) <= 240


# --- user isolation -----------------------------------------------------------------------------


async def test_search_only_returns_the_callers_notes(env):
    env.seed(ALICE)
    env.seed(BOB, [("Bobs secret plan", "Machine learning algorithms learn patterns from examples", ["x"])])
    for owner, forbidden in ((ALICE, "Bobs secret plan"), (BOB, "Machine Learning Fundamentals")):
        outcome = await env.service.search(owner, "machine learning patterns")
        assert forbidden not in titles(outcome)
    bob = await env.service.search(BOB, "machine learning patterns")
    assert titles(bob) == ["Bobs secret plan"]


async def test_embeddings_are_scoped_per_owner_and_never_cross(env):
    a = env.seed(ALICE)
    b = env.seed(BOB, SAMPLES[:2])
    await env.service.search(ALICE, "machine learning")
    assert {c["owner_id"] for c in env.chunks() if c["source_id"] in {n["_id"] for n in a}} == {ALICE}
    assert not any(c["owner_id"] == BOB for c in env.chunks())  # searching as Alice embeds nothing of Bob's
    await env.service.search(BOB, "machine learning")
    bob_ids = {n["_id"] for n in b}
    assert {c["source_id"] for c in env.chunks(BOB)} == bob_ids


async def test_one_users_sync_never_deletes_another_users_embeddings(env):
    env.seed(ALICE)
    env.seed(BOB)
    await env.service.search(BOB, "machine learning")
    bob_before = sorted(c["_id"] for c in env.chunks(BOB))
    await env.service.search(ALICE, "machine learning")  # Alice's live notes do not include Bob's notes
    assert sorted(c["_id"] for c in env.chunks(BOB)) == bob_before


async def test_a_forged_chunk_pointing_at_another_users_note_is_dropped(env):
    env.seed(ALICE)
    bob_note = env.add_note(BOB, "Bobs private note", "Machine learning algorithms learn patterns from examples")
    await env.service.search(ALICE, "machine learning")
    forged = {
        "_id": f"note:{bob_note['_id']}:0", "owner_id": ALICE, "source_type": "note", "source_id": bob_note["_id"],
        "chunk_index": 0, "chunk_count": 1, "char_start": 0, "char_end": len(bob_note["content"]),
        "core_hash": "x", "chunk_hash": "x", "source_content_hash": "x",
        "embedding": embed_text("machine learning patterns examples"), "embedding_model": "gemini-embedding-2",
        "embedding_dimensions": 768, "indexing_version": 1,
    }
    await env.repo.upsert_chunk(forged)
    outcome = await env.service.search(ALICE, "machine learning algorithms patterns")
    assert "Bobs private note" not in titles(outcome)


async def test_stale_or_tampered_chunks_are_not_returned(env):
    notes = env.seed()
    await env.service.search(ALICE, "machine learning")
    chunk = next(c for c in env.db.search_chunks.docs if c["source_id"] == notes[0]["_id"])
    chunk["core_hash"] = "tampered"  # offsets no longer verify against the live note
    # keep the chunk from being repaired by sync: pretend it is current
    original_sync = env.service.sync_owner
    async def no_sync(owner_id, notes_):
        return 0, 0, 0
    env.service.sync_owner = no_sync
    outcome = await env.service.search(ALICE, "machine learning predictions")
    assert "Machine Learning Fundamentals" not in titles(outcome)
    env.service.sync_owner = original_sync


# --- edge cases and errors -------------------------------------------------------------------------


@pytest.mark.parametrize("query", ["", "   ", "\n\t"])
async def test_empty_queries_are_rejected_without_calling_gemini(env, query):
    env.seed()
    with pytest.raises(GeminiInvalidInputError):
        await env.service.search(ALICE, query)
    assert env.embedder.query_calls == [] and env.embedder.document_calls == []


async def test_user_with_no_notes_gets_an_empty_result_and_no_gemini_calls(env):
    outcome = await env.service.search(ALICE, "anything")
    assert outcome.matches == [] and outcome.message == "You have no notes yet."
    assert env.embedder.query_calls == [] and env.embedder.document_calls == []


async def test_no_matching_notes_gives_an_empty_result_with_a_message(env):
    env.seed(ALICE, SAMPLES[:1])
    await env.service.search(ALICE, "machine learning")  # indexes
    env.db.search_chunks.docs.clear()
    env.embedder.fail_for[SAMPLES[0][0]] = GeminiInvalidInputError()  # the only note cannot be embedded
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.matches == [] and outcome.failed_notes == 1 and outcome.message


async def test_a_note_that_cannot_be_embedded_is_skipped_and_others_still_searchable(env):
    env.seed()
    env.embedder.fail_for["Cloud Computing"] = GeminiResponseError()
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.failed_notes == 1 and outcome.matches
    assert "Cloud Computing" not in titles(outcome)


@pytest.mark.parametrize("error", [GeminiRateLimitError(), GeminiAuthError()])
async def test_systemic_gemini_errors_stop_the_search_with_a_clear_error(env, error):
    env.seed()
    env.embedder.fail_for["Machine Learning Fundamentals"] = error
    with pytest.raises(type(error)):
        await env.service.search(ALICE, "machine learning")


async def test_query_embedding_failure_propagates(env):
    env.seed()
    env.embedder.query_error = GeminiRateLimitError()
    with pytest.raises(GeminiRateLimitError):
        await env.service.search(ALICE, "machine learning")


async def test_embedding_budget_per_request_is_bounded_and_finishes_next_time(env):
    for i in range(MAX_NEW_EMBEDDINGS_PER_REQUEST + 5):
        env.add_note(ALICE, f"Note {i}", f"Machine learning note number {i} about patterns")
    first = await env.service.search(ALICE, "machine learning")
    assert first.embedded_now == MAX_NEW_EMBEDDINGS_PER_REQUEST and first.pending_notes == 5
    second = await env.service.search(ALICE, "machine learning")
    assert second.embedded_now == 5 and second.pending_notes == 0


async def test_rate_limit_per_owner():
    env = Env()
    env.service = env.make_service(limiter=SlidingWindowLimiter(2, 60))
    env.seed(ALICE, SAMPLES[:1])
    await env.service.search(ALICE, "q one")
    await env.service.search(ALICE, "q two")
    with pytest.raises(SearchRateLimitedError):
        await env.service.search(ALICE, "q three")
    env.seed(BOB, SAMPLES[:1])
    await env.service.search(BOB, "q one")  # another user is unaffected


# --- 768 dimensions through the real Phase 1 service -------------------------------------------------


async def test_the_embedding_service_is_pinned_to_768_even_when_the_environment_says_otherwise():
    for configured in (None, 3072):
        settings = make_settings(GEMINI_EMBEDDING_DIMENSIONS=configured)
        provider = FakeProvider(embeddings=[make_embed_response([0.1] * 768), make_embed_response([0.1] * 768)])
        service = make_embedding_service(provider, settings)
        await service.embed_document("body", title="T")
        await service.embed_query("q")
        assert [c["config"].output_dimensionality for c in provider.embed_content.calls] == [768, 768]
        assert all(c["config"].task_type is None for c in provider.embed_content.calls)


# --- backend selection: Atlas only when it really exists ---------------------------------------------


def atlas_index(**overrides):
    index = {
        "name": "search_chunks_vector_768_v1", "queryable": True,
        "latestDefinition": {"fields": [
            {"type": "vector", "path": "embedding", "numDimensions": 768, "similarity": "cosine"},
            *({"type": "filter", "path": p} for p in ("owner_id", "source_type", "embedding_model", "status", "priority", "due_at", "has_due_date")),
        ]},
    }
    index.update(overrides)
    return index


def auto_env(indexes):
    env = Env()
    env.settings = make_settings(SEARCH_VECTOR_BACKEND="auto")
    env.db.search_chunks.search_indexes = indexes
    probe = AtlasProbe(lambda: env.db, env.settings, 768)
    env.service = env.make_service(probe=probe)
    return env


async def test_auto_mode_without_an_atlas_index_uses_the_labeled_prototype():
    env = auto_env([])
    env.seed()
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.backend == BACKEND_PROTOTYPE and outcome.prototype is True
    assert env.db.search_chunks.aggregate_calls == []  # no $vectorSearch was attempted


@pytest.mark.parametrize("indexes", [
    [atlas_index(queryable=False)],
    [atlas_index(latestDefinition={"fields": [{"type": "vector", "path": "embedding", "numDimensions": 3072}]})],
    [atlas_index(name="other")],
])
async def test_auto_mode_stays_on_the_prototype_for_unusable_indexes(indexes):
    env = auto_env(indexes)
    env.seed()
    assert (await env.service.search(ALICE, "machine learning")).prototype is True


async def test_auto_mode_uses_atlas_vector_search_when_the_index_is_ready_with_an_owner_prefilter():
    env = auto_env([atlas_index()])
    notes = env.seed()
    # First sync writes chunks. Then return one as the $vectorSearch result.
    await env.service.sync_owner(ALICE, notes)
    chunk = env.chunks(ALICE)[0]
    env.db.search_chunks.aggregate_result = [{**{k: v for k, v in chunk.items() if k != "embedding"}, "score": 0.91}]
    outcome = await env.service.search(ALICE, "machine learning")
    assert outcome.backend == BACKEND_ATLAS and outcome.prototype is False
    stage = env.db.search_chunks.aggregate_calls[-1][0]["$vectorSearch"]
    assert {"owner_id": ALICE} in stage["filter"]["$and"]
    assert stage["index"] == "search_chunks_vector_768_v1" and len(stage["queryVector"]) == 768
    assert stage["limit"] <= stage["numCandidates"] <= 10000
    assert outcome.matches[0].score == 0.91


async def test_atlas_mode_without_the_index_is_a_clear_error_never_a_silent_scan():
    env = Env()
    env.settings = make_settings(SEARCH_VECTOR_BACKEND="atlas")
    env.db.search_chunks.search_indexes = []
    env.service = env.make_service(probe=AtlasProbe(lambda: env.db, env.settings, 768))
    env.seed()
    with pytest.raises(SearchUnavailableError):
        await env.service.search(ALICE, "machine learning")


async def test_the_prototype_refuses_large_datasets():
    env = Env(SEARCH_SCAN_MAX_CHUNKS=3)
    env.seed(ALICE, SAMPLES[:5])
    with pytest.raises(SearchUnsupportedError):
        await env.service.search(ALICE, "machine learning")


async def test_a_probe_on_a_deployment_without_search_support_reports_it():
    from pymongo.errors import OperationFailure

    env = Env()
    env.db.search_chunks.search_indexes = OperationFailure("Unrecognized pipeline stage name: '$listSearchIndexes'")
    probe = AtlasProbe(lambda: env.db, env.settings, 768)
    assert await probe.check() == (False, "search_unsupported")
