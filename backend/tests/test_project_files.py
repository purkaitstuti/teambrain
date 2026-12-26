import io
import stat
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models.integration_record import IntegrationRecord
from app.models.memory import Memory
from app.models.workspace import MembershipRole, WorkspaceMembership
from app.services import geniffy_service, job_service, project_files
from test_unified_ai_workspace import _mcp_call, _setup_project_and_agents


def archive(entries):
    data = io.BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as z:
        for path, text in entries.items():
            z.writestr(path, text)
    return data.getvalue()


def upload(client, url, data):
    return client.post(url, content=data, headers={"Content-Type": "application/zip", "X-Archive-Name": "library.zip"})


@pytest.fixture
def project(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    env["url"] = f"/api/workspaces/{env['ws_str']}/files"
    return env


def test_import_geniffy_mcp_and_workspace_isolation(project, fake_geniffy):
    owner, outsider, url = project["owner_client"], project["outsider_client"], project["url"]
    code = "def orchid_catalog():\n    return 'Library storage uses orchid indexes.'\n"
    data = archive({
        "library/src/catalog.py": code, "library/docs/README.md": "# Orchid architecture",
        "library/.env": "secret", "library/.env.sample.txt": "sensitive",
        "src/node_modules/helper.js": "ignored", "src/.git/refs.md": "ignored",
        "src/dist/bundle.js": "ignored", "src/__pycache__/test.py": "ignored",
        "build/data.json": "ignored", "venv/script.py": "ignored",
        "src/settings.json": '{"apiKey": "unsafe"}', "src/service.py": "AUTH_TOKEN = 'unsafe'",
        "keys.txt": "-----BEGIN OPENSSH PRIVATE KEY-----", "binary.txt": b"a\x00b", "icon.png": "ignored",
    })
    assert upload(outsider, url, data).status_code == 403
    assert outsider.get(url).status_code == 403
    response = upload(owner, url, data)
    assert response.status_code == 202, response.text
    manifest = response.json()
    assert manifest["workspace_id"] == project["ws_id"] and manifest["owner"] == "usr-owner"
    assert [f["path"] for f in manifest["files"]] == ["library/docs/README.md", "library/src/catalog.py"]
    assert manifest["skipped"] == 13
    ids = [manifest["summary_id"]] + [f["memory_id"] for f in manifest["files"]]
    for mid in ids:
        assert owner.post(f"/api/memories/{mid}/retry-sync").json()["sync_status"] == "synced"
    assert fake_geniffy.save_calls == 3
    assert "library/docs/README.md" in next(iter(fake_geniffy.source_texts.values()))
    with project["factory"]() as db:
        rows = db.scalars(select(Memory).where(Memory.id.in_(ids))).all()
        assert all(m.content == "" and m.workspace_id == project["ws_id"] for m in rows)
        assert all(m.geniffy_source_id and m.human_user_id == "usr-owner" for m in rows)
        assert code not in str(db.scalar(select(IntegrationRecord)).extra_metadata)
        sid = db.get(Memory, ids[-1]).geniffy_source_id
    listing = owner.get(url).json()["archives"][0]
    assert listing["summary_status"] == "synced" and listing["files"][1]["status"] == "synced"
    detail = f"/api/memories/{ids[-1]}"
    assert owner.get(detail).json()["content"] == code
    assert outsider.get(detail).status_code == 403
    second = outsider.post("/api/workspaces", json={"name": "Other library"}).json()
    assert owner.get(f"/api/workspaces/{second['workspace_id']}/files").status_code == 403
    assert outsider.get(f"/api/workspaces/{second['workspace_id']}/files").json()["archives"] == []
    other_key = outsider.post("/api/agents/my", json={"agent_id": "other-gpt", "platform": "chatgpt",
        "name": "Other GPT", "workspace_ids": [second["id"]]}).json()["api_key"]
    fake_geniffy.search_results = [{"id": 456, "source": {"id": sid}, "text": "orchid fact"}]
    client = TestClient(app)
    tool = "teambrain_search_project_memories"
    args = {"workspace_id": project["ws_id"], "query": "orchid"}
    files_tool = "teambrain_list_project_files"
    scope = {"workspace_id": project["ws_id"]}
    for key in (project["claude_key"], project["gpt_key"]):
        page = _mcp_call(client, key, files_tool, scope)["result"]["structuredContent"]
        target = page["archives"][0]["files"][1]
        assert target["path"] == "library/src/catalog.py"
        read = _mcp_call(client, key, "teambrain_get_history", {**scope, "memory_id": target["memory_id"]})
        assert read["result"]["structuredContent"]["memory"]["text"] == code
        result = _mcp_call(client, key, tool, args)["result"]["structuredContent"]["results"][0]
        assert result["content_source"] == "geniffy" and result["text"] == code
        assert result["metadata"]["file_path"] == "library/src/catalog.py"
    assert "error" in _mcp_call(client, other_key, tool, args)
    assert "error" in _mcp_call(client, other_key, files_tool, scope)
    assert "error" in _mcp_call(client, other_key, "teambrain_get_history", {"memory_id": ids[-1]})
    args["workspace_id"] = second["id"]
    assert _mcp_call(client, other_key, tool, args)["result"]["structuredContent"]["results"] == []
    assert owner.patch(detail, json={"text": "Corrected library code"}).status_code == 200
    assert owner.get(detail).json()["content"] == "Corrected library code"
    assert owner.delete(detail).status_code == 200
    assert len(owner.get(url).json()["archives"][0]["files"]) == 1


@pytest.mark.parametrize("count,lines", [(101, 1), (40, 2800)])
def test_large_zip_import_keeps_one_manifest_and_indexes_last_file(project, count, lines):
    owner, url = project["owner_client"], project["url"]
    body = "".join(f"catalog record {n:04d}\n" for n in range(lines))
    entries = {f"docs/page-{i:03d}.txt": f"Page {i}\n{body}" for i in range(count)}
    assert count > 100 or sum(map(len, entries.values())) > 2 * 1024 * 1024
    response = upload(owner, url, archive(entries))
    assert response.status_code == 202, response.text
    manifest = response.json()
    assert manifest["skipped"] == 0
    assert [f["path"] for f in manifest["files"]] == list(entries)
    assert len({f["memory_id"] for f in manifest["files"]}) == count
    last = manifest["files"][-1]
    mid = last["memory_id"]
    assert owner.post(f"/api/memories/{mid}/retry-sync").json()["sync_status"] == "synced"
    listing, = owner.get(url).json()["archives"]
    assert len(listing["files"]) == count and listing["files"][-1]["status"] == "synced"
    read = _mcp_call(TestClient(app), project["gpt_key"], "teambrain_get_history",
                     {"workspace_id": project["ws_id"], "memory_id": mid})
    memory = read["result"]["structuredContent"]["memory"]
    assert memory["content_source"] == "geniffy" and memory["text"] == entries[last["path"]]


def test_unconfirmed_indexing_preserves_retry_copy(db_setup, monkeypatch):
    provider = SimpleNamespace(
        memories=SimpleNamespace(add=lambda *a, **kw: SimpleNamespace(id="source-a")),
        sources=SimpleNamespace(wait=lambda sid: SimpleNamespace(status="waiting")),
    )
    monkeypatch.setattr(geniffy_service, "_get_memory_space", lambda: provider)
    project = _setup_project_and_agents(db_setup, None)
    owner = project["owner_client"]
    url = f"/api/workspaces/{project['ws_str']}/files"
    manifest = upload(owner, url, archive({"guide.md": "Catalog guide"})).json()
    mid = manifest["files"][0]["memory_id"]
    assert owner.post(f"/api/memories/{mid}/retry-sync").json()["sync_status"] == "failed"
    with project["factory"]() as db:
        row = db.get(Memory, mid)
        assert row.content == "Catalog guide" and row.geniffy_source_id is None


def test_interrupted_import_and_provider_retry(project, fake_geniffy):
    owner, url = project["owner_client"], project["url"]
    manifest = upload(owner, url, archive({"guide.md": "Catalog guide"})).json()
    mid = manifest["files"][0]["memory_id"]
    fake_geniffy.fail_save = True
    assert owner.post(f"/api/memories/{mid}/retry-sync").json()["sync_status"] == "failed"
    assert owner.get(url).json()["archives"][0]["files"][0]["status"] == "failed"
    fake_geniffy.fail_save = False
    with project["factory"]() as db:
        job_service.enqueue_stale_sync_jobs(db, older_than_seconds=0)
        assert job_service.process_due_jobs(db)["completed"] == 2
    assert owner.get(f"/api/memories/{mid}").json()["content_source"] == "geniffy"
    assert owner.get(url).json()["archives"][0]["summary_status"] == "synced"


def test_viewer_and_invalid_uploads_are_atomic(project, fake_geniffy):
    owner, viewer, url = project["owner_client"], project["outsider_client"], project["url"]
    with project["factory"]() as db:
        db.add(WorkspaceMembership(workspace_id=project["ws_id"], human_user_id="usr-outsider",
                                   role=MembershipRole.VIEWER))
        db.commit()
    assert viewer.get(url).status_code == 200
    assert upload(viewer, url, archive({"guide.md": "guide"})).status_code == 403
    assert upload(owner, url, b"x" * (project_files.MAX_UPLOAD + 1)).status_code == 413
    link = ZipInfo("unsafe.md")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    for path in ("../secret.md", "a/../../b.md", "/root.md", "C:/bad.md", "..\\escape.md", link):
        assert upload(owner, url, archive({"good.py": "print(1)", path: "unsafe"})).status_code == 400
    for data in (b"bad", archive({"bomb.txt": "x" * 500000}),
                 archive({"token.txt": "secret"}), archive({f"{i}.py": "x" for i in range(2001)})):
        assert upload(owner, url, data).status_code == 400
    assert owner.get(url).json()["archives"] == []
    assert fake_geniffy.save_calls == 0
    with project["factory"]() as db:
        assert db.scalar(select(Memory)) is None
