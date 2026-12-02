import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_current_user
from app.main import app
from app.routers.notes_search import get_note_search_service
from app.services.gemini import GeminiNotConfiguredError, GeminiRateLimitError
from tests.search.test_note_search import ALICE, BOB, SAMPLES, Env

URL = "/api/notes/search"


@pytest.fixture
def api():
    env = Env()
    user = {"id": ALICE}
    app.dependency_overrides[get_current_user] = lambda: {"id": user["id"], "full_name": "t", "email": "t@t", "created_at": None}
    app.dependency_overrides[get_note_search_service] = lambda: env.service
    client = TestClient(app)
    yield env, client, user
    app.dependency_overrides.clear()


def test_requires_authentication():
    app.dependency_overrides.clear()
    response = TestClient(app).post(URL, json={"query": "machine learning"})
    assert response.status_code == 401


def test_returns_top_five_with_title_snippet_and_score(api):
    env, client, _ = api
    env.seed()
    response = client.post(URL, json={"query": "teaching algorithms from examples"})
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 5
    first = body["results"][0]
    assert set(first) == {"id", "title", "snippet", "score"}
    assert first["title"] == "Machine Learning Fundamentals" and first["snippet"] and 0 <= first["score"] <= 1
    assert body["dimensions"] == 768
    assert body["prototype"] is True and body["backend"] == "prototype-cosine"  # never presented as Atlas
    assert body["indexing"]["embedded_now"] == len(SAMPLES)


def test_results_only_contain_the_signed_in_users_notes(api):
    env, client, user = api
    env.seed(ALICE)
    env.seed(BOB, [("Bobs private note", "Machine learning algorithms learn patterns", [])])
    alice = client.post(URL, json={"query": "machine learning patterns"}).json()
    assert "Bobs private note" not in [r["title"] for r in alice["results"]]
    user["id"] = BOB
    bob = client.post(URL, json={"query": "machine learning patterns"}).json()
    assert [r["title"] for r in bob["results"]] == ["Bobs private note"]


@pytest.mark.parametrize("body", [{}, {"query": ""}, {"query": "   "}, {"query": "x" * 501}])
def test_empty_or_invalid_queries_are_rejected(api, body):
    env, client, _ = api
    env.seed()
    assert client.post(URL, json=body).status_code == 422
    assert env.embedder.query_calls == [] and env.embedder.document_calls == []


@pytest.mark.parametrize("extra", ["user_id", "owner_id"])
def test_the_owner_can_never_come_from_the_request(api, extra):
    env, client, _ = api
    env.seed()
    assert client.post(URL, json={"query": "machine learning", extra: BOB}).status_code == 422


def test_no_notes_gives_200_with_an_empty_list_and_a_message(api):
    _, client, _ = api
    body = client.post(URL, json={"query": "anything"}).json()
    assert body["results"] == [] and body["message"] == "You have no notes yet."


def test_gemini_errors_become_clear_http_errors_without_provider_details(api):
    env, client, _ = api
    env.seed()
    env.embedder.query_error = GeminiRateLimitError(provider_status=429)
    response = client.post(URL, json={"query": "machine learning"})
    assert response.status_code == 429
    assert response.json() == {"detail": GeminiRateLimitError.public_message, "code": "ai_rate_limited"}
    env.embedder.query_error = GeminiNotConfiguredError()
    response = client.post(URL, json={"query": "machine learning"})
    assert response.status_code == 503 and response.json()["code"] == "ai_not_configured"


def test_search_does_not_change_or_delete_notes(api):
    env, client, _ = api
    notes = env.seed()
    snapshot = [dict(n) for n in notes]
    client.post(URL, json={"query": "machine learning"})
    assert env.db.notes.docs == snapshot
