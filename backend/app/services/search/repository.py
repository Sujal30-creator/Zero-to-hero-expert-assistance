"""All MongoDB access for semantic search lives here (chunks, index state, sources, runs).

Identifiers keep the application's types: `owner_id` is the string the app stores, `source_id` is the
source's ObjectId. Vectors are stored as BSON binary float32.
"""
from datetime import datetime, timezone
from typing import Any

from bson.binary import Binary, BinaryVectorDtype

from app.services.search.constants import (
    CHUNKS_COLLECTION,
    RUNS_COLLECTION,
    SOURCE_COLLECTIONS,
    STATE_COLLECTION,
    STATUS_MAX_TIME_MS,
)
from app.services.search.filters import build_prefilter
from app.services.search.models import StatusCounts, TaskFilter


def encode_vector(values: list[float]) -> Binary:
    return Binary.from_vector([float(v) for v in values], BinaryVectorDtype.FLOAT32)


def decode_vector(value: Any) -> list[float]:
    if isinstance(value, Binary):
        return list(value.as_vector().data)
    return [float(v) for v in value]


def fold_status_groups(groups: list[dict], total: int, states_with_source: int) -> StatusCounts:
    """Turn the grouped aggregation result into counts of unique sources."""
    by_status = {g["_id"]: g for g in groups}
    indexed_group = by_status.get("indexed", {})
    indexed_total = int(indexed_group.get("count", 0))
    needs_update = int(indexed_group.get("needs_update", 0))
    return StatusCounts(
        total=total,
        indexed=indexed_total - needs_update,
        not_indexed=max(0, total - states_with_source),
        needs_update=needs_update,
        failed=int(by_status.get("failed", {}).get("count", 0)),
        dead=int(by_status.get("dead", {}).get("count", 0)),
    )


def status_pipeline(owner_id: str, source_type: str) -> list[dict]:
    source_collection = SOURCE_COLLECTIONS[source_type]
    return [
        {"$match": {"owner_id": owner_id, "source_type": source_type}},
        {
            "$lookup": {
                "from": source_collection,
                "localField": "source_id",
                "foreignField": "_id",
                "pipeline": [{"$match": {"owner_id": owner_id}}, {"$project": {"updated_at": 1}}],
                "as": "src",
            }
        },
        {"$match": {"src.0": {"$exists": True}}},
        {
            "$group": {
                "_id": "$status",
                "count": {"$sum": 1},
                "needs_update": {
                    "$sum": {
                        "$cond": [
                            {"$gt": [{"$arrayElemAt": ["$src.updated_at", 0]}, "$source_updated_at"]},
                            1,
                            0,
                        ]
                    }
                },
            }
        },
    ]


