"""SDK client unit tests (no network, no live services).

Replaces urllib.request.urlopen with a fake transport to verify request
construction (URL, method, body, timeout) and error mapping
(TeamBrainError / TeamBrainConnectionError).
"""

import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sdk"))

from teambrain_client import (  # noqa: E402  # type: ignore[import-not-found]
    TeamBrainClient,
    TeamBrainConnectionError,
    TeamBrainError,
)


class FakeResponse:
    def __init__(self, payload, status=200):
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture()
def transport(monkeypatch):
    state = {"response": {"ok": True}, "error": None, "calls": []}

    def fake_urlopen(request, timeout=None):
        state["calls"].append(
            {
                "url": request.full_url,
                "method": request.get_method(),
                "data": json.loads(request.data.decode("utf-8")) if request.data else None,
                "timeout": timeout,
                "authorization": request.get_header("Authorization"),
            }
        )
        if state["error"] is not None:
            raise state["error"]
        return FakeResponse(state["response"])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return state


def test_base_url_trailing_slash_normalised():
    client = TeamBrainClient("http://example.test:1234/")
    assert client.base_url == "http://example.test:1234"


def test_register_agent(transport):
    transport["response"] = {
        "status": "created",
        "agent": {"agent_id": "a1", "name": "Agent One", "type": "ai"},
    }
    client = TeamBrainClient("http://tb.test", timeout=7)
    agent = client.register_agent("a1", "Agent One")
    assert agent["agent_id"] == "a1"
    call = transport["calls"][0]
    assert call["method"] == "POST"
    assert call["url"] == "http://tb.test/api/agents/"
    assert call["data"] == {"agent_id": "a1", "name": "Agent One", "type": "ai", "description": ""}
    assert call["timeout"] == 7


def test_get_agent(transport):
    transport["response"] = {"agent_id": "a1", "name": "Agent One", "type": "ai"}
    client = TeamBrainClient("http://tb.test")
    assert client.get_agent("a1")["name"] == "Agent One"
    call = transport["calls"][0]
    assert call["method"] == "GET"
    assert call["url"] == "http://tb.test/api/agents/a1"
    assert call["data"] is None


def test_get_context(transport):
    payload = {"agent_id": "a1", "task": "fix it", "project": "p", "context": "ctx", "memories": []}
    transport["response"] = payload
    client = TeamBrainClient("http://tb.test")
    result = client.get_context("a1", "fix it", project="p", metadata={"ticket": "T-1"}, limit=3)
    assert result == payload
    call = transport["calls"][0]
    assert call["method"] == "POST"
    assert call["url"] == "http://tb.test/api/agent/context"
    assert call["data"] == {
        "agent_id": "a1",
        "task": "fix it",
        "limit": 3,
        "project": "p",
        "metadata": {"ticket": "T-1"},
    }


def test_search_memories_returns_results(transport):
    transport["response"] = {"agent_id": "a1", "query": "q", "results": [{"id": 1, "text": "hit"}]}
    client = TeamBrainClient("http://tb.test")
    results = client.search_memories("a1", "quokka retries", limit=2)
    assert results == [{"id": 1, "text": "hit"}]
    call = transport["calls"][0]
    assert call["method"] == "GET"
    assert "/api/agent/search?" in call["url"]
    assert "agent_id=a1" in call["url"]
    assert "query=quokka+retries" in call["url"]
    assert "limit=2" in call["url"]


def test_save_knowledge_omits_unset_optionals(transport):
    transport["response"] = {"status": "saved", "sync_status": "synced"}
    client = TeamBrainClient("http://tb.test")
    client.save_knowledge("a1", "a finding")
    call = transport["calls"][0]
    assert call["url"] == "http://tb.test/api/agent/knowledge"
    assert call["data"] == {"agent_id": "a1", "content": "a finding"}


