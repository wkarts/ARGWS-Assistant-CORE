"""Real settings, adapters and HTTP ACL with controlled provider responses."""
import json
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from argws_assistant.ai import AI
from argws_assistant.contracts import Fault
from argws_assistant.http import install
from argws_assistant.providers import installed_providers
from test_ai_chat import answer
from test_embedded_engine import env


def test_catalog_uses_current_key_without_inference_and_preserves_configuration(env):
    engine, _ = env
    seen = []
    def transport(request):
        seen.append(request)
        assert request.method == 'GET' and request.url.path == '/v1/models'
        return httpx.Response(200, json={'data': [{'id': ident, 'owned_by': 'private-owner'} for ident in
            ['future-model-2030', 'ft:custom-agent', 'audio-only', 'embedding-only', 'future-model-2030']]})
    ai = AI(engine.store, httpx.MockTransport(transport))
    initial = ai.settings()
    result = ai.models({'revision': 0, 'api_key': 'unsaved-private-key'})
    assert [r['id'] for r in result['items']] == ['audio-only', 'embedding-only', 'ft:custom-agent', 'future-model-2030']
    assert seen[0].headers['authorization'] == 'Bearer unsaved-private-key'
    assert 'private' not in json.dumps(result) and ai.settings() == initial
    ai.configure({'revision': 0, 'api_key': 'saved-private-key', 'model': 'retired-model'})
    assert ai.models({'revision': 1})['items'] == result['items']
    assert seen[-1].headers['authorization'] == 'Bearer saved-private-key'
    assert ai.settings()['model'] == 'retired-model' and ai.settings()['revision'] == 1
    assert all(not r.content for r in seen)


@pytest.mark.parametrize('payload', [{'data': None}, {'data': [{}]}, {'data': [{'id': '<script>'}]},
                                   {'data': [{'id': 1}]}, {'data': [], 'has_more': True}])
def test_invalid_catalog_never_replaces_saved_model(env, payload):
    engine, _ = env
    ai = AI(engine.store, httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))
    before = ai.configure({'revision': 0, 'api_key': 'saved-private-key', 'model': 'kept-model'})
    with pytest.raises(Fault): ai.models({'revision': 1})
    assert ai.settings() == before


@pytest.mark.parametrize('status', [302, 401, 403, 429, 500])
def test_catalog_failure_no_secret_or_vendor_body_no_redirect_or_retry(env, status):
    engine, _ = env
    seen = []
    def transport(request):
        seen.append(request)
        return httpx.Response(status, headers={'Location': 'https://untrusted.invalid'},
                              json={'error': 'OpenAI PRIVATE KEY provider details'})
    ai = AI(engine.store, httpx.MockTransport(transport))
    with pytest.raises(Fault) as exc: ai.models({'revision': 0, 'api_key': 'unsaved-private-key'})
    assert 'openai' not in exc.value.detail.lower() and 'PRIVATE' not in exc.value.detail
    assert len(seen) == 1 and not ai.settings()['has_key']


def test_catalog_requires_native_admin_and_no_store(env):
    engine, context = env
    seen = []
    engine.host.ai = AI(engine.store, httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={'data': [{'id': 'custom-model'}]})))
    engine.host.can_configure_ai = lambda _: False
    app = FastAPI()
    install(app, '/assistant', lambda _: (engine, context), lambda: (engine.store, lambda _: engine.host))
    client = TestClient(app)
    payload = {'revision': 0, 'api_key': 'unsaved-private-key'}
    assert client.post('/assistant/models', json=payload).status_code == 403 and not seen
    engine.host.can_configure_ai = lambda _: True
    response = client.post('/assistant/models', json=payload)
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    assert response.json()['items'] == [{'id': 'custom-model'}]
    assert 'private-key' not in response.text
    assert client.get('/assistant/models').status_code == 405


