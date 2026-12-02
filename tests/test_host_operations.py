import base64
import hmac
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from core.contracts import ApplicationContract, Empty, Summary, host_action
from core.host_auth import validate_policy
from core.main import create_app
from core.registry import HostAdapter, Registry, configured_registry
from core.state import State

NOW = datetime(2026, 12, 2, tzinfo=UTC)


def signed(app='escriture', scope='action:book_document', key='x'*40, kid='', tenant='company', jti=None):
    enc = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b'=').decode()
    header = {'alg':'HS256', 'typ':'JWT', **({'kid':kid} if kid else {})}
    claims = {'iss':app, 'aud':'assistant-core', 'sub':f'{kid}:user' if kid else 'user',
              'tenant':tenant, 'role':'operator', 'scope':scope, 'iat':int(NOW.timestamp()),
              'exp':int(NOW.timestamp())+45, 'jti':jti or str(uuid4())}
    data = enc(header) + '.' + enc(claims)
    signature = base64.urlsafe_b64encode(hmac.digest(key.encode(), data.encode(), 'sha256')).rstrip(b'=').decode()
    return {'Authorization':'Bearer '+data+'.'+signature}


def test_action_gate_requires_exact_scope_persistent_state_and_published_write(tmp_path):
    hosts = {'escriture':{'secret':'x'*40, 'tenants':{'company':{'operator':['catalog','action:book_document']}}}}
    path = '/v1/authorizations/escriture/book_document'
    with TestClient(create_app({}, lambda:NOW, hosts=hosts)) as client:
        assert client.post(path, json={}, headers=signed()).status_code == 503
    state = State(tmp_path/'state.db')
    with TestClient(create_app({}, lambda:NOW, hosts=hosts, state=state)) as client:
        assert client.get('/health/ready').status_code == 200
        assert client.post(path, json={}, headers=signed(scope='catalog')).status_code == 403
        assert client.post(path, json={'document':'must-stay-local'}, headers=signed()).status_code == 422
        header = signed()
        result = client.post(path, json={}, headers=header)
        assert result.status_code == 200
        assert result.json()['confirmation'] == 'required'
        assert client.post(path, json={}, headers=header).status_code == 401
        assert client.post('/v1/authorizations/pige/create_charge', json={}, headers=signed()).status_code == 403


def test_multiple_installations_of_same_application_are_isolated_and_survive_restart(tmp_path):
    hosts = {'escriture':{'installations':{
        name:{'secret':key*40, 'tenants':{name+':company':{'operator':['action:book_document']}}}
        for name, key in [('office-a','a'), ('office-b','b')]
    }}}
    state = State(tmp_path/'state.db')
    ident = str(uuid4())
    a = signed(key='a'*40, kid='office-a', tenant='office-a:company', jti=ident)
    b = signed(key='b'*40, kid='office-b', tenant='office-b:company', jti=ident)
    path = '/v1/authorizations/escriture/book_document'
    with TestClient(create_app({}, lambda:NOW, hosts=hosts, state=state)) as client:
        assert client.post(path, json={}, headers=a).status_code == 200
        assert client.post(path, json={}, headers=b).status_code == 200
        assert client.post(path, json={}, headers=signed(key='a'*40, kid='office-b', tenant='office-b:company')).status_code == 401
        assert client.post(path, json={}, headers=signed(key='a'*40, kid='office-a', tenant='office-b:company')).status_code == 401
    restored = State(tmp_path/'state.db')
    restored.revoke(int(NOW.timestamp()), 'escriture', 'office-a:company', 'office-a:user')
    with TestClient(create_app({}, lambda:NOW, hosts=hosts, state=restored)) as client:
        assert client.post(path, json={}, headers=a).status_code == 403
        assert client.post(path, json={}, headers=b).status_code == 401
        assert client.post(path, json={}, headers=signed(key='b'*40, kid='office-b', tenant='office-b:company')).status_code == 200


def test_third_application_registered_without_changing_core(tmp_path):
    contract = ApplicationContract(contract_version='1.0', app='inventory', name='Estoque', actions=(
        host_action('summary', 'Consultar estoque', 'read', Summary),
    ))
    path = tmp_path/'contracts.json'
    path.write_text(json.dumps([contract.model_dump()]))
    registry = configured_registry(path)
    hosts = {'inventory':{'secret':'x'*40, 'tenants':{'company':{'operator':['catalog','action:summary']}}}}
    with TestClient(create_app({}, lambda:NOW, registry=registry, hosts=hosts)) as client:
        catalog = client.get('/v1/contracts', headers=signed(app='inventory', scope='catalog')).json()
        assert [item['app'] for item in catalog['apps']] == ['inventory']
        result = client.post('/v1/authorizations/inventory/summary', json={}, headers=signed(app='inventory', scope='action:summary'))
        assert result.status_code == 200 and result.json()['action'] == 'summary'
    with pytest.raises(ValueError):
        Registry([HostAdapter(contract), HostAdapter(contract)])
    unsafe = contract.model_dump()
    unsafe['actions'][0]['input_schema'] = {'$ref':'https://not-contacted.invalid/schema'}
    with pytest.raises(ValueError):
        Registry([HostAdapter(ApplicationContract.model_validate(unsafe))])


@pytest.mark.parametrize('scopes', ['catalog', ['*'], ['catalog','catalog'], [None]])
def test_malformed_policy_fails_at_startup(scopes):
    with pytest.raises(ValueError):
        validate_policy({'fixture':{'secret':'x'*40,'tenants':{'t':{'role':scopes}}}})


def test_external_write_cannot_be_declared_without_confirmation():
    from core.contracts import ActionContract
    with pytest.raises(ValueError):
        ActionContract(id='write',label='Write',mode='write',input_schema={},output_schema={},example={})
