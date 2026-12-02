from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.db.mongo import close_mongo_connection, connect_to_mongo, mongo
from app.dependencies import gemini_provider
from app.routers import auth, chat, documents, events, notes, notes_search, preferences, tasks
from app.services.gemini import register_gemini_exception_handlers
from app.services.search.errors import register_search_exception_handlers


@asynccontextmanager
async def lifespan(_: FastAPI):
    await connect_to_mongo()
    yield
    await gemini_provider.aclose()
    await close_mongo_connection()


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)
register_gemini_exception_handlers(app)
register_search_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(auth.router)
app.include_router(tasks.router)
app.include_router(notes.router)
app.include_router(notes_search.router)
app.include_router(chat.router)
app.include_router(events.router)
app.include_router(preferences.router)
app.include_router(documents.router)


@app.get("/api/health", tags=["Health"])
async def health_check():
    if mongo.client is None:
        raise HTTPException(status_code=503, detail="Database client not initialized.")
    await mongo.client.admin.command("ping")
    return {"status": "ok", "database": "connected"}
