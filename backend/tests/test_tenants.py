from .flows import API, EXAMPLE, session, start, success
from .test_collaboration import DEFAULT, FLOW


def switch(c, tenant, role="employee"):
    grant = success(c.post(API + "/demo/login", json={"tenant": tenant, "profile": role}))
    assert grant["tenant"] == tenant
    c.headers.update({"Authorization": "Bearer " + grant["access_token"]})


def test_t35_same_user_different_company(client):
    c = client
    sid = start(c, EXAMPLE)
    first = session(c, sid)
    did = first["state"]["draft_id"]
    rid = first["state"]["last_run_id"]
    cursor = success(c.get(API + "/documents?limit=1"))["next_cursor"]
    success(c.post(FLOW, json=dict(DEFAULT, expected_version=0)), 201)
    assert (
        c.post(API + "/demo/login", json={"profile": "employee", "tenant": "invalid"}).status_code
        == 422
    )
    switch(c, "branch")
    assert success(c.get(FLOW))["versions"][0]["version"] == 0
    assert success(c.get(API + "/sessions", headers={"X-Tenant": "demo"}))["items"] == []
    for name, key in (("sessions", sid), ("drafts", did), ("runs", rid)):
        assert c.get(f"{API}/{name}/{key}").status_code == 404
    assert c.post(API + "/feedback", json={"run_id": rid, "helpful": True}).status_code == 404
    assert c.get(API + "/documents", params={"limit": 1, "cursor": cursor}).status_code == 409
    other = start(c, "武汉出差3天2晚每晚400元")
    switch(c, "demo")
    assert c.get(API + "/sessions/" + other).status_code == 404
    assert first == session(c, sid)
    assert success(c.get(FLOW))["versions"][0]["version"] == 1


def test_t36_upload_rebuild_retire_and_storage_isolation(client):
    c = client
    docs = API + "/documents"
    blobs = {}
    for name, body in (("demo", "航站楼橙色专车 81320"), ("branch", "航站楼湖蓝专车 57219")):
        switch(c, name, "knowledge_admin")
        response = success(
            c.post(
                docs,
                data={
                    "title": "接驳车",
                    "version": "v1",
                    "visibility": "employees",
                    "effective_from": "2026-01-01",
                },
                files={"file": ("guide.txt", body.encode(), "text/plain")},
            ),
            201,
        )
        document = response["document_row_id"]
        blobs[name] = document
        assert len(success(c.get(docs))["items"]) == 7
        assert body in success(c.get(f"{docs}/{document}/chunks"))["items"][0]["body"]
        original = c.app.state.tenants.get(name).storage / "uploads" / (document + ".txt")
        assert original.read_text(encoding="utf-8") == body
        success(c.post(f"{docs}/{document}/reindex"), 202)
    for name, other in (("demo", "branch"), ("branch", "demo")):
        switch(c, name, "knowledge_admin")
        base = f"{docs}/{blobs[other]}"
        assert c.get(base + "/chunks").status_code == 404
        assert c.post(base + "/deactivate").status_code == 404
        assert c.post(base + "/reindex").status_code == 404
        assert success(c.get(f"{docs}/{blobs[name]}/chunks"))["items"]
    success(c.post(f"{docs}/{blobs['branch']}/deactivate"))
    switch(c, "demo")
    assert success(c.get(f"{docs}/{blobs['demo']}/chunks"))["items"]


def test_t35_tenant_guard_does_not_rebind_existing_database(config):
    import pytest

    from backend.app.models import Database
    from backend.app.services.tenants import bind_database

    db = Database(config.database_url)
    try:
        db.migrate()
        bind_database(db, "demo")
        with pytest.raises(ValueError, match="不一致"):
            bind_database(db, "branch")
    finally:
        db.close()


def test_t36_health_matches_selected_company(client):
    c = client
    switch(c, "branch")
    engine = c.app.state.tenants.get("branch").retrieval
    engine.failed.add("sample")
    assert success(c.get(API + "/health"))["service"] == "degraded"
    switch(c, "demo")
    assert success(c.get(API + "/health"))["service"] == "ok"
    assert c.get(API + "/health", headers={"Authorization": "Bearer expired"}).status_code == 401
    c.headers.pop("Authorization")
    assert success(c.get(API + "/health"))["service"] == "ok"
