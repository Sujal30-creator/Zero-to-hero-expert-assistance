from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class TaskFilter:
    """Structured Task filters. All values are typed: dates are datetimes, not strings."""

    statuses: tuple[str, ...] | None = None
    priorities: tuple[str, ...] | None = None
    due_before: datetime | None = None  # inclusive
    due_after: datetime | None = None  # inclusive
    has_due_date: bool | None = None

    @property
    def active(self) -> bool:
        return any(
            v is not None
            for v in (self.statuses, self.priorities, self.due_before, self.due_after, self.has_due_date)
        )


@dataclass(frozen=True)
class ChunkHit:
    chunk_id: str
    source_type: str
    source_id: Any
    chunk_index: int
    char_start: int
    char_end: int
    core_hash: str
    source_content_hash: str
    score: float


@dataclass(frozen=True)
class SearchResult:
    source_type: str
    doc: dict
    snippet: str | None
    score: float


@dataclass(frozen=True)
class StatusCounts:
    total: int
    indexed: int | None
    not_indexed: int | None
    needs_update: int | None
    failed: int
    dead: int
    approximate: bool = False


@dataclass(frozen=True)
class IndexOutcome:
    action: str  # noop | indexed | refreshed | removed | failed | dead | skipped
    embedded: int = 0
    error_code: str | None = None
