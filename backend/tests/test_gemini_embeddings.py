import logging
import math

import pytest
from google.genai import errors as sdk_errors
from google.genai import types

from app.services.gemini import (
    GeminiAuthError,
    GeminiInvalidInputError,
    GeminiNotConfiguredError,
    GeminiRateLimitError,
    GeminiResponseError,
)
from app.services.gemini.embeddings import (
    MAX_EMBEDDING_INPUT_CHARS,
    EmbeddingResult,
    EmbeddingService,
    format_document,
    format_query,
)
from tests.conftest import (
    TEST_API_KEY,
    FakeProvider,
    make_embed_response,
    make_settings,
)

VECTOR = [0.1, -0.2, 0.3]


def build(embeddings=(), settings=None, configured=True):
    provider = FakeProvider(embeddings=embeddings, configured=configured)
    return EmbeddingService(provider, settings or make_settings()), provider


def sent_text(call):
    """The single text that was sent to embed_content."""
    contents = call["contents"]
    assert isinstance(contents, list) and len(contents) == 1
    content = contents[0]
    assert isinstance(content, types.Content)
    assert len(content.parts) == 1
    return content.parts[0].text


# --- formats ---------------------------------------------------------------------


def test_format_helpers_match_the_documented_formats():
    assert format_query("hello") == "task: search result | query: hello"
    assert format_document("body", "Title") == "title: Title | text: body"
    assert format_document("body", None) == "title: none | text: body"
    assert format_document("body", "   ") == "title: none | text: body"
    assert format_document("body", "") == "title: none | text: body"


async def test_query_is_embedded_with_the_search_instruction():
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_query("find my notes")
    assert sent_text(provider.embed_content.calls[0]) == "task: search result | query: find my notes"


async def test_document_with_title():
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_document("body text", title="My Title")
    assert sent_text(provider.embed_content.calls[0]) == "title: My Title | text: body text"


@pytest.mark.parametrize("title", [None, "", "   ", "\n"])
async def test_document_without_title_uses_none(title):
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_document("body text", title=title)
    assert sent_text(provider.embed_content.calls[0]) == "title: none | text: body text"


async def test_title_line_breaks_are_collapsed():
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_document("body", title="  Line one\nline   two\r\n")
    assert sent_text(provider.embed_content.calls[0]) == "title: Line one line two | text: body"


async def test_content_text_is_not_altered():
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_document("  line1\n\nline2  ", title="T")
    assert sent_text(provider.embed_content.calls[0]) == "title: T | text:   line1\n\nline2  "


# --- request shape -------------------------------------------------------------------


async def test_request_has_no_task_type_or_title_field_and_uses_configured_model():
    service, provider = build(
        [make_embed_response(VECTOR)], make_settings(GEMINI_EMBEDDING_MODEL="embed-x")
    )
    await service.embed_document("body", title="T")
    call = provider.embed_content.calls[0]
    assert call["model"] == "embed-x"
    config = call.get("config")
    assert config is None or (config.task_type is None and config.title is None)


async def test_exactly_one_content_with_one_part_is_sent():
    service, provider = build([make_embed_response(VECTOR)])
    await service.embed_query("q")
    sent_text(provider.embed_content.calls[0])  # asserts the structure


async def test_output_dimensionality_is_sent_only_when_configured():
    plain, plain_provider = build([make_embed_response(VECTOR)])
    await plain.embed_query("q")
    assert plain_provider.embed_content.calls[0].get("config") is None

    sized, sized_provider = build(
        [make_embed_response([0.0] * 768)], make_settings(GEMINI_EMBEDDING_DIMENSIONS=768)
    )
    await sized.embed_query("q")
    config = sized_provider.embed_content.calls[0]["config"]
    assert config.output_dimensionality == 768
    assert config.task_type is None


# --- results -----------------------------------------------------------------------------


@pytest.mark.parametrize("length", [3, 5, 768, 3072])
async def test_dimensions_follow_the_returned_vector(length):
    vector = [0.5] * length
    service, _ = build([make_embed_response(vector)])
    result = await service.embed_query("q")
    assert isinstance(result, EmbeddingResult)
    assert result.dimensions == length == len(result.values)
    assert result.model == "gemini-embedding-2"


async def test_values_are_floats():
    service, _ = build([make_embed_response([1, 2, 3.5])])
    result = await service.embed_query("q")
    assert result.values == [1.0, 2.0, 3.5]
    assert all(type(v) is float for v in result.values)


async def test_matching_configured_dimensions_are_accepted():
    service, _ = build(
        [make_embed_response([0.1] * 128)], make_settings(GEMINI_EMBEDDING_DIMENSIONS=128)
    )
    assert (await service.embed_query("q")).dimensions == 128


async def test_dimension_mismatch_with_configuration_is_a_response_error():
    service, _ = build(
        [make_embed_response([0.1] * 200)], make_settings(GEMINI_EMBEDDING_DIMENSIONS=128)
    )
    with pytest.raises(GeminiResponseError):
        await service.embed_query("q")


# --- malformed responses --------------------------------------------------------------------


