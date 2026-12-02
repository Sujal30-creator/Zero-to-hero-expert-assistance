"""One definition of the vector pre-filter, shared by the Atlas pipeline, the scan backend and the
live-record revalidation, so the three can never disagree."""
from typing import Any

from app.services.search.chunking import parse_due_date
from app.services.search.constants import SOURCE_TASK
from app.services.search.models import TaskFilter


def build_filter_clauses(
    owner_id: str, source_types: list[str], model: str, task_filter: TaskFilter | None
) -> list[dict]:
    clauses: list[dict] = [
        {"owner_id": owner_id},
        {"source_type": {"$in": list(source_types)}},
        {"embedding_model": model},
    ]
    if task_filter is not None and task_filter.active:
        if task_filter.statuses is not None:
            clauses.append({"status": {"$in": list(task_filter.statuses)}})
        if task_filter.priorities is not None:
            clauses.append({"priority": {"$in": list(task_filter.priorities)}})
        if task_filter.due_after is not None:
            clauses.append({"due_at": {"$gte": task_filter.due_after}})
        if task_filter.due_before is not None:
            clauses.append({"due_at": {"$lte": task_filter.due_before}})
        if task_filter.has_due_date is not None:
            clauses.append({"has_due_date": bool(task_filter.has_due_date)})
    return clauses


def build_prefilter(owner_id: str, source_types: list[str], model: str, task_filter: TaskFilter | None) -> dict:
    return {"$and": build_filter_clauses(owner_id, source_types, model, task_filter)}


def prefilter_paths(clauses: list[dict]) -> set[str]:
    return {key for clause in clauses for key in clause}


def task_matches(task: dict, task_filter: TaskFilter | None) -> bool:
    """Revalidate a live Task against the same filters, using the same date parser."""
    if task_filter is None or not task_filter.active:
        return True
    if task_filter.statuses is not None and task.get("status") not in task_filter.statuses:
        return False
    if task_filter.priorities is not None and task.get("priority") not in task_filter.priorities:
        return False
    due = parse_due_date(task.get("due_date"))
    if task_filter.has_due_date is not None and (due is not None) != task_filter.has_due_date:
        return False
    if task_filter.due_after is not None and (due is None or due < task_filter.due_after):
        return False
    if task_filter.due_before is not None and (due is None or due > task_filter.due_before):
        return False
    return True


def only_task(source_types: list[str]) -> bool:
    return list(source_types) == [SOURCE_TASK]


def doc_value(doc: dict, key: str) -> Any:
    return doc.get(key)
