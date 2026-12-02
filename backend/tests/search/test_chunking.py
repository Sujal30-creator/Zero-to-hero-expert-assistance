import pytest

from app.services.search.chunking import (
    build_task_input,
    chunk_hash,
    chunk_id,
    chunk_note,
    metadata_hash,
    normalize_content,
    note_content_hash,
    parse_due_date,
    sha256_hex,
    source_content_hash,
    state_id,
    task_content_hash,
    task_metadata,
)
from app.services.search.constants import (
    HARD_MAX_CHUNK,
    MIN_TAIL,
    OVERLAP_MAX,
    SINGLE_CHUNK_MAX,
    TARGET_CHUNK,
)


def para(n, size=300):
    return (f"Paragraph {n} talks about topic {n}. " * 40)[:size].rstrip() + "."


def long_note(paragraphs=8, size=500):
    return "\n\n".join(para(i, size) for i in range(paragraphs))


# --- single and multi chunk ---------------------------------------------------------


def test_short_note_is_one_chunk():
    specs = chunk_note("Short note about FastAPI.")
    assert len(specs) == 1
    assert (specs[0].chunk_index, specs[0].char_start, specs[0].char_end) == (0, 0, 25)
    assert specs[0].embed_text == "Short note about FastAPI."


def test_note_at_single_chunk_limit_is_one_chunk():
    assert len(chunk_note("x" * SINGLE_CHUNK_MAX)) == 1


def test_note_just_over_limit_is_split():
    assert len(chunk_note("word " * 400)) > 1


def test_empty_like_content_gives_one_chunk():
    assert len(chunk_note("a")) == 1


def test_offsets_reproduce_core_text_and_hash():
    content = long_note()
    norm = normalize_content(content)
    for spec in chunk_note(content):
        core = norm[spec.char_start:spec.char_end]
        assert core and core == core.strip()
        assert spec.core_hash == sha256_hex(core)
        assert core in spec.embed_text


def test_chunks_are_ordered_and_do_not_overlap_in_core_ranges():
    specs = chunk_note(long_note())
    assert [s.chunk_index for s in specs] == list(range(len(specs)))
    for a, b in zip(specs, specs[1:]):
        assert a.char_end <= b.char_start


def test_core_size_limits_and_target_packing():
    for spec in chunk_note(long_note(12, 500)):
        assert spec.char_end - spec.char_start <= HARD_MAX_CHUNK
    sizes = [s.char_end - s.char_start for s in chunk_note(long_note(12, 500))[:-1]]
    assert all(size <= TARGET_CHUNK + 1 for size in sizes)


def test_paragraph_boundaries_have_no_overlap():
    for spec in chunk_note(long_note()):
        assert spec.embed_text == normalize_content(long_note())[spec.char_start:spec.char_end]


def test_tail_fragment_merges_into_previous_chunk():
    body = long_note(4, 500) + "\n\nTiny tail."
    specs = chunk_note(body)
    assert "Tiny tail." in normalize_content(body)[specs[-1].char_start:specs[-1].char_end]
    assert specs[-1].char_end - specs[-1].char_start >= MIN_TAIL or len(specs) == 1


def test_heading_stays_with_its_following_paragraph():
    body = "\n\n".join([para(0, 1000), "# Section two", para(1, 900), para(2, 900)])
    norm = normalize_content(body)
    specs = chunk_note(body)
    heading_at = norm.index("# Section two")
    holder = [s for s in specs if s.char_start <= heading_at < s.char_end]
    assert len(holder) == 1
    assert holder[0].char_end > heading_at + len("# Section two") + 10


def test_long_paragraph_is_split_at_sentences_with_bounded_overlap():
    sentence = "This sentence is short and ends cleanly. "
    body = sentence * 120  # one 4,900 character paragraph
    specs = chunk_note(body)
    assert len(specs) > 2
    norm = normalize_content(body)
    overlaps = []
    for previous, current in zip(specs, specs[1:]):
        core = norm[current.char_start:current.char_end]
        overlap = current.embed_text[: len(current.embed_text) - len(core)].strip()
        overlaps.append(overlap)
        assert 0 < len(overlap) <= OVERLAP_MAX
        assert overlap in norm[previous.char_start:previous.char_end]
        assert overlap.endswith((".", "!", "?"))
    assert all(overlaps)
    assert all(s.char_end - s.char_start <= HARD_MAX_CHUNK for s in specs)


def test_single_giant_word_run_is_still_split():
    specs = chunk_note("a" * 5000)
    assert len(specs) >= 3
    assert all(s.char_end - s.char_start <= HARD_MAX_CHUNK for s in specs)


def test_ten_thousand_character_note_stays_within_call_budget():
    specs = chunk_note(("Sentence number one is here. " * 400)[:10000])
    assert len(specs) <= 12


def test_deterministic():
    content = long_note()
    assert chunk_note(content, ["a", "b"]) == chunk_note(content, ["a", "b"])


def test_crlf_and_cr_are_normalized_and_offsets_use_normalized_text():
    content = "First paragraph.\r\n\r\n" + ("Second paragraph text. " * 90)
    assert normalize_content(content).count("\r") == 0
    specs = chunk_note(content)
    norm = normalize_content(content)
    assert specs[0].core_hash == sha256_hex(norm[specs[0].char_start:specs[0].char_end])


