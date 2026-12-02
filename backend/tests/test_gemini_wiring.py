"""Checks that the Gemini layer is wired into the existing app without changing it."""
from app.services.gemini import (
    EmbeddingService,
    GeminiClientProvider,
    GeminiError,
    TextGenerationService,
)


def test_app_registers_the_gemini_exception_handler():
    from app.main import app

    assert GeminiError in app.exception_handlers


# The API surface: the original routes plus POST /api/notes/search (semantic note search) and POST /api/chat (Notes Assistant).
EXISTING_PATHS = {
    "/api/auth/login",
    "/api/chat",
    "/api/auth/logout",
    "/api/auth/me",
    "/api/auth/register",
    "/api/documents",
    "/api/documents/upload",
    "/api/events",
    "/api/events/{event_id}",
    "/api/health",
    "/api/notes",
    "/api/notes/search",
    "/api/notes/{note_id}",
    "/api/preferences",
    "/api/tasks",
    "/api/tasks/{task_id}",
}


def test_http_routes_are_exactly_the_existing_ones():
    from app.main import app

    assert set(app.openapi()["paths"]) == EXISTING_PATHS


def test_service_providers_return_shared_services_and_work_without_a_key():
    from app import dependencies

    text = dependencies.get_text_service()
    embeddings = dependencies.get_embedding_service()
    assert isinstance(text, TextGenerationService)
    assert isinstance(embeddings, EmbeddingService)
    assert dependencies.get_text_service() is text
    assert isinstance(dependencies.gemini_provider, GeminiClientProvider)
    # The test environment has no Gemini key, as in a fresh checkout.
    assert dependencies.gemini_provider.is_configured is False


async def test_shutdown_hook_is_a_noop_when_no_client_was_created():
    from app import dependencies

    await dependencies.gemini_provider.aclose()
    await dependencies.gemini_provider.aclose()


def test_get_current_user_is_unchanged():
    import inspect

    from app.dependencies import get_current_user

    assert list(inspect.signature(get_current_user).parameters) == ["access_token"]
