"""Semantic similarity search over one user's Notes (MVP).

* Embeddings come from the Phase 1 `EmbeddingService`, always at 768 dimensions.
* Vectors are stored in `search_chunks` in the approved shape, so moving to Atlas Vector Search later
  means creating the vector index and nothing else.
* Retrieval is Atlas `$vectorSearch` when its index exists and is queryable. Otherwise it is a
  PROTOTYPE: cosine similarity over this owner's vectors, small datasets only. The result says which one
  ran, so the prototype is never presented as Atlas Vector Search.
* Notes are only read. Embeddings are created and refreshed lazily at search time, at most
  MAX_NEW_EMBEDDINGS_PER_REQUEST per request, so this is not a bulk backfill.
"""
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.services.gemini import (
    EmbeddingService,
    GeminiAuthError,
    GeminiClientProvider,
    GeminiError,
    GeminiInvalidInputError,
    GeminiModelNotFoundError,
    GeminiNotConfiguredError,
    GeminiQuotaExceededError,
    GeminiRateLimitError,
    GeminiResponseError,
)
from app.services.gemini.retry import log_event
from app.services.search.chunking import (
    chunk_hash,
    chunk_id,
    chunk_note,
    normalize_content,
    note_content_hash,
    sha256_hex,
)
from app.services.search.constants import INDEXING_VERSION, SNIPPET_MAX, SOURCE_NOTE
from app.services.search.errors import SearchRateLimitedError, SearchUnavailableError, SearchUnsupportedError
from app.services.search.models import ChunkHit
from app.services.search.ratelimit import SlidingWindowLimiter
from app.services.search.repository import MongoSearchRepository, utcnow
from app.services.search.vectorstore import AtlasProbe, AtlasVectorStore, ScanVectorStore

EMBED_DIMENSIONS = 768
TOP_K = 5
CHUNK_CANDIDATES = 25  # chunks fetched before collapsing to one result per note
MAX_NOTES = 200  # same cap as GET /api/notes
MAX_NEW_EMBEDDINGS_PER_REQUEST = 30
BACKEND_ATLAS = "atlas-vector-search"
BACKEND_PROTOTYPE = "prototype-cosine"

# Errors that affect every note, so retrying other notes is pointless. Anything else is skipped per note.
_SYSTEMIC = (
    GeminiAuthError,
    GeminiNotConfiguredError,
    GeminiQuotaExceededError,
    GeminiRateLimitError,
    GeminiModelNotFoundError,
)

logger = logging.getLogger("app.search")


def make_embedding_service(provider: GeminiClientProvider, settings: Settings) -> EmbeddingService:
    """The Phase 1 service, pinned to 768 dimensions whatever the environment says.

    It reuses the shared provider, so there is still exactly one Gemini client.
    """
    return EmbeddingService(provider, settings.model_copy(update={"GEMINI_EMBEDDING_DIMENSIONS": EMBED_DIMENSIONS}))


@dataclass(frozen=True)
class NoteMatch:
    note: dict
    snippet: str
    score: float


@dataclass
class NoteSearchOutcome:
    matches: list[NoteMatch]
    backend: str
    prototype: bool
    notes_total: int = 0
    embedded_now: int = 0
    pending_notes: int = 0
    failed_notes: int = 0
    message: str | None = None
    notes: list[str] = field(default_factory=list)


