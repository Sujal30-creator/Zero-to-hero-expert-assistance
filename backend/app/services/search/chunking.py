"""Deterministic chunking, embedding-input building, hashing and typed Task metadata.

No I/O and no Gemini calls here. The Phase 1 `format_document` is reused so the
hash always matches what the embedding service really sends.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from app.services.gemini.embeddings import format_document
from app.services.search.constants import (
    HARD_MAX_CHUNK,
    INDEXING_VERSION,
    MAX_TAG_PREFIX,
    MIN_TAIL,
    OVERLAP_MAX,
    SINGLE_CHUNK_MAX,
    SOURCE_NOTE,
    SOURCE_TASK,
    TARGET_CHUNK,
)

_BLANK_LINE = re.compile(r"\n[ \t]*\n+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_DUE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ChunkSpec:
    """One chunk to embed. [char_start, char_end) is the core text in the normalized content."""

    chunk_index: int
    char_start: int
    char_end: int
    embed_text: str  # core text, plus overlap prefix and tag prefix when applicable
    core_hash: str


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_content(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def chunk_id(source_type: str, source_id: Any, chunk_index: int) -> str:
    return f"{source_type}:{source_id}:{chunk_index}"


def state_id(source_type: str, source_id: Any) -> str:
    return f"{source_type}:{source_id}"


# --- due dates and Task metadata ---------------------------------------------------


def parse_due_date(value: Any) -> datetime | None:
    """`YYYY-MM-DD` -> UTC midnight datetime. Anything else (None, "", bad text) -> None.

    The same function produces the stored `due_at` and revalidates the live Task.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _DUE_DATE.match(text):
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    return datetime(parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc)


def task_metadata(task: dict) -> dict:
    """Typed filter metadata stored on a Task chunk."""
    due_at = parse_due_date(task.get("due_date"))
    meta: dict[str, Any] = {
        "status": task.get("status"),
        "priority": task.get("priority"),
        "has_due_date": due_at is not None,
    }
    if due_at is not None:
        meta["due_at"] = due_at
    return meta


def metadata_hash(task: dict) -> str:
    meta = task_metadata(task)
    due = meta.get("due_at")
    return sha256_hex(
        json.dumps(
            [meta["status"], meta["priority"], due.isoformat() if due else None, meta["has_due_date"]]
        )
    )


# --- content hashes ---------------------------------------------------------------------