class _Response:
    def __init__(self, embeddings):
        self.embeddings = embeddings


@pytest.mark.parametrize(
    "response",
    [
        None,
        _Response(None),
        _Response([]),
        make_embed_response(VECTOR, VECTOR),  # two vectors for one input
        make_embed_response([]),
        make_embed_response(None),
        make_embed_response("not a list"),
        make_embed_response([0.1, "x", 0.3]),
        make_embed_response([0.1, None, 0.3]),
        make_embed_response([0.1, True, 0.3]),
        make_embed_response([0.1, math.nan, 0.3]),
        make_embed_response([0.1, math.inf, 0.3]),
        make_embed_response([0.1, -math.inf, 0.3]),
    ],
)
async def test_malformed_responses_raise_response_error(response):
    service, provider = build([response])
    with pytest.raises(GeminiResponseError):
        await service.embed_query("q")
    assert len(provider.embed_content.calls) == 1  # not retried


# --- invalid input ----------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "   ", "\n\t", None, 42, ["a"]])
async def test_invalid_text_is_rejected_without_calling_the_provider(text):
    service, provider = build([make_embed_response(VECTOR)])
    with pytest.raises(GeminiInvalidInputError):
        await service.embed_query(text)
    with pytest.raises(GeminiInvalidInputError):
        await service.embed_document(text)
    assert provider.embed_content.calls == []


async def test_non_string_title_is_rejected():
    service, provider = build([make_embed_response(VECTOR)])
    with pytest.raises(GeminiInvalidInputError):
        await service.embed_document("body", title=123)
    assert provider.embed_content.calls == []


async def test_oversized_input_is_rejected_not_truncated():
    service, provider = build([make_embed_response(VECTOR)])
    too_long = "x" * MAX_EMBEDDING_INPUT_CHARS
    with pytest.raises(GeminiInvalidInputError):
        await service.embed_query(too_long)
    with pytest.raises(GeminiInvalidInputError):
        await service.embed_document(too_long, title="T")
    assert provider.embed_content.calls == []


async def test_input_just_under_the_limit_is_accepted():
    service, provider = build([make_embed_response(VECTOR)])
    text = "x" * (MAX_EMBEDDING_INPUT_CHARS - len(format_query("")))
    await service.embed_query(text)
    assert len(provider.embed_content.calls) == 1


# --- not configured -------------------------------------------------------------------------------


async def test_missing_key_raises_without_any_sdk_call():
    service, provider = build([make_embed_response(VECTOR)], configured=False)
    with pytest.raises(GeminiNotConfiguredError):
        await service.embed_query("q")
    with pytest.raises(GeminiNotConfiguredError):
        await service.embed_document("d")
    assert provider.embed_content.calls == []


# --- provider errors ------------------------------------------------------------------------------------


async def test_authentication_error_is_mapped_and_not_retried(sleeps):
    exc = sdk_errors.ClientError(
        400,
        {"error": {"message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}},
        None,
    )
    service, provider = build([exc])
    with pytest.raises(GeminiAuthError):
        await service.embed_query("q")
    assert len(provider.embed_content.calls) == 1
    assert sleeps == []


async def test_rate_limit_is_retried_then_succeeds(sleeps):
    limited = sdk_errors.ClientError(
        429, {"error": {"message": "slow", "status": "RESOURCE_EXHAUSTED"}}, None
    )
    service, provider = build([limited, limited, make_embed_response(VECTOR)])
    result = await service.embed_query("q")
    assert result.values == VECTOR
    assert len(provider.embed_content.calls) == 3
    assert len(sleeps) == 2


async def test_rate_limit_exhausts_retries(sleeps):
    limited = sdk_errors.ClientError(
        429, {"error": {"message": "slow", "status": "RESOURCE_EXHAUSTED"}}, None
    )
    service, provider = build([limited])
    with pytest.raises(GeminiRateLimitError):
        await service.embed_query("q")
    assert len(provider.embed_content.calls) == 3  # 1 attempt + 2 retries


async def test_timeout_is_retried(sleeps):
    service, provider = build([TimeoutError(), make_embed_response(VECTOR)])
    assert (await service.embed_query("q")).values == VECTOR
    assert len(provider.embed_content.calls) == 2


# --- privacy ----------------------------------------------------------------------------------------------


async def test_logs_never_contain_input_text_vectors_or_the_key(sleeps, caplog):
    caplog.set_level(logging.DEBUG, logger="app.gemini")
    private = "PRIVATE-DIARY-ENTRY about my health"
    boom = sdk_errors.ServerError(500, {"error": {"message": f"echo {private}"}}, None)
    service, _ = build([boom, make_embed_response([0.123456, 0.2, 0.3])])
    await service.embed_document(private, title="PRIVATE-TITLE")
    bad, _ = build([make_embed_response([])])
    with pytest.raises(GeminiResponseError):
        await bad.embed_query(private)
    for secret in (private, "PRIVATE-TITLE", "0.123456", TEST_API_KEY, "my health"):
        assert secret not in caplog.text
    assert "embed_document" in caplog.text
