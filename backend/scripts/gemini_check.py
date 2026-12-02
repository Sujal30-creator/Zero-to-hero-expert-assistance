"""Manual Gemini connectivity check. Makes two small REAL API calls.

Run from the backend/ directory, only when you have set GEMINI_API_KEY yourself:

    python -m scripts.gemini_check

Exit codes: 0 success, 1 Gemini error, 2 not configured or settings invalid.
This script is not imported by the application or by the test suite. It prints
no keys and no environment values.
"""
import asyncio
import sys

PREVIEW_CHARS = 40


async def main() -> int:
    try:
        from app.core.config import settings
    except Exception as exc:  # pydantic ValidationError, e.g. missing MONGODB_URI
        fields = sorted(
            {str(err["loc"][0]) for err in getattr(exc, "errors", lambda: [])() if err.get("loc")}
        )
        print("Could not load backend settings. Check these settings in backend/.env:", ", ".join(fields) or "unknown")
        return 2

    if not settings.gemini_configured:
        print("GEMINI_API_KEY is not set. Add it to backend/.env and run again.")
        return 2

    from app.services.gemini import (
        EmbeddingService,
        GeminiClientProvider,
        GeminiError,
        TextGenerationService,
    )

    provider = GeminiClientProvider(settings)
    try:
        text_result = await TextGenerationService(provider, settings).generate_text(
            "Reply with the single word: ok", max_output_tokens=512
        )
        preview = text_result.text.strip().replace("\n", " ")[:PREVIEW_CHARS]
        print(f"[text]      model={text_result.model} status={text_result.status} "
              f"chars={len(text_result.text)} preview={preview!r}")
        if text_result.usage:
            usage = text_result.usage
            print(f"            tokens in={usage.input_tokens} out={usage.output_tokens} "
                  f"thought={usage.thought_tokens} total={usage.total_tokens}")

        embedding = await EmbeddingService(provider, settings).embed_query("connectivity test")
        print(f"[embedding] model={embedding.model} dimensions={embedding.dimensions}")
    except GeminiError as exc:
        print(f"Gemini check failed: {exc.code}: {exc.public_message}"
              + (f" (provider status {exc.provider_status})" if exc.provider_status else ""))
        return 1
    finally:
        await provider.aclose()

    print("Gemini connectivity check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
