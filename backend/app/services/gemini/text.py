"""Text generation through the Gemini Interactions API.

Everything specific to Interactions stays in this file, so callers depend only
on `TextGenerationService.generate_text` and `TextGenerationResult`.
"""
import logging
import re
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.services.gemini.client import GeminiClientProvider
from app.services.gemini.errors import GeminiInvalidInputError, GeminiResponseError
from app.services.gemini.retry import call_with_retry, log_event

# Guards against runaway input. The provider remains the source of truth for limits.
MAX_PROMPT_CHARS = 200_000
MAX_SYSTEM_INSTRUCTION_CHARS = 50_000
MAX_OUTPUT_TOKENS_LIMIT = 65_536
MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0

_MODEL_VERSION_RE = re.compile(r"^gemini-(\d+)(?:\.(\d+))?")
# Gemini 3.6 and later (including Gemini 4) ignore temperature, top_p and top_k.
_SAMPLING_IGNORED_FROM = (3, 6)


def model_accepts_sampling(model: str) -> bool:
    """False for models documented to ignore temperature. Unknown names return True."""
    match = _MODEL_VERSION_RE.match(model)
    if not match:
        return True
    version = (int(match.group(1)), int(match.group(2) or 0))
    return version < _SAMPLING_IGNORED_FROM


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None
    output_tokens: int | None
    thought_tokens: int | None
    total_tokens: int | None


@dataclass(frozen=True)
class TextGenerationResult:
    text: str
    model: str
    status: str
    usage: TokenUsage | None
    interaction_id: str | None  # for debugging only, never used to chain requests


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _extract_usage(interaction: Any) -> TokenUsage | None:
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return None
    return TokenUsage(
        input_tokens=_optional_int(getattr(usage, "total_input_tokens", None)),
        output_tokens=_optional_int(getattr(usage, "total_output_tokens", None)),
        thought_tokens=_optional_int(getattr(usage, "total_thought_tokens", None)),
        total_tokens=_optional_int(getattr(usage, "total_tokens", None)),
    )


class TextGenerationService:
    def __init__(self, provider: GeminiClientProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: str | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        model: str | None = None,
    ) -> TextGenerationResult:
        settings = self._settings
        self._validate(prompt, system_instruction, temperature, max_output_tokens, model)

        model_name = model.strip() if model else settings.GEMINI_TEXT_MODEL
        generation_config: dict[str, Any] = {
            "max_output_tokens": (
                max_output_tokens
                if max_output_tokens is not None
                else settings.GEMINI_DEFAULT_MAX_OUTPUT_TOKENS
            )
        }
        if temperature is not None:
            if model_accepts_sampling(model_name):
                generation_config["temperature"] = temperature
            else:
                log_event(
                    settings, logging.DEBUG, "temperature_ignored",
                    operation="generate_text", model=model_name,
                )

        request: dict[str, Any] = {
            "model": model_name,
            "input": prompt,
            "generation_config": generation_config,
            "store": settings.GEMINI_STORE_INTERACTIONS,
        }
        if system_instruction:
            request["system_instruction"] = system_instruction

        async def _call():
            client = self._provider.get_client()
            return await client.aio.interactions.create(**request)

        interaction = await call_with_retry("generate_text", model_name, settings, _call)
        return self._to_result(interaction, model_name)

    def _validate(self, prompt, system_instruction, temperature, max_output_tokens, model) -> None:
        if not isinstance(prompt, str) or not prompt.strip():
            raise GeminiInvalidInputError(detail="prompt must be a non-empty string")
        if len(prompt) > MAX_PROMPT_CHARS:
            raise GeminiInvalidInputError(detail="prompt too long")
        if system_instruction is not None:
            if not isinstance(system_instruction, str):
                raise GeminiInvalidInputError(detail="system_instruction must be a string")
            if len(system_instruction) > MAX_SYSTEM_INSTRUCTION_CHARS:
                raise GeminiInvalidInputError(detail="system_instruction too long")
        if temperature is not None:
            if (
                isinstance(temperature, bool)
                or not isinstance(temperature, (int, float))
                or not MIN_TEMPERATURE <= temperature <= MAX_TEMPERATURE
            ):
                raise GeminiInvalidInputError(detail="temperature out of range")
        if max_output_tokens is not None:
            if (
                isinstance(max_output_tokens, bool)
                or not isinstance(max_output_tokens, int)
                or not 1 <= max_output_tokens <= MAX_OUTPUT_TOKENS_LIMIT
            ):
                raise GeminiInvalidInputError(detail="max_output_tokens out of range")
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise GeminiInvalidInputError(detail="model must be a non-empty string")

    def _to_result(self, interaction: Any, model_name: str) -> TextGenerationResult:
        status = getattr(interaction, "status", None)
        text = getattr(interaction, "output_text", None)

        reason = None
        if status != "completed":
            reason = f"status={status}"
        elif not isinstance(text, str) or not text.strip():
            reason = "empty_text"
        if reason is not None:
            log_event(
                self._settings, logging.WARNING, "bad_response",
                operation="generate_text", model=model_name, reason=reason,
            )
            raise GeminiResponseError(detail=reason)

        return TextGenerationResult(
            text=text,
            model=model_name,
            status=status,
            usage=_extract_usage(interaction),
            interaction_id=getattr(interaction, "id", None) or None,
        )
