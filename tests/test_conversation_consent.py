from dataclasses import replace
import json
import pytest

from argws_assistant.contracts import Fault
from argws_assistant.chat import name_for
from test_embedded_engine import env
from test_ai_chat import answer, configure


def set_consent(engine, ctx, enabled):
    row = engine.conversation(ctx)
    return engine.set_data_sharing(ctx, row['id'], row['revision'], enabled, True)


def test_conversation_consent_is_opt_in_private_revocable_and_configuration_bound(env):
    engine, ctx = env
    op = name_for(engine.host.manifest.operation('stock.pending'))
    requests = configure(engine, [answer('', [(op, {})]), answer('Pronto')] * 5)
    engine.message(ctx, 'Consultar', client_key='without-consent')
    assert json.loads(requests[-1]['input'][-1]['output'])['external_data_disabled']
    saved = set_consent(engine, ctx, True)
    for key in ('first-consented', 'second-consented'):
        engine.message(ctx, 'Consultar', client_key=key)
        assert json.loads(requests[-1]['input'][-1]['output'])['result'] == {'items': [10]}
    assert not engine.conversation(replace(ctx, principal='bia')).get('data_sharing')
    assert not engine.conversation(replace(ctx, business={'unit': 'two'})).get('data_sharing')
    with pytest.raises(Fault):
        engine.set_data_sharing(replace(ctx, principal='bia'), saved['id'], saved['revision'], True, True)
    set_consent(engine, ctx, False)
    engine.message(ctx, 'Consultar', client_key='after-revocation')
    assert json.loads(requests[-1]['input'][-1]['output'])['external_data_disabled']
    set_consent(engine, ctx, True)
    settings = engine.host.ai.settings()
    engine.host.ai.configure({'revision': settings['revision'], 'model': 'another-reviewed-model'})
    # Updating provider settings invalidates the previously saved preference.
    row = engine.conversation(ctx)
    assert row['data_sharing']['configuration_revision'] != engine.host.ai.settings()['revision']
    engine.message(ctx, 'Consultar', client_key='configuration-changed')
    assert json.loads(requests[-1]['input'][-1]['output'])['external_data_disabled']


def test_revoking_consent_during_inference_prevents_subsequent_tools(env):
    engine, ctx = env
    configure(engine, [])
    set_consent(engine, ctx, True)
    def revoke(**kwargs):
        set_consent(engine, ctx, False)
        return {'model': 'fixture', 'calls': [{'id': 'one', 'name': name_for(engine.host.manifest.operation('stock.adjust')),
                 'arguments': {'quantity': 99}}], 'output': []}
    engine.host.ai.turn = revoke
    result = engine.message(ctx, 'Ajustar', client_key='revoked-during-call')
    assert result['error']['code'] == 'data_consent_changed'
    assert engine.list(ctx, 'operation') == []


def test_consent_requires_confirmation_and_installation_policy(env):
    engine, ctx = env
    configure(engine, [])
    row = engine.conversation(ctx)
    with pytest.raises(Fault):
        engine.set_data_sharing(ctx, row['id'], row['revision'], True, False)
    config = engine.host.ai.settings()
    engine.host.ai.configure({'revision': config['revision'], 'allow_data': False})
    with pytest.raises(Fault):
        set_consent(engine, ctx, True)
