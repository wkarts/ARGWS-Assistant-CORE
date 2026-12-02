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
