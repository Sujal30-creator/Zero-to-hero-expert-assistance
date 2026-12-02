"""Phase 1's embedding service must send 768 for BOTH queries and documents."""
import pytest

from app.services.gemini import EmbeddingService, GeminiResponseError
from tests.conftest import FakeProvider, make_embed_response, make_settings

V768 = [0.01] * 768


def build(vector=V768, **overrides):
    provider = FakeProvider(embeddings=[make_embed_response(vector)])
    settings = make_settings(GEMINI_EMBEDDING_DIMENSIONS=768, **overrides)
    return EmbeddingService(provider, settings), provider


async def test_query_and_document_both_send_768():
    for method in ("query", "document"):
        service, provider = build()
        if method == "query":
            result = await service.embed_query("find my notes")
        else:
            result = await service.embed_document("body", title="Title")
        config = provider.embed_content.calls[0]["config"]
        assert config.output_dimensionality == 768
        assert config.task_type is None
        assert result.dimensions == 768


@pytest.mark.parametrize("method", ["query", "document"])
async def test_a_vector_of_another_length_is_rejected(method):
    service, _ = build(vector=[0.1] * 3072)
    with pytest.raises(GeminiResponseError):
        if method == "query":
            await service.embed_query("q")
        else:
            await service.embed_document("d", title="t")


async def test_without_the_setting_phase1_sends_no_dimension():
    # Documents the gap that the search layer closes with its own readiness check.
    provider = FakeProvider(embeddings=[make_embed_response([0.1] * 3072)])
    service = EmbeddingService(provider, make_settings())
    await service.embed_query("q")
    assert provider.embed_content.calls[0].get("config") is None
