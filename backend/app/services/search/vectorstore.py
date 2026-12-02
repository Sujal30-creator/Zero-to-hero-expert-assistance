"""Vector backends. `atlas` is the production backend. `scan` is for tests, isolated development and
tiny datasets, and is never a fallback."""
from typing import Any, Protocol

import numpy as np
from pymongo.errors import OperationFailure

from app.core.config import Settings
from app.services.search.constants import (
    CHUNKS_COLLECTION,
    NUM_CANDIDATES_FACTOR,
    NUM_CANDIDATES_MAX,
    NUM_CANDIDATES_MIN,
    REQUIRED_FILTER_PATHS,
    VECTOR_PATH,
)
from app.services.search.errors import (
    SearchNotConfiguredError,
    SearchUnavailableError,
    SearchUnsupportedError,
)
from app.services.search.filters import build_prefilter
from app.services.search.models import ChunkHit, TaskFilter


def atlas_index_definition(dimensions: int) -> dict:
    """The one shared vector index definition (printed by scripts/search_setup.py)."""
    return {
        "fields": [
            {"type": "vector", "path": VECTOR_PATH, "numDimensions": dimensions, "similarity": "cosine"},
            *({"type": "filter", "path": path} for path in REQUIRED_FILTER_PATHS),
        ]
    }


def build_vector_search_pipeline(index_name: str, vector: list[float], prefilter: dict, limit: int) -> list[dict]:
    num_candidates = min(NUM_CANDIDATES_MAX, max(NUM_CANDIDATES_MIN, limit * NUM_CANDIDATES_FACTOR))
    return [
        {
            "$vectorSearch": {
                "index": index_name,
                "path": VECTOR_PATH,
                "queryVector": [float(v) for v in vector],
                "numCandidates": num_candidates,
                "limit": limit,
                "filter": prefilter,
            }
        },
        {"$project": {VECTOR_PATH: 0, "score": {"$meta": "vectorSearchScore"}}},
    ]


def map_operation_failure(exc: Exception) -> Exception:
    """Map a MongoDB error to a search error. The message patterns are based on MongoDB's documented
    behavior and are confirmed against a real cluster in the scratch-cluster tests."""
    text = str(exc).lower()
    if "unrecognized pipeline stage" in text or "not supported" in text or "vectorsearch" in text and "unknown" in text:
        return SearchUnsupportedError(detail="vectorSearch not supported")
    if "index not found" in text or "no such index" in text or "does not exist" in text:
        return SearchNotConfiguredError(detail="vector index missing")
    return SearchUnavailableError(detail="vectorSearch failed")


class VectorStore(Protocol):
    async def search(
        self, *, owner_id: str, vector: list[float], model: str, source_types: list[str],
        task_filter: TaskFilter | None, limit: int,
    ) -> list[ChunkHit]: ...


def _hit_from_doc(doc: dict, score: float) -> ChunkHit:
    return ChunkHit(
        chunk_id=doc["_id"],
        source_type=doc["source_type"],
        source_id=doc["source_id"],
        chunk_index=int(doc.get("chunk_index", 0)),
        char_start=int(doc.get("char_start", 0)),
        char_end=int(doc.get("char_end", 0)),
        core_hash=doc.get("core_hash", ""),
        source_content_hash=doc.get("source_content_hash", ""),
        score=float(score),
    )


class AtlasVectorStore:
    """Runs `$vectorSearch`. Contains no index creation or deletion."""

    def __init__(self, db: Any, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    async def search(self, *, owner_id, vector, model, source_types, task_filter, limit) -> list[ChunkHit]:
        prefilter = build_prefilter(owner_id, source_types, model, task_filter)
        pipeline = build_vector_search_pipeline(self._settings.SEARCH_VECTOR_INDEX_NAME, vector, prefilter, limit)
        try:
            cursor = await self._db[CHUNKS_COLLECTION].aggregate(pipeline)
            docs = await cursor.to_list(length=limit)
        except OperationFailure as exc:
            raise map_operation_failure(exc) from exc
        return [_hit_from_doc(d, d.get("score", 0.0)) for d in docs]


class ScanVectorStore:
    """Cosine similarity over one owner's vectors. Only for tests, development and tiny datasets."""

    def __init__(self, repo: Any, settings: Settings) -> None:
        self._repo = repo
        self._settings = settings

    async def search(self, *, owner_id, vector, model, source_types, task_filter, limit) -> list[ChunkHit]:
        max_chunks = self._settings.SEARCH_SCAN_MAX_CHUNKS
        count = await self._repo.count_chunks(owner_id, source_types, model, task_filter)
        if count > max_chunks:
            raise SearchUnsupportedError(detail=f"scan limit exceeded: {count} > {max_chunks}")
        docs = await self._repo.list_vectors(owner_id, source_types, model, task_filter, max_chunks)
        if not docs:
            return []
        matrix = np.asarray([d["vector"] for d in docs], dtype=np.float32)
        query = np.asarray(vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(query))
        norms = np.linalg.norm(matrix, axis=1)
        valid = norms > 0
        if q_norm == 0:
            return []
        cosine = np.zeros(len(docs), dtype=np.float32)
        cosine[valid] = (matrix[valid] @ query) / (norms[valid] * q_norm)
        scores = (1.0 + cosine) / 2.0
        order = np.argsort(-scores, kind="stable")[:limit]
        return [_hit_from_doc(docs[i], float(scores[i])) for i in order if valid[i]]


class AtlasProbe:
    """Read-only check that the Atlas vector index exists, is queryable and matches. Cached.

    It only LISTS indexes. It never creates, changes or drops one (that is a manual setup step).
    """

    def __init__(self, db_provider, settings: Settings, dimensions: int, ttl: float = 60.0, clock=None):
        import time

        self._db_provider = db_provider
        self._settings = settings
        self._dimensions = dimensions
        self._ttl = ttl
        self._clock = clock or time.monotonic
        self._cached: tuple[float, bool, str] | None = None

    async def check(self) -> tuple[bool, str]:
        now = self._clock()
        if self._cached and now - self._cached[0] < self._ttl:
            return self._cached[1], self._cached[2]
        ready, reason = await self._probe()
        self._cached = (now, ready, reason)
        return ready, reason

    async def _probe(self) -> tuple[bool, str]:
        name = self._settings.SEARCH_VECTOR_INDEX_NAME
        try:
            cursor = await self._db_provider()[CHUNKS_COLLECTION].list_search_indexes(name)
            found = await cursor.to_list(length=5)
        except OperationFailure:
            return False, "search_unsupported"
        except Exception:
            return False, "search_unavailable"
        index = next((i for i in found if i.get("name") == name), None)
        if index is None:
            return False, "index_missing"
        if not index.get("queryable", False):
            return False, "index_not_queryable"
        definition = index.get("latestDefinition") or index.get("definition") or {}
        fields = definition.get("fields", [])
        vector = next((f for f in fields if f.get("type") == "vector" and f.get("path") == VECTOR_PATH), None)
        if vector is None or vector.get("numDimensions") != self._dimensions:
            return False, "index_dimension_mismatch"
        filters = {f.get("path") for f in fields if f.get("type") == "filter"}
        if not set(REQUIRED_FILTER_PATHS) <= filters:
            return False, "index_missing_filter_fields"
        return True, "ready"
