from types import SimpleNamespace

import pytest
from google import genai
from google.genai.client import Client as RealClient

from app.services.gemini import GeminiNotConfiguredError
from app.services.gemini.client import GeminiClientProvider
from tests.conftest import TEST_API_KEY, make_settings


class RecordingClient:
    """Stands in for google.genai.Client and records how it was built."""

    instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.closed = 0
        RecordingClient.instances.append(self)

        async def _aclose():
            self.closed += 1

        self.aio = SimpleNamespace(aclose=_aclose)


@pytest.fixture
def recording(monkeypatch):
    RecordingClient.instances = []
    monkeypatch.setattr(genai, "Client", RecordingClient)
    return RecordingClient


def test_not_configured_has_no_client_and_never_touches_the_sdk():
    provider = GeminiClientProvider(make_settings(GEMINI_API_KEY=None))
    assert provider.is_configured is False
    # The autouse fixture makes a real Client() raise AssertionError.
    with pytest.raises(GeminiNotConfiguredError):
        provider.get_client()


def test_client_is_created_lazily(recording):
    provider = GeminiClientProvider(make_settings())
    assert provider.is_configured is True
    assert recording.instances == []
    provider.get_client()
    assert len(recording.instances) == 1


def test_client_is_created_once_and_reused(recording):
    provider = GeminiClientProvider(make_settings())
    first = provider.get_client()
    second = provider.get_client()
    assert first is second
    assert len(recording.instances) == 1


def test_client_is_built_with_explicit_key_timeout_and_sdk_retries_off(recording):
    provider = GeminiClientProvider(make_settings(GEMINI_TIMEOUT_SECONDS=12.5))
    provider.get_client()
    kwargs = recording.instances[0].kwargs
    assert kwargs["api_key"] == TEST_API_KEY
    options = kwargs["http_options"]
    assert options.timeout == 12500  # SDK expects milliseconds
    assert options.retry_options.attempts == 1  # our retry layer is the only one


def test_http_options_are_accepted_by_the_real_sdk_client(monkeypatch):
    # Construction does no network I/O; this checks our options are valid for 3.x.
    monkeypatch.setattr(genai, "Client", RealClient)
    client = GeminiClientProvider(make_settings()).get_client()
    assert hasattr(client.aio.interactions, "create")
    assert hasattr(client.aio.models, "embed_content")


async def test_aclose_closes_once_and_drops_the_client(recording):
    provider = GeminiClientProvider(make_settings())
    client = provider.get_client()
    await provider.aclose()
    assert client.closed == 1
    await provider.aclose()  # safe to repeat
    assert client.closed == 1
    provider.get_client()  # a fresh client is created after closing
    assert len(recording.instances) == 2


async def test_aclose_without_a_client_is_a_noop():
    provider = GeminiClientProvider(make_settings(GEMINI_API_KEY=None))
    await provider.aclose()


def test_key_is_not_in_provider_repr():
    provider = GeminiClientProvider(make_settings())
    assert TEST_API_KEY not in repr(provider)
