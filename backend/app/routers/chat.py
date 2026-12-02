"""POST /api/chat: the Notes Assistant. Authenticated, and limited to the caller's own Notes."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.config import settings
from app.dependencies import get_current_user, get_text_service
from app.routers.notes_search import get_note_search_service
from app.services.gemini import TextGenerationService
from app.services.notes_chat import NotesChatService
from app.services.search.note_search import NoteSearchService

router = APIRouter(prefix="/api/chat", tags=["Chat"])


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=4000)]


class ChatRequest(BaseModel):
    # The owner is never read from the body: unknown fields (user_id, owner_id) are rejected.
    model_config = ConfigDict(extra="forbid")
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


def get_chat_service(
    search: NoteSearchService = Depends(get_note_search_service),
    text_service: TextGenerationService = Depends(get_text_service),
) -> NotesChatService:
    return NotesChatService(search, text_service, settings)


@router.post("")
async def chat(
    payload: ChatRequest,
    current_user: dict = Depends(get_current_user),
    service: NotesChatService = Depends(get_chat_service),
):
    result = await service.reply(
        current_user["id"], payload.message, [t.model_dump() for t in payload.history]
    )
    return {
        "reply": result.reply,
        "grounded": result.grounded,
        "sources": [{"id": s.id, "title": s.title, "score": s.score} for s in result.sources],
        "retrieval": {"backend": result.backend, "prototype": result.prototype},
    }
