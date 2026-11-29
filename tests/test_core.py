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


def test_catalog_is_not_a_grant_and_scoped_action_uses_session():
    from core.contracts import Empty, HostRead, Summary, example_contract
    app_spec = example_contract("fixture", "Fixture", "spark")
    app_spec = app_spec.model_copy(update={"actions": (app_spec.actions[0],)})
    principal = Principal("demo-a", "operator", BASE)
    args = {
        "contracts": {"fixture": app_spec},
        "reads": {("fixture", "summary"): HostRead(Empty, Summary,
            lambda tenant, data: {"pending": 14 if tenant == "demo-a" else 999, "under_review": 0, "resolved": 0})},
    }
    with TestClient(create_app({"o" * 64: principal}, **args)) as client:
        assert client.get("/v1/contracts", headers=header("o")).json()["apps"] == []
        assert client.post("/v1/actions/fixture/summary", headers=header("o"), json={}).status_code == 403
    allow = {("demo-a", "operator", "fixture"): {"summary"}}
    with TestClient(create_app({"o" * 64: principal}, **args, action_policy=allow)) as client:
        assert client.get("/v1/contracts", headers=header("o")).json()["apps"][0]["contract_version"] == "1.0"
        assert client.post("/v1/actions/fixture/summary", headers=header("o"), json={}).json()["data"]["pending"] == 14
        assert client.post("/v1/actions/fixture/summary", headers=header("o"), json={"tenant":"demo-b"}).status_code == 422
        assert client.post("/v1/actions/fixture/arbitrary", headers=header("o"), json={}).status_code == 404
        assert "frame-ancestors 'self'" in client.get("/panel").headers["content-security-policy"]


@pytest.mark.parametrize("durable", [False, True])
def test_signed_host_calls_are_app_action_tenant_bound_and_cannot_replay(tmp_path, durable):
    from core.state import State
    state = State(tmp_path / "state.sqlite") if durable else None
    from base64 import urlsafe_b64encode
    from hashlib import sha256
    import hmac
    import json
    from uuid import uuid4
    now = datetime(2026, 1, 1, tzinfo=UTC)
    instant = int(now.timestamp())
    secret = "x" * 40
    hosts = {"pige": {"secret": secret, "tenants": {"school-1": {"operator": ["catalog", "knowledge"]}}}}

    def signed(**overrides):
        def b64(raw):
            return urlsafe_b64encode(raw).rstrip(b"=").decode()
        claims = {"iss": "pige", "sub": "u1", "aud": "assistant-core",
                  "tenant": "school-1", "role": "operator", "scope": "knowledge",
                  "iat": instant, "exp": instant + 40, "jti": str(uuid4())} | overrides
        content = ".".join(b64(json.dumps(item).encode()) for item in ({"alg": "HS256"}, claims))
        token = content + "." + b64(hmac.digest(secret.encode(), content.encode(), sha256))
        return {"Authorization": "Bearer " + token}

    with TestClient(create_app({}, lambda: now, hosts=hosts, state=state)) as client:
        found = client.get("/v1/contracts", headers=signed(scope="catalog")).json()
        assert [app["app"] for app in found["apps"]] == ["pige"]
        assert found["apps"][0]["actions"] == []
        headers = signed()
        path = "/v1/knowledge/pige/answer"
        params = {"question":"Onde consulto matrículas?"}
        assert client.post(path, headers=headers, json=params).json()["sources"][0]["id"] == "pig-001"
        assert client.post(path, headers=headers, json=params).status_code == 401
        assert client.post("/v1/knowledge/escriture/answer", headers=signed(), json=params).status_code == 403
        assert client.post(path, headers=signed(tenant="otro"), json=params).status_code == 401
        assert client.post(path, headers=signed(exp=instant+61), json=params).status_code == 401
        assert client.post(path, headers=signed(aud="browser"), json=params).status_code == 401
    if durable:
        restored = State(tmp_path / "state.sqlite")
        with TestClient(create_app({}, lambda: now, hosts=hosts, state=restored)) as client:
            assert client.post(path, headers=headers, json=params).status_code == 401
            restored.revoke(instant, "pige", "school-1", "u1")
            assert client.post(path, headers=signed(), json=params).status_code == 403
        with restored.connect() as database:
            history = database.execute("SELECT result FROM audit ORDER BY id").fetchall()
            assert ("revoked",) in history and ("replay",) in history and ("denied",) in history


def test_knowledge_quality_scope_and_no_provider_leak():
    from core.knowledge import Article, fixtures
    principal = Principal("demo-a", "operator", BASE)
    calls = []
    def stub(snippets):
        calls.append(snippets)
        return "Resumo validado pelo stub."
    articles = fixtures() + (
        Article("private-a", "escriture", "1", "Manual A", "Somente A", ("restrito",), "demo-a", True),
        Article("private-b", "escriture", "1", "Manual B", "Somente B", ("restrito",), "demo-b", True),
    )
    with TestClient(create_app({"o"*64: principal}, articles=articles, provider=stub)) as client:
        cases = (("pige", "matrículas", "pig-001"), ("escriture", "apuração", "esc-001"),
                 ("pige", "assinatura", "pig-002"))
        for app, question, expected in cases:
            answer = client.post(f"/v1/knowledge/{app}/answer", headers=header("o"),
                                 json={"question": question + " SEM-ENVIAR-ESTA-PERGUNTA"}).json()
            assert answer["sources"][0]["id"] == expected
            assert answer["sources"][0]["revision"] == "1.0.0"
            assert answer["provider"] == "openai"
        assert "SEM-ENVIAR" not in str(calls)
        path = "/v1/knowledge/escriture/answer"
        private = client.post(path, json={"question":"restrito"}, headers=header("o")).json()
        assert [article["id"] for article in private["sources"]] == ["private-a"]
        assert private["provider"] == "local" and len(calls) == 3
        assert not client.post(path, json={"question":"xyzxyz"}, headers=header("o")).json()["sources"]


def test_responses_provider_submits_only_approved_text_to_fixed_endpoint():
    import io
    import json
    from core.knowledge import OpenAIResponses
    def transport(request, timeout):
        assert request.full_url == "https://api.openai.com/v1/responses" and timeout == 10
        assert request.get_header("Authorization") == "Bearer fixture"
        payload = json.loads(request.data)
        assert payload["tools"] == [] and payload["store"] is False
        assert json.loads(payload["input"]) == [{"text":"Aprovado"}]
        return io.BytesIO(b'{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"OK"}]}]}')
    assert OpenAIResponses("fixture", "modelo", transport)([{"text":"Aprovado"}]) == "OK"
