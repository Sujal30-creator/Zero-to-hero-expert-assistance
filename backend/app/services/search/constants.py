"""Fixed values for semantic search. Changing chunking or input rules means bumping INDEXING_VERSION."""

INDEXING_VERSION = 1

CHUNKS_COLLECTION = "search_chunks"
STATE_COLLECTION = "search_index_state"
RUNS_COLLECTION = "search_backfill_runs"

SOURCE_NOTE = "note"
SOURCE_TASK = "task"
SOURCE_TYPES = (SOURCE_NOTE, SOURCE_TASK)
SOURCE_COLLECTIONS = {SOURCE_NOTE: "notes", SOURCE_TASK: "tasks"}

# Note chunking (characters of normalized content)
SINGLE_CHUNK_MAX = 1800
TARGET_CHUNK = 1200
HARD_MAX_CHUNK = 1800
MIN_TAIL = 200
OVERLAP_MAX = 150
MAX_TAG_PREFIX = 500

# Search
QUERY_MAX = 500
LIMIT_DEFAULT = 10
LIMIT_MAX = 20
CHUNK_OVERFETCH = 5
CHUNK_LIMIT_MAX = 100
SNIPPET_MAX = 240
NUM_CANDIDATES_MIN = 100
NUM_CANDIDATES_FACTOR = 20
NUM_CANDIDATES_MAX = 10_000
READINESS_TTL_SECONDS = 60.0
STATUS_MAX_TIME_MS = 2000

# Indexing failure backoff after the Phase 1 retries are exhausted
BACKOFF_SCHEDULE_SECONDS = (60, 300, 1800, 7200, 21600)

# Vector index
VECTOR_PATH = "embedding"
REQUIRED_FILTER_PATHS = (
    "owner_id",
    "source_type",
    "embedding_model",
    "status",
    "priority",
    "due_at",
    "has_due_date",
)

# Regular (non-search) indexes, created only by scripts/search_setup.py
REGULAR_INDEXES = {
    CHUNKS_COLLECTION: [
        ("source_idx", [("source_type", 1), ("source_id", 1)]),
        ("owner_idx", [("owner_id", 1), ("source_type", 1)]),
    ],
    STATE_COLLECTION: [
        ("source_unique_idx", [("source_type", 1), ("source_id", 1)], True),
        ("owner_status_idx", [("owner_id", 1), ("status", 1)]),
        ("retry_idx", [("status", 1), ("next_attempt_at", 1)]),
    ],
}
