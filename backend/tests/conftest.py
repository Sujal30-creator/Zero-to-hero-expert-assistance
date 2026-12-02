"""Shared test setup.

Tests never use the network, a real Gemini key, or the developer's real .env.
"""
import os
from types import SimpleNamespace

# app.core.config builds a global Settings() at import time, so these must be
# set before anything imports `app`. Real environment variables take priority
# over .env files, so these also stop a developer's .env from leaking in.
# Captured BEFORE the dummy value is installed. The scratch-cluster safety guard
# uses it only to refuse a scratch hostname that equals the application's one.
ORIGINAL_ENV_MONGODB_URI = os.environ.get("MONGODB_URI")
ORIGINAL_ENV_MONGODB_DB_NAME = os.environ.get("MONGODB_DB_NAME")
os.environ["MONGODB_URI"] = "mongodb://test-host:27017"
os.environ["JWT_SECRET_KEY"] = "test-jwt-secret"
os.environ["GEMINI_API_KEY"] = ""
for _name in list(os.environ):
    if _name.startswith("GEMINI_") and _name != "GEMINI_API_KEY":
        del os.environ[_name]
    # Keep a developer's real SEARCH_* settings out of unit tests. SEARCH_TEST_* are
    # for the scratch-cluster integration suite only and are left alone.
    if _name.startswith("SEARCH_") and not _name.startswith("SEARCH_TEST_"):
        del os.environ[_name]

import pytest  # noqa: E402

TEST_API_KEY = "test-key-DO-NOT-LEAK"


def make_settings(**overrides):
    """Build Settings from explicit values only (never reads .env files)."""
    from app.core.config import Settings

    values = {
        "MONGODB_URI": "mongodb://test-host:27017",
        "JWT_SECRET_KEY": "test-jwt-secret",
        "GEMINI_API_KEY": TEST_API_KEY,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_interaction(
    text="ok",
    status="completed",
    usage=None,
    interaction_id="int-1",
):
    """A stand-in for the SDK's Interaction object."""
    return SimpleNamespace(
        id=interaction_id, status=status, output_text=text, usage=usage
    )


def make_usage(input_tokens=3, output_tokens=5, thought_tokens=7, total=15):
    return SimpleNamespace(
        total_input_tokens=input_tokens,
        total_output_tokens=output_tokens,
        total_thought_tokens=thought_tokens,
        total_tokens=total,
    )


def make_embed_response(*vectors):
    """A stand-in for the SDK's EmbedContentResponse."""
    return SimpleNamespace(
        embeddings=[SimpleNamespace(values=v) for v in vectors]
    )


class _Scripted:
    """Async callable that records kwargs and plays back scripted outcomes.

    An outcome that is an exception is raised, anything else is returned. The
    last outcome repeats once the script is exhausted.
    """

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        index = min(len(self.calls), len(self.outcomes)) - 1
        outcome = self.outcomes[index]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeProvider:
    """Stands in for GeminiClientProvider; no SDK involved."""

    def __init__(self, interactions=(), embeddings=(), configured=True):
        self.interactions_create = _Scripted(interactions)
        self.embed_content = _Scripted(embeddings)
        self.configured = configured
        self.client = SimpleNamespace(
            aio=SimpleNamespace(
                interactions=SimpleNamespace(create=self.interactions_create),
                models=SimpleNamespace(embed_content=self.embed_content),
            )
        )

    @property
    def is_configured(self):
        return self.configured

    def get_client(self):
        if not self.configured:
            from app.services.gemini import GeminiNotConfiguredError

            raise GeminiNotConfiguredError()
        return self.client


@pytest.fixture
def settings_factory():
    return make_settings


@pytest.fixture(autouse=True)
def block_real_sdk_client(monkeypatch):
    """Fail loudly if any test constructs a real google.genai.Client."""
    from google import genai

    def _blocked(*args, **kwargs):
        raise AssertionError("A test tried to create a real google.genai.Client")

    monkeypatch.setattr(genai, "Client", _blocked)


@pytest.fixture
def sleeps(monkeypatch):
    """Make retry backoff instant and record the requested delays."""
    from app.services.gemini import retry

    recorded = []

    async def _fake_sleep(seconds):
        recorded.append(seconds)

    monkeypatch.setattr(retry, "_sleep", _fake_sleep)
    return recorded