def test_save_knowledge_includes_optionals(transport):
    transport["response"] = {"status": "saved", "sync_status": "synced"}
    client = TeamBrainClient("http://tb.test")
    client.save_knowledge(
        "a1", "a finding", title="T", task_ref="task 1", category="detail", metadata={"k": "v"}
    )
    assert transport["calls"][0]["data"] == {
        "agent_id": "a1",
        "content": "a finding",
        "title": "T",
        "task_ref": "task 1",
        "category": "detail",
        "metadata": {"k": "v"},
    }


def _http_error(status, detail):
    body = json.dumps({"detail": detail}).encode("utf-8")
    return urllib.error.HTTPError(
        "http://tb.test/x", status, "error", hdrs=None, fp=io.BytesIO(body)
    )


def test_http_error_mapped_to_teambrain_error(transport):
    transport["error"] = _http_error(400, "Unknown agent_id: ghost")
    client = TeamBrainClient("http://tb.test")
    with pytest.raises(TeamBrainError) as excinfo:
        client.get_context("ghost", "task")
    assert excinfo.value.status == 400
    assert "Unknown agent_id" in excinfo.value.detail


def test_http_502_mapped_to_teambrain_error(transport):
    transport["error"] = _http_error(502, "Geniffy search failed.")
    client = TeamBrainClient("http://tb.test")
    with pytest.raises(TeamBrainError) as excinfo:
        client.search_memories("a1", "q")
    assert excinfo.value.status == 502


def test_network_error_mapped_to_connection_error(transport):
    transport["error"] = urllib.error.URLError("connection refused")
    client = TeamBrainClient("http://tb.test")
    with pytest.raises(TeamBrainConnectionError):
        client.get_agent("a1")


def test_save_knowledge_allow_duplicate_and_duplicate_response(transport):
    payload = {
        "status": "duplicate",
        "duplicate": True,
        "existing_memory_id": 7,
        "existing_memory": {"id": 7, "agent_id": "a-other"},
        "similarity": {"jaccard": 1.0, "new_information_ratio": 0.0, "matched_terms": ["quokka"]},
        "duplicate_check": "duplicate",
    }
    transport["response"] = payload
    client = TeamBrainClient("http://tb.test")
    result = client.save_knowledge("a1", "same text", allow_duplicate=True)
    # Duplicate responses pass through untouched for the caller to inspect.
    assert result == payload
    assert transport["calls"][0]["data"]["allow_duplicate"] is True


def test_api_key_sent_as_bearer_and_omitted_by_default(transport):
    transport["response"] = {"ok": True}
    plain = TeamBrainClient("http://tb.test")
    plain.get_agent("a1")
    assert transport["calls"][0]["authorization"] is None

    keyed = TeamBrainClient("http://tb.test", api_key="tb_agent_secret")
    keyed.get_context("a1", "task")
    assert transport["calls"][1]["authorization"] == "Bearer tb_agent_secret"


def test_admin_login_stores_token_and_rotate_revoke_endpoints(transport):
    transport["response"] = {"access_token": "admintok", "token_type": "bearer"}
    client = TeamBrainClient("http://tb.test")
    client.login_admin("root", "pw")
    assert transport["calls"][0]["url"] == "http://tb.test/api/admin/login"

    transport["response"] = {"status": "rotated", "api_key": "tb_agent_new"}
    result = client.rotate_api_key("a1")
    assert result["api_key"] == "tb_agent_new"
    call = transport["calls"][1]
    assert call["url"] == "http://tb.test/api/agents/a1/rotate-api-key"
    assert call["method"] == "POST"
    assert call["authorization"] == "Bearer admintok"

    transport["response"] = {"status": "revoked"}
    client.revoke_api_key("a1")
    assert transport["calls"][2]["url"] == "http://tb.test/api/agents/a1/revoke-api-key"


def test_register_agent_with_key_returns_one_time_key(transport):
    transport["response"] = {
        "status": "created",
        "agent": {"agent_id": "a1"},
        "api_key": "tb_agent_once",
    }
    client = TeamBrainClient("http://tb.test", admin_token="admintok")
    body = client.register_agent_with_key("a1", "Agent One")
    assert body["api_key"] == "tb_agent_once"
    assert transport["calls"][0]["authorization"] == "Bearer admintok"


