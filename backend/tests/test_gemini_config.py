import pytest
from pydantic import ValidationError

from tests.conftest import TEST_API_KEY, make_settings


def test_defaults():
    s = make_settings()
    assert s.GEMINI_TEXT_MODEL == "gemini-4-hydrogen"
    assert s.GEMINI_EMBEDDING_MODEL == "gemini-embedding-2"
    assert s.GEMINI_TIMEOUT_SECONDS == 60.0
    assert s.GEMINI_MAX_RETRIES == 2
    assert s.GEMINI_RETRY_INITIAL_DELAY_SECONDS == 1.0
    assert s.GEMINI_RETRY_MAX_DELAY_SECONDS == 20.0
    assert s.GEMINI_STORE_INTERACTIONS is False
    assert s.GEMINI_DEFAULT_MAX_OUTPUT_TOKENS == 1024
    assert s.GEMINI_EMBEDDING_DIMENSIONS is None


def test_model_ids_are_overridable_from_environment(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("GEMINI_TEXT_MODEL", "my-text-model")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "my-embedding-model")
    s = Settings(
        _env_file=None, MONGODB_URI="mongodb://x", JWT_SECRET_KEY="x"
    )
    assert s.GEMINI_TEXT_MODEL == "my-text-model"
    assert s.GEMINI_EMBEDDING_MODEL == "my-embedding-model"


def test_key_from_environment_is_a_secret(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("GEMINI_API_KEY", TEST_API_KEY)
    s = Settings(
        _env_file=None, MONGODB_URI="mongodb://x", JWT_SECRET_KEY="x"
    )
    assert s.gemini_configured is True
    assert s.GEMINI_API_KEY.get_secret_value() == TEST_API_KEY


@pytest.mark.parametrize("blank", [None, "", "   ", "\t\n"])
def test_blank_or_missing_key_means_not_configured(blank):
    s = make_settings(GEMINI_API_KEY=blank)
    assert s.GEMINI_API_KEY is None
    assert s.gemini_configured is False


def test_settings_load_without_any_gemini_key():
    # Existing app must start with no Gemini configuration at all.
    from app.core.config import Settings

    s = Settings(_env_file=None, MONGODB_URI="mongodb://x", JWT_SECRET_KEY="x")
    assert s.gemini_configured is False


def test_key_is_trimmed():
    s = make_settings(GEMINI_API_KEY=f"  {TEST_API_KEY}  ")
    assert s.GEMINI_API_KEY.get_secret_value() == TEST_API_KEY


def test_repr_and_str_hide_the_key():
    s = make_settings()
    assert TEST_API_KEY not in repr(s)
    assert TEST_API_KEY not in str(s)
    assert TEST_API_KEY not in s.model_dump_json()


@pytest.mark.parametrize(
    "field,value",
    [
        ("GEMINI_TIMEOUT_SECONDS", 0),
        ("GEMINI_TIMEOUT_SECONDS", -1),
        ("GEMINI_TIMEOUT_SECONDS", 601),
        ("GEMINI_MAX_RETRIES", -1),
        ("GEMINI_MAX_RETRIES", 7),
        ("GEMINI_RETRY_INITIAL_DELAY_SECONDS", 0),
        ("GEMINI_DEFAULT_MAX_OUTPUT_TOKENS", 0),
        ("GEMINI_DEFAULT_MAX_OUTPUT_TOKENS", 65537),
        ("GEMINI_EMBEDDING_DIMENSIONS", 64),
        ("GEMINI_EMBEDDING_DIMENSIONS", 4000),
    ],
)
def test_out_of_range_values_fail_and_name_the_setting(field, value):
    with pytest.raises(ValidationError) as exc:
        make_settings(**{field: value})
    message = str(exc.value)
    assert field in message
    assert TEST_API_KEY not in message


def test_initial_delay_must_not_exceed_max_delay():
    with pytest.raises(ValidationError) as exc:
        make_settings(
            GEMINI_RETRY_INITIAL_DELAY_SECONDS=30,
            GEMINI_RETRY_MAX_DELAY_SECONDS=5,
        )
    assert "GEMINI_RETRY_INITIAL_DELAY_SECONDS" in str(exc.value)
    assert TEST_API_KEY not in str(exc.value)


def test_blank_embedding_dimensions_means_unset():
    assert make_settings(GEMINI_EMBEDDING_DIMENSIONS="").GEMINI_EMBEDDING_DIMENSIONS is None


def test_valid_embedding_dimensions():
    assert make_settings(GEMINI_EMBEDDING_DIMENSIONS=768).GEMINI_EMBEDDING_DIMENSIONS == 768


def test_zero_retries_is_allowed():
    assert make_settings(GEMINI_MAX_RETRIES=0).GEMINI_MAX_RETRIES == 0
