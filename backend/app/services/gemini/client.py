"""Lazy, shared google-genai client."""
from typing import TYPE_CHECKING

from app.core.config import Settings
from app.services.gemini.errors import GeminiNotConfiguredError

if TYPE_CHECKING:
    from google import genai


class GeminiClientProvider:
    """Owns at most one google.genai.Client for the process.

    The SDK is imported and the client built on first use, so application
    startup never depends on the SDK or on a Gemini key being present.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: "genai.Client | None" = None

    @property
    def is_configured(self) -> bool:
        return self._settings.gemini_configured

    def get_client(self) -> "genai.Client":
        if not self.is_configured:
            raise GeminiNotConfiguredError()
        if self._client is None:
            from google import genai
            from google.genai import types

            settings = self._settings
            self._client = genai.Client(
                # Passed explicitly: pydantic-settings reads .env without exporting
                # it to os.environ, which is where the SDK would otherwise look.
                api_key=settings.GEMINI_API_KEY.get_secret_value(),
                http_options=types.HttpOptions(
                    timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000),  # milliseconds
                    # One attempt per SDK call. Retries are handled in retry.py so
                    # both SDK error families share a single policy.
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            )
        return self._client

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aio.aclose()