def note_content_hash(title: str, content: str, tags: list[str] | None) -> str:
    payload = {
        "t": title,
        "c": normalize_content(content),
        "g": sorted({t for t in (tags or []) if isinstance(t, str)}),
    }
    return sha256_hex(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def task_content_hash(title: str, description: str | None) -> str:
    return sha256_hex(
        json.dumps({"t": title, "d": description or ""}, sort_keys=True, ensure_ascii=False)
    )


def source_content_hash(source_type: str, doc: dict) -> str:
    if source_type == SOURCE_NOTE:
        return note_content_hash(doc.get("title", ""), doc.get("content", ""), doc.get("tags"))
    return task_content_hash(doc.get("title", ""), doc.get("description"))


def chunk_hash(embed_text: str, title: str, model: str, dimensions: int) -> str:
    formatted = format_document(embed_text, title)
    return sha256_hex(f"{formatted}|{model}|{dimensions}|{INDEXING_VERSION}")


# --- Note chunking ---------------------------------------------------------------------------


def _is_heading(block: str) -> bool:
    if "\n" in block:
        return False
    stripped = block.strip()
    return stripped.startswith("#") or (stripped.endswith(":") and len(stripped) <= 80)


def _blocks(norm: str) -> list[tuple[int, int]]:
    """Paragraph spans (start, end), trimmed, with headings glued to the next block."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for match in _BLANK_LINE.finditer(norm):
        spans.append((pos, match.start()))
        pos = match.end()
    spans.append((pos, len(norm)))
    cleaned: list[tuple[int, int]] = []
    for start, end in spans:
        while start < end and norm[start].isspace():
            start += 1
        while end > start and norm[end - 1].isspace():
            end -= 1
        if end > start:
            cleaned.append((start, end))
    glued: list[tuple[int, int]] = []
    i = 0
    while i < len(cleaned):
        start, end = cleaned[i]
        if _is_heading(norm[start:end]) and i + 1 < len(cleaned):
            end = cleaned[i + 1][1]
            i += 1
        glued.append((start, end))
        i += 1
    return glued


def _split_long(norm: str, start: int, end: int) -> list[tuple[int, int]]:
    """Split one over-long block at sentence boundaries, then at whitespace."""
    pieces: list[tuple[int, int]] = []
    sentences: list[tuple[int, int]] = []
    pos = start
    text = norm[start:end]
    for match in _SENTENCE_END.finditer(text):
        sentences.append((pos, start + match.start()))
        pos = start + match.end()
    sentences.append((pos, end))

    cur_start: int | None = None
    cur_end = start
    for s_start, s_end in sentences:
        if s_end - s_start > HARD_MAX_CHUNK:  # one giant sentence: cut at whitespace
            if cur_start is not None:
                pieces.append((cur_start, cur_end))
                cur_start = None
            p = s_start
            while s_end - p > HARD_MAX_CHUNK:
                cut = norm.rfind(" ", p, p + HARD_MAX_CHUNK)
                if cut <= p:
                    cut = p + HARD_MAX_CHUNK
                pieces.append((p, cut))
                p = cut
                while p < s_end and norm[p].isspace():
                    p += 1
            if p < s_end:
                pieces.append((p, s_end))
            continue
        if cur_start is None:
            cur_start, cur_end = s_start, s_end
        elif s_end - cur_start <= TARGET_CHUNK:
            cur_end = s_end
        else:
            pieces.append((cur_start, cur_end))
            cur_start, cur_end = s_start, s_end
    if cur_start is not None:
        pieces.append((cur_start, cur_end))
    return pieces


def _overlap_prefix(previous_core: str) -> str:
    """Last whole sentence(s) of the previous chunk, at most OVERLAP_MAX characters."""
    sentences = _SENTENCE_END.split(previous_core.strip())
    prefix = ""
    for sentence in reversed(sentences):
        candidate = sentence if not prefix else f"{sentence} {prefix}"
        if len(candidate) > OVERLAP_MAX:
            break
        prefix = candidate
    return prefix


def _tag_prefix(tags: list[str] | None) -> str:
    clean = [t.strip() for t in (tags or []) if isinstance(t, str) and t.strip()]
    if not clean:
        return ""
    text = "Tags: " + ", ".join(clean)
    return text[:MAX_TAG_PREFIX] + ".\n"


def chunk_note(content: str, tags: list[str] | None = None) -> list[ChunkSpec]:
    """Split a Note body. Offsets refer to normalize_content(content). Deterministic."""
    norm = normalize_content(content)
    tag_prefix = _tag_prefix(tags)
    if len(norm) <= SINGLE_CHUNK_MAX:
        cores = [(0, len(norm), "")]
    else:
        cores = _plan_long_note(norm)
    specs: list[ChunkSpec] = []
    for index, (start, end, overlap) in enumerate(cores):
        core = norm[start:end]
        text = core
        if overlap:
            text = f"{overlap}\n{core}"
        if index == 0 and tag_prefix:
            text = tag_prefix + text
        specs.append(ChunkSpec(index, start, end, text, sha256_hex(core)))
    return specs


def _plan_long_note(norm: str) -> list[tuple[int, int, str]]:
    plan: list[list] = []  # [start, end, overlap]
    cur: list[int] | None = None

    def flush() -> None:
        nonlocal cur
        if cur is not None:
            plan.append([cur[0], cur[1], ""])
            cur = None

    for b_start, b_end in _blocks(norm):
        if b_end - b_start > HARD_MAX_CHUNK:
            flush()
            for n, (p_start, p_end) in enumerate(_split_long(norm, b_start, b_end)):
                overlap = _overlap_prefix(norm[plan[-1][0]:plan[-1][1]]) if n > 0 and plan else ""
                plan.append([p_start, p_end, overlap])
            continue
        if cur is None:
            cur = [b_start, b_end]
        elif b_end - cur[0] <= TARGET_CHUNK:
            cur[1] = b_end
        else:
            flush()
            cur = [b_start, b_end]
    flush()

    if len(plan) > 1:
        last_start, last_end, _ = plan[-1]
        if last_end - last_start < MIN_TAIL and last_end - plan[-2][0] <= HARD_MAX_CHUNK:
            plan[-2][1] = last_end
            plan.pop()
    return [(s, e, o) for s, e, o in plan]


# --- Task input ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskInput:
    title: str
    text: str  # description when non-blank, else the title (Phase 1 rejects blank text)
    has_description: bool


def build_task_input(title: str, description: str | None) -> TaskInput:
    desc = description.strip() if isinstance(description, str) else ""
    return TaskInput(title=title, text=desc or title, has_description=bool(desc))