def test_catalog_rejects_revision_changed_during_lookup(env):
    engine, _ = env
    def transport(_):
        ai.configure({'revision': 0, 'model': 'changed-model'})
        return httpx.Response(200, json={'data': [{'id': 'stale-model'}]})
    ai = AI(engine.store, httpx.MockTransport(transport))
    with pytest.raises(Fault) as exc: ai.models({'revision': 0, 'api_key': 'unsaved-private-key'})
    assert exc.value.code == 'revision_conflict'


def test_saved_selection_is_used_after_restart_and_for_stream_without_fallback(env):
    engine, _ = env
    sent = []
    def transport(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=answer())
    transport = httpx.MockTransport(transport)
    ai = AI(engine.store, transport)
    ai.configure({'revision': 0, 'api_key': 'saved-private-key', 'model': 'exact-selected-model', 'enabled': True})
    restarted = AI(engine.store, transport)
    args = dict(instructions='Teste', messages=[], tools=[], revision=1)
    assert restarted.turn(**args)['model'] == 'exact-selected-model'
    assert restarted.turn(**args, on_event=lambda _: None)['model'] == 'exact-selected-model'
    restarted.configure({'revision': 1, 'model': 'another-selected-model'})
    with pytest.raises(Fault): restarted.turn(**args)
    restarted.turn(**(args | {'revision': 2}))
    assert [r['model'] for r in sent] == ['exact-selected-model', 'exact-selected-model', 'another-selected-model']


def test_other_adapter_uses_same_conversation_contract_without_vendor_protocol(env):
    engine, context = env
    requests = []
    class FixtureProvider:
        def __init__(self, transport=None): pass
        def models(self, key): return [{'id': 'fixture-model'}]
        def turn(self, config, data):
            requests.append((config['model'], data))
            return {'text': 'Resposta de ensaio', 'model': config['model'], 'calls': [], 'output': []}
        def stream(self, config, data):
            yield {'type': 'text', 'delta': 'Resposta de ensaio'}
            yield {'type': 'result', 'result': self.turn(config, data)}
        def transcribe(self, config, raw, extension, media): return 'Transcrição de ensaio'
    engine.host.ai = AI(engine.store, providers=installed_providers() | {'fixture': FixtureProvider})
    engine.host.ai.configure({'revision': 0, 'api_key': 'private-fixture-key', 'provider': 'fixture', 'model': 'fixture-model', 'enabled': True})
    assert engine.host.ai.models({'revision': 1})['items'] == [{'id': 'fixture-model'}]
    result = engine.message(context, 'Olá', client_key='fixture-message-001')
    assert result['provider'] == 'fixture' and result['model'] == 'fixture-model'
    assert result['text'] == 'Resposta de ensaio' and requests[0][0] == 'fixture-model'
    assert engine.catalog(context)['inference'] == 'fixture'
    assert requests[0][1]['messages'][-1] == {'role': 'user', 'content': 'Olá'}
    with pytest.raises(Fault): engine.host.ai.configure({'revision': 1, 'provider': 'openai'})
    assert engine.host.ai.settings()['provider'] == 'fixture'


def test_catalog_through_signed_gateway_keeps_credentials_private(tmp_path):
    from argws_assistant.gateway import create_app
    from argws_assistant.gateway_client import Gateway
    from argws_assistant.store import Store
    key = tmp_path/'transport'/'transport.key'
    sent = []
    def provider(request):
        sent.append(request)
        return httpx.Response(200, json={'data': [{'id': 'gateway-model'}]})
    client = TestClient(create_app(tmp_path/'core', key, transport=httpx.MockTransport(provider)))
    def route(request):
        response = client.request(request.method, request.url.path, headers=dict(request.headers), content=request.content)
        return httpx.Response(response.status_code, content=response.content, headers=response.headers)
    gateway = Gateway(Store(tmp_path/'host', 'rehearsal'), key_path=key, transport=httpx.MockTransport(route))
    result = gateway.models({'revision': 0, 'api_key': 'private-gateway-key'})
    assert result == {'items': [{'id': 'gateway-model'}], 'revision': 0}
    assert sent[0].headers['authorization'] == 'Bearer private-gateway-key'
    assert not gateway.settings()['has_key']
    assert client.post('/internal/ai/models', json={'revision': 0}).status_code == 401