def test_task_lifecycle_sdk_methods(transport):
    client = TeamBrainClient("http://tb.test", api_key="tb_agent_k")
    transport["response"] = {"task": {"task_ref": "t1"}, "context": "c", "memories": []}
    client.start_task("a1", "My task", description="d", task_ref="t1")
    c = transport["calls"][-1]
    assert c["url"] == "http://tb.test/api/agent/tasks" and c["method"] == "POST"
    assert c["data"] == {"agent_id": "a1", "title": "My task", "description": "d",
                          "capture_enabled": True, "limit": 5, "task_ref": "t1"}
    assert c["authorization"] == "Bearer tb_agent_k"

    transport["response"] = {"task": {}, "capture_results": [], "capture_summary": {}}
    client.report_progress("a1", "t1", summary="s", reusable_findings=["f1"])
    c = transport["calls"][-1]
    assert c["url"].endswith("/api/agent/tasks/t1/progress")
    assert c["data"] == {"agent_id": "a1", "summary": "s", "reusable_findings": ["f1"]}

    client.complete_task("a1", "t1", summary="done thing", discoveries=["d1"],
                           lessons_learned=["l1"], capture_enabled=False)
    c = transport["calls"][-1]
    assert c["url"].endswith("/api/agent/tasks/t1/complete")
    assert c["data"] == {"agent_id": "a1", "summary": "done thing", "discoveries": ["d1"],
                          "lessons_learned": ["l1"], "capture_enabled": False}

    client.fail_task("a1", "t2", reason="boom")
    assert transport["calls"][-1]["url"].endswith("/api/agent/tasks/t2/fail")
    assert transport["calls"][-1]["data"] == {"agent_id": "a1", "reason": "boom"}

    client.cancel_task("a1", "t3", reusable_findings=["keep this"])
    assert transport["calls"][-1]["url"].endswith("/api/agent/tasks/t3/cancel")

    transport["response"] = {"tasks": [{"task_ref": "t1"}], "total": 1}
    assert client.list_tasks("a1", status="started") == [{"task_ref": "t1"}]
    assert "status=started" in transport["calls"][-1]["url"]

    transport["response"] = {"task_ref": "t1", "status": "completed"}
    assert client.get_task("t1")["status"] == "completed"


def test_memory_intelligence_sdk_methods(transport):
    admin = TeamBrainClient("http://tb.test", admin_token="admintok")
    transport["response"] = {"memory_id": 1, "relationships": [{"id": 5}]}
    assert admin.get_memory_relationships(1) == [{"id": 5}]
    assert transport["calls"][-1]["url"].endswith("/api/memories/1/relationships")

    transport["response"] = {"relationship": {"id": 5}, "created": True}
    admin.declare_relationship("a1", 2, 1, "supersedes", explanation="new decision")
    c = transport["calls"][-1]
    assert c["url"].endswith("/api/agent/relationships") and c["method"] == "POST"
    assert c["data"]["relationship_type"] == "supersedes"

    transport["response"] = {"consolidation": {"id": 9}, "created": True}
    admin.create_consolidation("a1", "Zebra knowledge", [1, 2])
    assert transport["calls"][-1]["url"].endswith("/api/agent/consolidations")

    transport["response"] = {"relationships": [], "consolidations": [], "stale_consolidations": []}
    admin.get_review_queue()
    assert transport["calls"][-1]["url"].endswith("/api/admin/review-queue")

    transport["response"] = {"relationship": {"id": 5, "status": "confirmed"}}
    admin.review_relationship(5, "approve", reason="verified")
    c = transport["calls"][-1]
    assert c["url"].endswith("/api/admin/relationships/5/review")
    assert c["data"] == {"decision": "approve", "reason": "verified"}
    assert c["authorization"] == "Bearer admintok"

    transport["response"] = {"consolidation": {"id": 9, "status": "published"}}
    admin.review_consolidation(9, "approve")
    assert transport["calls"][-1]["url"].endswith("/api/admin/consolidations/9/review")