class MongoSearchRepository:
    def __init__(self, db: Any) -> None:
        self._db = db

    # ---- sources (read only) ----
    def _source(self, source_type: str):
        return self._db[SOURCE_COLLECTIONS[source_type]]

    async def get_source(self, source_type: str, source_id: Any, owner_id: str) -> dict | None:
        return await self._source(source_type).find_one({"_id": source_id, "owner_id": owner_id})

    async def get_sources(self, source_type: str, source_ids: list[Any], owner_id: str) -> dict[Any, dict]:
        if not source_ids:
            return {}
        cursor = self._source(source_type).find({"_id": {"$in": list(source_ids)}, "owner_id": owner_id})
        return {d["_id"]: d for d in await cursor.to_list(length=len(source_ids))}

    async def page_sources(self, source_type: str, after_id: Any, limit: int, owner_id: str | None = None) -> list[dict]:
        query: dict = {}
        if after_id is not None:
            query["_id"] = {"$gt": after_id}
        if owner_id is not None:
            query["owner_id"] = owner_id
        cursor = self._source(source_type).find(query).sort("_id", 1).limit(limit)
        return await cursor.to_list(length=limit)

    async def count_sources(self, source_type: str, owner_id: str) -> int:
        return await self._source(source_type).count_documents({"owner_id": owner_id})

    async def sources_exist(self, source_type: str, source_ids: list[Any]) -> set[Any]:
        if not source_ids:
            return set()
        cursor = self._source(source_type).find({"_id": {"$in": list(source_ids)}}, {"_id": 1})
        return {d["_id"] for d in await cursor.to_list(length=len(source_ids))}

    # ---- chunks ----
    @property
    def _chunks(self):
        return self._db[CHUNKS_COLLECTION]

    async def get_chunks(self, source_type: str, source_id: Any, owner_id: str) -> list[dict]:
        cursor = self._chunks.find(
            {"source_type": source_type, "source_id": source_id, "owner_id": owner_id}, {"embedding": 0}
        ).sort("chunk_index", 1)
        return await cursor.to_list(length=1000)

    async def upsert_chunk(self, doc: dict) -> None:
        stored = dict(doc)
        stored["embedding"] = encode_vector(stored["embedding"])
        await self._chunks.replace_one({"_id": stored["_id"]}, stored, upsert=True)

    async def update_chunk_fields(self, chunk_id: str, owner_id: str, set_fields: dict, unset_fields: list[str] | None = None) -> None:
        update: dict = {}
        if set_fields:
            update["$set"] = set_fields
        if unset_fields:
            update["$unset"] = {k: "" for k in unset_fields}
        if update:
            await self._chunks.update_one({"_id": chunk_id, "owner_id": owner_id}, update)

    async def delete_chunks(self, source_type: str, source_id: Any, owner_id: str, from_index: int = 0) -> int:
        query: dict = {"source_type": source_type, "source_id": source_id, "owner_id": owner_id}
        if from_index:
            query["chunk_index"] = {"$gte": from_index}
        result = await self._chunks.delete_many(query)
        return result.deleted_count

    async def count_chunks(self, owner_id: str, source_types: list[str], model: str, task_filter: TaskFilter | None = None) -> int:
        flt = _flatten(build_prefilter(owner_id, source_types, model, task_filter))
        return await self._chunks.count_documents(flt)

    async def list_vectors(self, owner_id: str, source_types: list[str], model: str, task_filter: TaskFilter | None, limit: int) -> list[dict]:
        flt = _flatten(build_prefilter(owner_id, source_types, model, task_filter))
        cursor = self._chunks.find(flt).limit(limit)
        docs = await cursor.to_list(length=limit)
        for d in docs:
            d["vector"] = decode_vector(d.pop("embedding"))
        return docs

    async def page_chunks(self, after_id: str | None, limit: int, owner_id: str | None = None) -> list[dict]:
        query: dict = {}
        if after_id is not None:
            query["_id"] = {"$gt": after_id}
        if owner_id is not None:
            query["owner_id"] = owner_id
        cursor = self._chunks.find(query, {"embedding": 0}).sort("_id", 1).limit(limit)
        return await cursor.to_list(length=limit)

    async def delete_chunk_ids(self, ids: list[str]) -> int:
        if not ids:
            return 0
        return (await self._chunks.delete_many({"_id": {"$in": ids}})).deleted_count

    # ---- index state ----
    @property
    def _state(self):
        return self._db[STATE_COLLECTION]

    async def get_state(self, source_type: str, source_id: Any, owner_id: str) -> dict | None:
        return await self._state.find_one({"source_type": source_type, "source_id": source_id, "owner_id": owner_id})

    async def upsert_state(self, doc: dict) -> None:
        await self._state.replace_one({"_id": doc["_id"]}, doc, upsert=True)

    async def update_state_fields(self, state_id: str, owner_id: str, set_fields: dict) -> None:
        await self._state.update_one({"_id": state_id, "owner_id": owner_id}, {"$set": set_fields})

    async def delete_state(self, source_type: str, source_id: Any, owner_id: str) -> int:
        result = await self._state.delete_many({"source_type": source_type, "source_id": source_id, "owner_id": owner_id})
        return result.deleted_count

    async def page_states(self, after_id: str | None, limit: int, source_type: str | None = None, owner_id: str | None = None) -> list[dict]:
        query: dict = {}
        if after_id is not None:
            query["_id"] = {"$gt": after_id}
        if source_type is not None:
            query["source_type"] = source_type
        if owner_id is not None:
            query["owner_id"] = owner_id
        cursor = self._state.find(query).sort("_id", 1).limit(limit)
        return await cursor.to_list(length=limit)

    async def delete_state_ids(self, ids: list[str]) -> int:
        if not ids:
            return 0
        return (await self._state.delete_many({"_id": {"$in": ids}})).deleted_count

    # ---- status counts (unique sources, database-side) ----
    async def count_index_status(self, owner_id: str, source_type: str) -> StatusCounts:
        total = await self.count_sources(source_type, owner_id)
        base = {"owner_id": owner_id, "source_type": source_type}
        try:
            cursor = await self._state.aggregate(status_pipeline(owner_id, source_type), maxTimeMS=STATUS_MAX_TIME_MS)
            groups = await cursor.to_list(length=None)
            with_source = sum(int(g["count"]) for g in groups)
            return fold_status_groups(groups, total, with_source)
        except Exception:
            # Approximate fallback: simple counts per status, unknown where a join is needed.
            failed = await self._state.count_documents({**base, "status": "failed"})
            dead = await self._state.count_documents({**base, "status": "dead"})
            indexed = await self._state.count_documents({**base, "status": "indexed"})
            return StatusCounts(total=total, indexed=indexed, not_indexed=None, needs_update=None,
                                failed=failed, dead=dead, approximate=True)

    # ---- backfill runs ----
    @property
    def _runs(self):
        return self._db[RUNS_COLLECTION]

    async def create_run(self, doc: dict) -> Any:
        return (await self._runs.insert_one(doc)).inserted_id

    async def update_run(self, run_id: Any, fields: dict) -> None:
        await self._runs.update_one({"_id": run_id}, {"$set": fields})

    async def get_run(self, run_id: Any) -> dict | None:
        return await self._runs.find_one({"_id": run_id})

    async def latest_aborted_run(self, command: str) -> dict | None:
        cursor = self._runs.find({"command": command, "status": "aborted"}).sort("started_at", -1).limit(1)
        found = await cursor.to_list(length=1)
        return found[0] if found else None


def _flatten(prefilter: dict) -> dict:
    """Turn {"$and": [...]} into a plain Mongo query for the scan backend."""
    return {"$and": prefilter["$and"]}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