def make_snippet(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= SNIPPET_MAX else flat[: SNIPPET_MAX - 1].rstrip() + "…"


class NoteSearchService:
    def __init__(
        self,
        repo: MongoSearchRepository,
        embedding: Any,
        settings: Settings,
        db_provider,
        probe: AtlasProbe | None = None,
        limiter: SlidingWindowLimiter | None = None,
    ) -> None:
        self._repo = repo
        self._embedding = embedding
        self._settings = settings
        self._db_provider = db_provider
        self._probe = probe
        self._limiter = limiter

    # ---- public ----
    async def search(self, owner_id: str, query: str) -> NoteSearchOutcome:
        query = (query or "").strip()
        if not query:
            raise GeminiInvalidInputError(detail="empty query")
        if self._limiter is not None:
            wait = self._limiter.check(owner_id)
            if wait is not None:
                raise SearchRateLimitedError(retry_after=wait)

        notes = await self._repo.page_sources(SOURCE_NOTE, None, MAX_NOTES, owner_id)
        store, backend = await self._select_store()
        prototype = backend == BACKEND_PROTOTYPE
        if not notes:
            return NoteSearchOutcome([], backend, prototype, message="You have no notes yet.")

        embedded, pending, failed = await self.sync_owner(owner_id, notes)

        vector = (await self._embedding.embed_query(query)).values
        hits = await store.search(
            owner_id=owner_id, vector=vector, model=self._settings.GEMINI_EMBEDDING_MODEL,
            source_types=[SOURCE_NOTE], task_filter=None, limit=CHUNK_CANDIDATES,
        )
        matches = self._to_matches(hits, notes)
        outcome = NoteSearchOutcome(
            matches=matches, backend=backend, prototype=prototype, notes_total=len(notes),
            embedded_now=embedded, pending_notes=pending, failed_notes=failed,
        )
        if not matches:
            outcome.message = (
                "Some notes are still being indexed. Search again in a moment."
                if pending
                else "No matching notes were found."
            )
        return outcome

    async def sync_owner(self, owner_id: str, notes: list[dict]) -> tuple[int, int, int]:
        """Create or refresh embeddings for this owner's notes. Returns (embedded, pending, failed)."""
        model = self._settings.GEMINI_EMBEDDING_MODEL
        owner_chunks = await self._repo.page_chunks(None, 10_000, owner_id)
        live_ids = {n["_id"] for n in notes}

        orphans = [c["_id"] for c in owner_chunks if c.get("source_type") == SOURCE_NOTE and c["source_id"] not in live_ids]
        if orphans:  # embeddings of deleted notes. Only this owner's chunks are ever listed here.
            await self._repo.delete_chunk_ids(orphans)

        by_source: dict[Any, dict[int, dict]] = defaultdict(dict)
        for c in owner_chunks:
            if c.get("source_type") == SOURCE_NOTE and c["source_id"] in live_ids:
                by_source[c["source_id"]][c["chunk_index"]] = c

        budget = MAX_NEW_EMBEDDINGS_PER_REQUEST
        embedded = pending = failed = 0
        for note in notes:
            existing = by_source.get(note["_id"], {})
            specs = chunk_note(note.get("content", ""), note.get("tags"))
            title = note.get("title", "")
            content_hash = note_content_hash(title, note.get("content", ""), note.get("tags"))
            incomplete = False
            skipped = False
            for spec in specs:
                wanted = chunk_hash(spec.embed_text, title, model, EMBED_DIMENSIONS)
                current = existing.get(spec.chunk_index)
                shared = {
                    "chunk_count": len(specs),
                    "char_start": spec.char_start,
                    "char_end": spec.char_end,
                    "core_hash": spec.core_hash,
                    "source_content_hash": content_hash,
                    "source_updated_at": note.get("updated_at"),
                }
                if current and current.get("chunk_hash") == wanted and current.get("embedding_dimensions") == EMBED_DIMENSIONS:
                    # Same text, same model, same size: reuse the stored vector. Refresh bookkeeping only.
                    if any(current.get(k) != v for k, v in shared.items() if k != "source_updated_at"):
                        await self._repo.update_chunk_fields(current["_id"], owner_id, shared)
                    continue
                if budget <= 0:
                    incomplete = True
                    continue
                try:
                    result = await self._embedding.embed_document(spec.embed_text, title=title)
                    if result.dimensions != EMBED_DIMENSIONS:
                        raise GeminiResponseError(detail="dimension_mismatch")
                except _SYSTEMIC:
                    raise
                except GeminiError as exc:
                    log_event(self._settings, logging.WARNING, "note_embed_skipped", error=exc.code)
                    skipped = True
                    continue
                await self._repo.upsert_chunk(
                    {
                        "_id": chunk_id(SOURCE_NOTE, note["_id"], spec.chunk_index),
                        "owner_id": owner_id,
                        "source_type": SOURCE_NOTE,
                        "source_id": note["_id"],
                        "chunk_index": spec.chunk_index,
                        "chunk_hash": wanted,
                        "embedding": result.values,
                        "embedding_model": model,
                        "embedding_dimensions": EMBED_DIMENSIONS,
                        "indexing_version": INDEXING_VERSION,
                        "indexed_at": utcnow(),
                        **shared,
                    }
                )
                budget -= 1
                embedded += 1
            extras = [i for i in existing if i >= len(specs)]
            if extras:
                await self._repo.delete_chunks(SOURCE_NOTE, note["_id"], owner_id, from_index=len(specs))
            if incomplete:
                pending += 1
            if skipped:
                failed += 1
        return embedded, pending, failed

    # ---- internals ----
    async def _select_store(self):
        mode = self._settings.SEARCH_VECTOR_BACKEND
        atlas_ok, reason = (False, "not_checked")
        if mode in ("auto", "atlas") and self._probe is not None:
            atlas_ok, reason = await self._probe.check()
        if mode == "atlas" and not atlas_ok:
            if reason == "search_unsupported":
                raise SearchUnsupportedError(detail=reason)
            raise SearchUnavailableError(detail=f"atlas not ready: {reason}")
        if atlas_ok:
            return AtlasVectorStore(self._db_provider(), self._settings), BACKEND_ATLAS
        return ScanVectorStore(self._repo, self._settings), BACKEND_PROTOTYPE

    def _to_matches(self, hits: list[ChunkHit], notes: list[dict]) -> list[NoteMatch]:
        by_id = {n["_id"]: n for n in notes}  # loaded with the owner filter
        best: dict[Any, ChunkHit] = {}
        for hit in hits:
            if hit.source_type != SOURCE_NOTE or hit.source_id not in by_id:
                continue  # not one of this owner's live notes
            if hit.source_id not in best or hit.score > best[hit.source_id].score:
                best[hit.source_id] = hit
        matches: list[NoteMatch] = []
        for source_id, hit in best.items():
            note = by_id[source_id]
            snippet = self._verified_snippet(hit, note)
            if snippet is None:
                continue  # chunk no longer matches the live note
            matches.append(NoteMatch(note=note, snippet=snippet, score=hit.score))
        matches.sort(key=lambda m: m.score, reverse=True)
        return matches[:TOP_K]

    @staticmethod
    def _verified_snippet(hit: ChunkHit, note: dict) -> str | None:
        live_hash = note_content_hash(note.get("title", ""), note.get("content", ""), note.get("tags"))
        if hit.source_content_hash != live_hash:
            return None
        norm = normalize_content(note.get("content", ""))
        if not 0 <= hit.char_start <= hit.char_end <= len(norm):
            return None
        core = norm[hit.char_start:hit.char_end]
        if sha256_hex(core) != hit.core_hash:
            return None
        return make_snippet(core)
