import logging

import pytest
from google.genai import errors as sdk_errors

from app.services.gemini import (
    GeminiAuthError,
    GeminiInvalidInputError,
    GeminiNotConfiguredError,
    GeminiResponseError,
    GeminiServerError,
    GeminiTimeoutError,
)
from app.services.gemini.text import (
    MAX_PROMPT_CHARS,
    MAX_SYSTEM_INSTRUCTION_CHARS,
    TextGenerationResult,
    TextGenerationService,
    model_accepts_sampling,
)
from tests.conftest import (
    TEST_API_KEY,
    FakeProvider,
    make_interaction,
    make_settings,
    make_usage,
)


def build(interactions=(), settings=None, configured=True):
    provider = FakeProvider(interactions=interactions, configured=configured)
    service = TextGenerationService(provider, settings or make_settings())
    return service, provider


# --- success ------------------------------------------------------------------


async def test_returns_generated_text_and_metadata():
    service, _ = build([make_interaction("Hello there", usage=make_usage())])
    result = await service.generate_text("Say hello")
    assert isinstance(result, TextGenerationResult)
    assert result.text == "Hello there"
    assert result.model == "gemini-4-hydrogen"
    assert result.status == "completed"
    assert result.interaction_id == "int-1"
    assert (
        result.usage.input_tokens,
        result.usage.output_tokens,
        result.usage.thought_tokens,
        result.usage.total_tokens,
    ) == (3, 5, 7, 15)


async def test_request_uses_interactions_api_with_expected_arguments():
    service, provider = build([make_interaction()])
    await service.generate_text("Prompt text")
    (call,) = provider.interactions_create.calls
    assert call == {
        "model": "gemini-4-hydrogen",
        "input": "Prompt text",
        "store": False,
        "generation_config": {"max_output_tokens": 1024},
    }


async def test_system_instruction_and_max_tokens_are_forwarded():
    service, provider = build([make_interaction()])
    await service.generate_text(
        "Prompt", system_instruction="Be brief.", max_output_tokens=200
    )
    call = provider.interactions_create.calls[0]
    assert call["system_instruction"] == "Be brief."
    assert call["generation_config"]["max_output_tokens"] == 200


async def test_default_token_limit_comes_from_settings():
    service, provider = build(
        [make_interaction()], make_settings(GEMINI_DEFAULT_MAX_OUTPUT_TOKENS=321)
    )
    await service.generate_text("Prompt")
    assert provider.interactions_create.calls[0]["generation_config"]["max_output_tokens"] == 321


async def test_model_comes_from_settings_and_can_be_overridden():
    service, provider = build(
        [make_interaction()], make_settings(GEMINI_TEXT_MODEL="configured-model")
    )
    first = await service.generate_text("Prompt")
    second = await service.generate_text("Prompt", model="override-model")
    assert first.model == "configured-model"
    assert second.model == "override-model"
    assert [c["model"] for c in provider.interactions_create.calls] == [
        "configured-model",
        "override-model",
    ]


async def test_store_is_enabled_only_when_configured():
    service, provider = build(
        [make_interaction()], make_settings(GEMINI_STORE_INTERACTIONS=True)
    )
    await service.generate_text("Prompt")
    assert provider.interactions_create.calls[0]["store"] is True


async def test_missing_usage_is_none_not_an_error():
    service, _ = build([make_interaction(usage=None)])
    assert (await service.generate_text("Prompt")).usage is None


async def test_text_is_returned_as_provided():
    service, _ = build([make_interaction("  keep spacing\n")])
    assert (await service.generate_text("Prompt")).text == "  keep spacing\n"


# --- sampling rule --------------------------------------------------------------


@pytest.mark.parametrize(
    "model,accepts",
    [
        ("gemini-4-hydrogen", False),
        ("gemini-4-carbon", False),
        ("gemini-3.6-flash", False),
        ("gemini-3.8-flash", False),
        ("gemini-3.5-flash-lite", True),
        ("gemini-3.1-pro-preview", True),
        ("gemini-2.5-flash-lite", True),
        ("gemini-flash-latest", True),
        ("some-custom-model", True),
    ],
)
def test_model_accepts_sampling(model, accepts):
    assert model_accepts_sampling(model) is accepts


async def test_temperature_is_omitted_for_gemini_4():
    service, provider = build([make_interaction()])
    await service.generate_text("Prompt", temperature=0.2)
    assert "temperature" not in provider.interactions_create.calls[0]["generation_config"]


async def test_temperature_is_sent_for_models_that_accept_it():
    service, provider = build(
        [make_interaction()], make_settings(GEMINI_TEXT_MODEL="gemini-2.5-flash-lite")
    )
    await service.generate_text("Prompt", temperature=0.2)
    assert provider.interactions_create.calls[0]["generation_config"]["temperature"] == 0.2


