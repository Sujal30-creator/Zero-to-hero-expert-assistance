from bson import ObjectId
from fastapi import Cookie, HTTPException, status
from app.core.config import settings
from app.db.mongo import get_db
from app.services.auth_service import decode_access_token
from app.services.gemini import (
    EmbeddingService,
    GeminiClientProvider,
    TextGenerationService,
)

# One shared Gemini client provider per process. It builds the SDK client lazily
# on first use, so a missing GEMINI_API_KEY never affects startup.
gemini_provider = GeminiClientProvider(settings)
_text_service = TextGenerationService(gemini_provider, settings)
_embedding_service = EmbeddingService(gemini_provider, settings)


def get_text_service() -> TextGenerationService:
    return _text_service


def get_embedding_service() -> EmbeddingService:
    return _embedding_service


async def get_current_user(access_token: str | None = Cookie(default=None)) -> dict:
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    user_id = decode_access_token(access_token)
    if not user_id or not ObjectId.is_valid(user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    db = get_db()
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )

    return {
        "id": str(user["_id"]),
        "full_name": user["full_name"],
        "email": user["email"],
        "created_at": user["created_at"],
    }
