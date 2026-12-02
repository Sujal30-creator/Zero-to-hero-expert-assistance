"""POST /api/notes/search: semantic similarity search over the signed-in user's Notes."""
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.config import settings
from app.db.mongo import get_db
from app.dependencies import gemini_provider, get_current_user
from app.services.search.constants import QUERY_MAX
from app.services.search.note_search import (
    EMBED_DIMENSIONS,
    NoteSearchService,
    make_embedding_service,
)
from app.services.search.ratelimit import SlidingWindowLimiter
from app.services.search.repository import MongoSearchRepository
from app.services.search.vectorstore import AtlasProbe

router = APIRouter(prefix="/api/notes", tags=["Notes"])

# One embedding service (the Phase 1 class on the shared provider, pinned to 768) and one limiter.
_embedding = make_embedding_service(gemini_provider, settings)
_limiter = SlidingWindowLimiter(settings.SEARCH_MAX_QUERIES_PER_MINUTE, 60.0)
_probe = AtlasProbe(get_db, settings, EMBED_DIMENSIONS)


class NoteSearchRequest(BaseModel):
    # The owner is never read from the body: unknown fields (user_id, owner_id) are rejected.
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=QUERY_MAX)]


def get_note_search_service() -> NoteSearchService:
    return NoteSearchService(
        repo=MongoSearchRepository(get_db()),
        embedding=_embedding,
        settings=settings,
        db_provider=get_db,
        probe=_probe,
        limiter=_limiter,
    )


@router.post("/search")
async def search_notes(
    payload: NoteSearchRequest,
    current_user: dict = Depends(get_current_user),
    service: NoteSearchService = Depends(get_note_search_service),
):
    outcome = await service.search(current_user["id"], payload.query)
    return {
        "query": payload.query,
        "backend": outcome.backend,
        "prototype": outcome.prototype,
        "dimensions": EMBED_DIMENSIONS,
        "results": [
            {
                "id": str(m.note["_id"]),
                "title": m.note["title"],
                "snippet": m.snippet,
                "score": round(m.score, 4),
            }
            for m in outcome.matches
        ],
        "indexing": {
            "notes_total": outcome.notes_total,
            "embedded_now": outcome.embedded_now,
            "pending": outcome.pending_notes,
            "failed": outcome.failed_notes,
        },
        "message": outcome.message,
    }
