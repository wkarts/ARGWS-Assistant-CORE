from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from core.main import BASE, Principal, create_app


def header(token):
    return {"Authorization": "Bearer " + token * 64}


@pytest.fixture
def demo():
    now = [datetime(2026, 1, 1, tzinfo=UTC)]
    cases = [
        ("o", "demo-a", "operator", BASE | {"draft.create"}),
        ("r", "demo-a", "reviewer", BASE | {"draft.review"}),
        ("b", "demo-b", "other", BASE | {"draft.review"}),
        ("l", "demo-a", "limited", {"escriture.read", "draft.review"}),
        ("s", "demo-a", "self", BASE | {"draft.create", "draft.review"}),
    ]
    principals = {k * 64: Principal(t, u, frozenset(g)) for k, t, u, g in cases}
    with TestClient(create_app(principals, lambda: now[0])) as client:
        yield client, now


def propose(client, token="o"):
    response = client.post("/v1/drafts", headers=header(token),
                           json={"tool": "core.record_review", "topic": "pige", "decision": "revisar_resumo"})
    assert response.status_code == 201
    assert response.json()["status"] == "pending" and not response.json()["external_write"]
    return "/v1/drafts/" + response.json()["id"]


def test_default_is_closed():
    with TestClient(create_app({})) as client:
        assert client.get("/health/live").json() == {"status": "ok"}
        reply = client.get("/v1/tools", headers=header("o"))
        assert reply.status_code == 401 and reply.headers["cache-control"] == "no-store"


def test_reads_minimize_scope_and_ignore_foreign_tenant_input(demo):
    client, _ = demo
    path = "/v1/read/pige.enrollment_summary"
    assert client.get(path, headers=header("l")).status_code == 403
    a = client.get(path, headers=header("o")).json()
    b = client.get(path + "?tenant=demo-a", headers=header("b")).json()
    assert a["summary"] != b["summary"] and a["synthetic"]
    assert set(a["summary"]) == {"pending", "under_review", "resolved"}
    assert client.get("/v1/read/shell", headers=header("o")).status_code == 404
    assert len(client.get("/v1/tools", headers=header("l")).json()["tools"]) == 1


def test_preview_and_confirmation_enforce_tenant_and_permission(demo):
    client, _ = demo
    path = propose(client)
    assert client.get(path, headers=header("b")).status_code == 404
    assert client.get(path, headers=header("l")).status_code == 403
    assert client.get(path, headers=header("r")).status_code == 200
    def confirm(token, flag):
        return client.post(path + "/confirm", headers=header(token), json={"confirm": flag})
    assert confirm("b", True).status_code == 404
    assert confirm("o", True).status_code == 403
    assert confirm("l", True).status_code == 403
    assert confirm("r", False).status_code == 422
    assert confirm("r", "true").status_code == 422
    assert confirm("r", True).json() == confirm("r", True).json()
    result = confirm("r", True).json()
    assert result["effect"] == "demo_review_recorded" and not result["external_write"]


def test_different_human_required_even_if_both_grants(demo):
    client, _ = demo
    path = propose(client, "s")
    assert client.post(path + "/confirm", headers=header("s"), json={"confirm": True}).status_code == 403


def test_draft_expires(demo):
    client, now = demo
    path = propose(client)
    now[0] += timedelta(minutes=16)
    assert client.get(path, headers=header("r")).json()["status"] == "expired"
    assert client.post(path + "/confirm", headers=header("r"), json={"confirm": True}).status_code == 409


def test_payload_does_not_echo_unknown_fields(demo):
    client, _ = demo
    reply = client.post("/v1/drafts", headers=header("o"),
                        json={"tool": "core.record_review", "topic": "pige", "decision": "revisar_fila",
                              "tenant": "other", "notes": "should-not-reflect"})
    assert reply.status_code == 422 and "should-not-reflect" not in reply.text