def test_unicode_content_is_chunked_by_characters():
    body = "\n\n".join(f"Párrafo {i}: " + ("日本語のテキスト。" * 60) for i in range(6))
    specs = chunk_note(body)
    norm = normalize_content(body)
    assert specs and all(norm[s.char_start:s.char_end] for s in specs)


def test_tags_prefix_only_on_the_first_chunk():
    specs = chunk_note(long_note(), ["ml", "notes"])
    assert specs[0].embed_text.startswith("Tags: ml, notes.\n")
    assert all("Tags:" not in s.embed_text for s in specs[1:])
    assert chunk_note("hello", [])[0].embed_text == "hello"


def test_huge_tag_list_prefix_is_capped():
    specs = chunk_note("hello", ["tag" * 50 for _ in range(100)])
    assert len(specs[0].embed_text) < 700


def test_chunk_and_state_ids_are_deterministic():
    assert chunk_id("note", "665f", 2) == "note:665f:2"
    assert state_id("task", "665f") == "task:665f"


# --- task input -------------------------------------------------------------------------


def test_title_only_task_uses_title_as_text():
    result = build_task_input("Fix login bug", None)
    assert (result.title, result.text, result.has_description) == ("Fix login bug", "Fix login bug", False)


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
def test_blank_description_falls_back_to_title(blank):
    assert build_task_input("Title", blank).text == "Title"


def test_description_is_used_when_present():
    result = build_task_input("Title", "  Details here  ")
    assert result.text == "Details here" and result.has_description


def test_task_status_priority_and_due_date_never_enter_the_embedding_input():
    task = {"title": "Write docs", "description": "API docs", "status": "in_progress",
            "priority": "high", "due_date": "2026-06-11"}
    text = build_task_input(task["title"], task["description"]).text
    for forbidden in ("in_progress", "high", "2026-06-11"):
        assert forbidden not in text


# --- due dates and typed metadata -------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "  ", "tomorrow", "2026-13-01", "2026-02-30", "26-01-01",
                                   "2026-1-1", "2026-06-11T10:00:00", 20260611, ["2026-06-11"]])
def test_parse_due_date_rejects_everything_but_iso_dates(value):
    assert parse_due_date(value) is None


def test_parse_due_date_returns_utc_midnight():
    parsed = parse_due_date(" 2026-06-11 ")
    assert (parsed.year, parsed.month, parsed.day, parsed.hour) == (2026, 6, 11, 0)
    assert parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0


def test_task_metadata_is_typed():
    meta = task_metadata({"status": "todo", "priority": "high", "due_date": "2026-06-11"})
    assert isinstance(meta["status"], str) and isinstance(meta["priority"], str)
    assert meta["has_due_date"] is True
    assert meta["due_at"] == parse_due_date("2026-06-11")


def test_task_without_valid_due_date_has_no_due_at():
    meta = task_metadata({"status": "todo", "priority": "low", "due_date": "soon"})
    assert meta["has_due_date"] is False and "due_at" not in meta


def test_metadata_hash_changes_with_metadata_only():
    base = {"status": "todo", "priority": "low", "due_date": "2026-06-11"}
    assert metadata_hash(base) == metadata_hash(dict(base))
    for change in ({"status": "done"}, {"priority": "high"}, {"due_date": "2026-06-12"}, {"due_date": ""}):
        assert metadata_hash({**base, **change}) != metadata_hash(base)


# --- hashes --------------------------------------------------------------------------------------


def test_note_content_hash_is_tag_order_insensitive_and_newline_normalized():
    assert note_content_hash("T", "a\r\nb", ["x", "y"]) == note_content_hash("T", "a\nb", ["y", "x"])


@pytest.mark.parametrize("args", [("T2", "c", ["a"]), ("T", "c2", ["a"]), ("T", "c", ["a", "b"])])
def test_note_content_hash_changes_with_content(args):
    assert note_content_hash(*args) != note_content_hash("T", "c", ["a"])


def test_task_hash_and_dispatch():
    assert task_content_hash("T", None) == task_content_hash("T", "")
    assert task_content_hash("T", "d") != task_content_hash("T", "e")
    assert source_content_hash("task", {"title": "T", "description": "d"}) == task_content_hash("T", "d")
    assert source_content_hash("note", {"title": "T", "content": "c", "tags": []}) == note_content_hash("T", "c", [])


def test_chunk_hash_depends_on_input_title_model_and_dimensions():
    base = chunk_hash("text", "Title", "gemini-embedding-2", 768)
    assert base == chunk_hash("text", "Title", "gemini-embedding-2", 768)
    assert base != chunk_hash("text2", "Title", "gemini-embedding-2", 768)
    assert base != chunk_hash("text", "Title2", "gemini-embedding-2", 768)
    assert base != chunk_hash("text", "Title", "other-model", 768)
    assert base != chunk_hash("text", "Title", "gemini-embedding-2", 3072)


def test_chunk_hash_changes_with_indexing_version(monkeypatch):
    from app.services.search import chunking

    before = chunk_hash("text", "Title", "m", 768)
    monkeypatch.setattr(chunking, "INDEXING_VERSION", 2)
    assert chunk_hash("text", "Title", "m", 768) != before
