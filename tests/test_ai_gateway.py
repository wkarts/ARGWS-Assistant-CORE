import json
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from argws_assistant.contracts import canonical
from argws_assistant.gateway import create_app, signature


def test_gateway_auth_replay_restart_binding_and_private_config(tmp_path):
    key = tmp_path/'transport'/'transport.key'
    app = create_app(tmp_path/'core', key)
    client = TestClient(app)
    installation = str(uuid4())
    def headers(method, path, body=b'', owner=installation, nonce=None):
        stamp, nonce = str(int(time.time())), nonce or uuid4().hex
        return {'X-Core-Application': 'rehearsal', 'X-Core-Installation': owner, 'X-Core-Time': stamp,
                'X-Core-Nonce': nonce, 'X-Core-Signature': signature(key.read_bytes(), method, path, stamp, nonce, 'rehearsal', owner, body),
                'Content-Type': 'application/json'}
    path = '/internal/ai/settings'
    assert client.get('/health/live').json()['protocol'] == '1.0'
    assert client.get(path).status_code == 401
    authenticated = headers('GET', path)
    assert client.get(path, headers=authenticated).json()['enabled'] is False
    assert client.get(path, headers=authenticated).status_code == 401
    restarted = TestClient(create_app(tmp_path/'core', key))
    assert restarted.get(path, headers=authenticated).status_code == 401
    assert restarted.get(path, headers=headers('GET', path, owner=str(uuid4()))).status_code == 403
    body = canonical({'revision': 0, 'api_key': 'test-not-real-secret', 'model': 'gpt-contract-test', 'enabled': True}).encode()
    saved = restarted.put(path, headers=headers('PUT', path, body), content=body)
    assert saved.status_code == 200 and saved.json()['has_key']
    assert 'test-not-real-secret' not in saved.text
    assert restarted.put(path, headers=headers('PUT', path, body), content=body+b' ').status_code == 401
    assert restarted.get('/v1/tools').status_code == 401


def test_private_gateway_progressive_protocol_and_no_replay(tmp_path, monkeypatch):
    from argws_assistant.ai import AI
    from argws_assistant.gateway_client import Gateway
    from argws_assistant.store import Store
    from argws_assistant.contracts import Fault
    import httpx
    import pytest
    key = tmp_path/'transport'/'transport.key'
    client = TestClient(create_app(tmp_path/'core', key))
    signed_requests = []
    def transport(request):
        signed_requests.append(request)
        result = client.request(request.method, request.url.path, content=request.content, headers=dict(request.headers))
        return httpx.Response(result.status_code, content=result.content, headers=result.headers)
    store = Store(tmp_path/'host', 'rehearsal')
    gateway = Gateway(store, key_path=key, transport=httpx.MockTransport(transport))
    gateway.configure({'revision': 0, 'api_key': 'test-not-real-secret', 'model': 'gpt-contract-test', 'enabled': True})
    def stream(self, **data):
        self._payload(**data)
        yield {'type': 'text', 'delta': 'Resposta '}
        yield {'type': 'text', 'delta': 'progressiva'}
        yield {'type': 'result', 'result': {'text': 'Resposta progressiva', 'calls': [], 'output': [], 'model': 'test'}}
    monkeypatch.setattr(AI, 'stream', stream)
    events = []
    result = gateway.turn(instructions='Teste', messages=[{'role': 'user', 'content': 'Oi'}], tools=[], revision=1, share_data=False, on_event=events.append)
    assert result['text'] == ''.join(e['delta'] for e in events)
    sent = signed_requests[-1]
    assert sent.url.path == '/internal/ai/stream'
    assert client.post(sent.url.path, headers=dict(sent.headers), content=sent.content).status_code == 401
    foreign = Gateway(Store(tmp_path/'foreign', 'rehearsal'), key_path=key, transport=httpx.MockTransport(transport))
    with pytest.raises(Fault):
        foreign.turn(instructions='Teste', messages=[], tools=[], revision=1, share_data=False, on_event=events.append)
