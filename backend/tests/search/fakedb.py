"""A tiny in-memory stand-in for the parts of async pymongo that the search code uses.

Supports equality, $in, $gte, $lte, $gt, $lt, $ne, $and, $or, $regex ($options i), $exists.
No network, no real database.
"""
import copy
import re
from types import SimpleNamespace
from typing import Any

from bson import ObjectId


def _get(doc: dict, key: str) -> Any:
    return doc.get(key)


def _match_value(value: Any, cond: Any) -> bool:
    if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
        for op, arg in cond.items():
            if op == "$in":
                if value not in arg:
                    return False
            elif op == "$gte":
                if value is None or not value >= arg:
                    return False
            elif op == "$lte":
                if value is None or not value <= arg:
                    return False
            elif op == "$gt":
                if value is None or not value > arg:
                    return False
            elif op == "$lt":
                if value is None or not value < arg:
                    return False
            elif op == "$ne":
                if value == arg:
                    return False
            elif op == "$exists":
                if (value is not None) != bool(arg):
                    return False
            elif op == "$regex":
                flags = re.I if "i" in cond.get("$options", "") else 0
                if not isinstance(value, str) or not re.search(arg, value, flags):
                    return False
            elif op == "$options":
                continue
            else:
                raise NotImplementedError(op)
        return True
    return value == cond


def match(doc: dict, query: dict) -> bool:
    for key, cond in query.items():
        if key == "$and":
            if not all(match(doc, q) for q in cond):
                return False
        elif key == "$or":
            if not any(match(doc, q) for q in cond):
                return False
        elif not _match_value(_get(doc, key), cond):
            return False
    return True


def _project(doc: dict, projection: dict | None) -> dict:
    out = copy.deepcopy(doc)
    if not projection:
        return out
    excluded = [k for k, v in projection.items() if v == 0]
    included = [k for k, v in projection.items() if v == 1]
    for k in excluded:
        out.pop(k, None)
    if included:
        out = {k: v for k, v in out.items() if k in included or k == "_id"}
    return out


class FakeCursor:
    def __init__(self, docs: list[dict]):
        self._docs = docs

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for k, d in reversed(keys):
            self._docs.sort(key=lambda x, k=k: (x.get(k) is None, x.get(k)), reverse=d == -1)
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length=None):
        return self._docs if length is None else self._docs[:length]


class FakeCollection:
    def __init__(self, name: str):
        self.name = name
        self.docs: list[dict] = []
        self.aggregate_calls: list[list[dict]] = []
        self.aggregate_result: list[dict] | Exception = []
        self.search_indexes: list[dict] | Exception = []

    def find(self, query=None, projection=None):
        found = [_project(d, projection) for d in self.docs if match(d, query or {})]
        return FakeCursor(found)

    async def find_one(self, query=None, projection=None):
        for d in self.docs:
            if match(d, query or {}):
                return _project(d, projection)
        return None

    async def insert_one(self, doc):
        doc = copy.deepcopy(doc)
        doc.setdefault("_id", ObjectId())
        self.docs.append(doc)
        return SimpleNamespace(inserted_id=doc["_id"])

    async def replace_one(self, query, doc, upsert=False):
        for i, d in enumerate(self.docs):
            if match(d, query):
                self.docs[i] = copy.deepcopy(doc)
                return SimpleNamespace(matched_count=1)
        if upsert:
            self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(matched_count=0)

    async def update_one(self, query, update, upsert=False):
        for d in self.docs:
            if match(d, query):
                d.update(copy.deepcopy(update.get("$set", {})))
                for k in update.get("$unset", {}):
                    d.pop(k, None)
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)

    async def delete_many(self, query):
        keep = [d for d in self.docs if not match(d, query)]
        deleted = len(self.docs) - len(keep)
        self.docs = keep
        return SimpleNamespace(deleted_count=deleted)

    async def count_documents(self, query):
        return sum(1 for d in self.docs if match(d, query))

    async def aggregate(self, pipeline, **kwargs):
        self.aggregate_calls.append(pipeline)
        if isinstance(self.aggregate_result, Exception):
            raise self.aggregate_result
        return FakeCursor(copy.deepcopy(self.aggregate_result))

    async def list_search_indexes(self, name=None):
        if isinstance(self.search_indexes, Exception):
            raise self.search_indexes
        found = [i for i in self.search_indexes if name is None or i.get("name") == name]
        return FakeCursor(found)


class FakeDatabase:
    def __init__(self):
        self._collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self._collections.setdefault(name, FakeCollection(name))

    def __getattr__(self, name: str) -> FakeCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]
