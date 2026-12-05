"""A host update must not reload an older chat from its private AI service."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from argws_assistant import __version__
from argws_assistant.contracts import Fault
from argws_assistant.gateway_client import Gateway
from argws_assistant.http import install
import argws_assistant.http as host_http


@pytest.mark.parametrize('name', ['operator.js', 'operator.css', 'launcher.js', 'settings.js'])
def test_assets_remain_bound_to_host_sdk_with_older_service(tmp_path, monkeypatch, name):
    monkeypatch.setattr('argws_assistant.gateway.KEY_PATH', tmp_path/'transport.key')
    calls = []
    def old_asset(self, *args, **kwargs):
        calls.append(args)
        return b'old chat with obsolete provider labels'
    monkeypatch.setattr(Gateway, 'request', old_asset)
    app = FastAPI()
    install(app, '/assistant', lambda _: None, lambda: (None, None))
    with TestClient(app) as client:
        response = client.get('/assistant-assets/'+name)
        assert response.status_code == 200
        assert response.content == (Path(host_http.__file__).parent/'assets'/name).read_bytes()
        assert response.headers['X-Assistant-SDK'] == __version__
        assert response.headers['Cache-Control'] == 'no-cache'
        assert client.get('/assistant-assets/private.key').status_code == 404
    assert calls == []


@pytest.mark.parametrize('version', ['0.6.1', None, __version__])
def test_private_service_version_must_match_host_sdk(monkeypatch, version):
    monkeypatch.setattr(Gateway, 'request', lambda *a, **k: {'protocol': '1.0', 'core_version': version})
    if version == __version__:
        assert Gateway(None).settings()['core_version'] == version
    else:
        with pytest.raises(Fault, match='versões diferentes') as error:
            Gateway(None).settings()
        assert error.value.code == 'core_incompatible'