async def test_temperature_zero_is_sent_when_accepted():
    service, provider = build(
        [make_interaction()], make_settings(GEMINI_TEXT_MODEL="gemini-2.5-flash-lite")
    )
    await service.generate_text("Prompt", temperature=0.0)
    assert provider.interactions_create.calls[0]["generation_config"]["temperature"] == 0.0


# --- invalid input -----------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"prompt": ""},
        {"prompt": "   \n\t"},
        {"prompt": "x" * (MAX_PROMPT_CHARS + 1)},
        {"prompt": "ok", "system_instruction": "y" * (MAX_SYSTEM_INSTRUCTION_CHARS + 1)},
        {"prompt": "ok", "temperature": -0.1},
        {"prompt": "ok", "temperature": 2.1},
        {"prompt": "ok", "max_output_tokens": 0},
        {"prompt": "ok", "max_output_tokens": 65537},
        {"prompt": "ok", "max_output_tokens": True},
        {"prompt": "ok", "model": "  "},
        {"prompt": None},
        {"prompt": 123},
    ],
)
async def test_invalid_input_is_rejected_without_calling_the_provider(kwargs):
    service, provider = build([make_interaction()])
    with pytest.raises(GeminiInvalidInputError):
        await service.generate_text(**kwargs)
    assert provider.interactions_create.calls == []


async def test_boundary_values_are_accepted():
    service, provider = build([make_interaction()])
    await service.generate_text(
        "x" * MAX_PROMPT_CHARS, temperature=2.0, max_output_tokens=65536
    )
    assert len(provider.interactions_create.calls) == 1


# --- bad responses --------------------------------------------------------------------


@pytest.mark.parametrize(
    "interaction",
    [
        make_interaction(text=""),
        make_interaction(text="   \n"),
        make_interaction(text=None),
        make_interaction(text=123),
        make_interaction(status="failed"),
        make_interaction(status="incomplete"),
        make_interaction(status="budget_exceeded"),
        make_interaction(status=None),
        None,
    ],
)
async def test_unusable_responses_raise_response_error(interaction):
    service, provider = build([interaction])
    with pytest.raises(GeminiResponseError):
        await service.generate_text("Prompt")
    assert len(provider.interactions_create.calls) == 1  # not retried


# --- not configured ---------------------------------------------------------------------


async def test_missing_key_raises_without_any_sdk_call():
    service, provider = build([make_interaction()], configured=False)
    with pytest.raises(GeminiNotConfiguredError):
        await service.generate_text("Prompt")
    assert provider.interactions_create.calls == []


# --- provider errors -----------------------------------------------------------------------


async def test_authentication_error_is_mapped_and_not_retried(sleeps):
    exc = sdk_errors.ClientError(
        401, {"error": {"message": "bad key", "status": "UNAUTHENTICATED"}}, None
    )
    service, provider = build([exc])
    with pytest.raises(GeminiAuthError):
        await service.generate_text("Prompt")
    assert len(provider.interactions_create.calls) == 1
    assert sleeps == []


async def test_transient_errors_are_retried_then_succeed(sleeps):
    server = sdk_errors.ServerError(503, {"error": {"message": "x", "status": "UNAVAILABLE"}}, None)
    service, provider = build([server, TimeoutError(), make_interaction("finally")])
    result = await service.generate_text("Prompt")
    assert result.text == "finally"
    assert len(provider.interactions_create.calls) == 3
    assert len(sleeps) == 2


async def test_retries_exhausted_raises_the_last_error(sleeps):
    server = sdk_errors.ServerError(500, {"error": {"message": "x"}}, None)
    service, provider = build([server, server, TimeoutError()])
    with pytest.raises(GeminiTimeoutError):
        await service.generate_text("Prompt")
    assert len(provider.interactions_create.calls) == 3


async def test_server_error_without_retries_fails_fast(sleeps):
    server = sdk_errors.ServerError(500, {"error": {"message": "x"}}, None)
    service, provider = build([server], make_settings(GEMINI_MAX_RETRIES=0))
    with pytest.raises(GeminiServerError):
        await service.generate_text("Prompt")
    assert len(provider.interactions_create.calls) == 1


# --- privacy ------------------------------------------------------------------------------------


async def test_logs_never_contain_prompts_responses_or_the_key(sleeps, caplog):
    caplog.set_level(logging.DEBUG, logger="app.gemini")
    prompt = "PRIVATE-PROMPT-my medical notes"
    system = "PRIVATE-SYSTEM-instruction"
    answer = "PRIVATE-ANSWER-text"
    boom = sdk_errors.ServerError(500, {"error": {"message": f"echo {prompt}"}}, None)
    service, _ = build([boom, make_interaction(answer)])
    await service.generate_text(prompt, system_instruction=system)
    bad_service, _ = build([make_interaction(text="")])
    with pytest.raises(GeminiResponseError):
        await bad_service.generate_text(prompt)
    for secret in (prompt, system, answer, TEST_API_KEY, "my medical notes"):
        assert secret not in caplog.text
    assert "generate_text" in caplog.text
