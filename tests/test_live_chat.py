"""Real ledger, HTTP and native services; the paid provider is a protocol fixture."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
import json
import time

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from argws_assistant.ai import AI
from argws_assistant.providers.openai import OpenAIProvider
from argws_assistant.contracts import Fault
from argws_assistant.http import install
from argws_assistant.scope import ScopePolicy, select_months
from argws_assistant.turns import Turns
from test_ai_chat import answer, configure
from test_embedded_engine import env


def test_shared_destination_policy_has_no_product_branch_or_clock(env):
    _, context = env
    for product in ('escriture', 'pige360', 'third-rehearsal'):
        active = replace(context, application=product, business={'unit': 'one', 'period': '2026'})
        policy = ScopePolicy(('unit', 'period'))
        assert policy.select(active) == active.business
        assert policy.select(active, {'period': '2025'}) == {'unit': 'one', 'period': '2025'}
        assert policy.select(active, {'period': 'all'})['period'] == 'all'
        assert active.business['period'] == '2026'
        with pytest.raises(Fault): policy.select(active, {'unit': 'two'}, native={'unit': 'one'})
        with pytest.raises(Fault): policy.select(active, {'principal': 'another-user'})
    assert select_months('2026-free') == tuple(f'2026-{i:02d}' for i in range(1, 13))
    assert select_months('2026-12', {'period': '2025-08'}) == ('2025-08',)
    assert select_months('2026-12', {'start': '2025-12', 'end': '2026-02'}) == ('2025-12', '2026-01', '2026-02')
    for scope in ({'start': '2026-01'}, {'period': '2026-13'}, {'period': '2026-01', 'end': '2026-02'},
                  {'start': '2026-02', 'end': '2026-01'}, {'start': '2020-01', 'end': '2026-01'}, []):
        with pytest.raises(Fault): select_months('2026-free', scope)


def streaming_ai(engine, events, requests=None):
    configure(engine, [])
    def transport(request):
        if requests is not None: requests.append(json.loads(request.content))
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
            content=''.join('data: '+json.dumps(event)+'\n\n' for event in events))
    engine.host.ai.transport = httpx.MockTransport(transport)


def test_provider_stream_displays_text_only_and_waits_for_completed_tools(env):
    engine, _ = env
    requests, visible = [], []
    final = answer('Olá **Codisplan**')
    streaming_ai(engine, [
        {'type': 'response.reasoning_text.delta', 'delta': 'PRIVATE REASONING'},
        {'type': 'response.function_call_arguments.delta', 'delta': '{"quantity":99'},
        {'type': 'response.output_text.delta', 'delta': 'Olá '},
        {'type': 'response.output_text.delta', 'delta': '**Codisplan**'},
        {'type': 'response.completed', 'response': final}], requests)
    result = engine.host.ai.turn(instructions='Teste', messages=[{'role': 'user', 'content': 'Oi'}], tools=[],
                                 revision=1, on_event=visible.append)
    assert result['text'] == 'Olá **Codisplan**'
    assert ''.join(e.get('delta', '') for e in visible) == result['text']
    assert requests[0]['stream'] and requests[0]['store'] is False
    assert result['calls'] == []


def test_incomplete_stream_never_creates_or_executes_partial_tool(env):
    engine, context = env
    streaming_ai(engine, [{'type': 'response.function_call_arguments.delta', 'delta': '{"quantity":99}'}])
    turns = Turns(engine)
    row = turns.enqueue(context, 'Ajuste para 99', client_key='stream-fail-001')
    assert Turns.run_one(engine.store, lambda _: engine.host)
    result = turns.get(context, row['id'])
    assert result['status'] == 'failed' and result['error']['code'] == 'provider_incomplete'
    assert engine.list(context, 'operation') == []
    assert not Turns.run_one(engine.store, lambda _: engine.host)


def test_http_live_response_reopen_three_messages_and_private_scope(env):
    engine, context = env
    configure(engine, [])
    started, proceed = Event(), Event()
    invocations = []
    def provider(**kwargs):
        invocations.append(kwargs['messages'])
        kwargs['on_event']({'type': 'phase', 'phase': 'responding', 'label': 'Resposta parcial'})
        # Text throttling is intentionally exercised with a provider interval.
        time.sleep(.16)
        kwargs['on_event']({'type': 'text', 'delta': 'Respondendo agora'})
        started.set()
        assert proceed.wait(5)
        return OpenAIProvider._result(answer('Resposta final '+str(len(invocations))), 'test')
    engine.host.ai.turn = provider
    app = FastAPI()
    def resolve(request):
        return engine, replace(context, principal=request.headers.get('x-user', 'ana'),
                               business={'unit': request.headers.get('x-unit', 'one'), 'period': '2026'})
    install(app, '/assistant', resolve, lambda: (engine.store, lambda _: engine.host))
    client = TestClient(app)
    with ThreadPoolExecutor() as pool:
        for i in range(3):
            started.clear(); proceed.clear()
            payload = {'text': 'Pedido '+str(i), 'client_key': 'consecutive-'+str(i)}
            sent = client.post('/assistant/turns', json=payload)
            assert sent.status_code == 202, sent.text
            task = sent.json()
            accepted = client.get('/assistant/conversation')
            assert accepted.headers['cache-control'] == 'no-store'
            assert any(m.get('client_key') == payload['client_key'] for m in accepted.json()['messages'])
            job = pool.submit(Turns.run_one, engine.store, lambda _: engine.host)
            assert started.wait(5)
            path = '/assistant/turns/'+task['id']
            live = client.get(path).json()
            assert live['partial_text'] == 'Respondendo agora' and live['status'] == 'running'
            assert client.get(path, headers={'x-user': 'bia'}).status_code == 404
            assert client.get(path, headers={'x-unit': 'two'}).status_code == 404
            assert client.get('/assistant/conversation').json()['turns'][0]['id'] == task['id']
            assert client.post('/assistant/turns', json=payload).json()['id'] == task['id']
            assert client.post('/assistant/turns', json=payload | {'client_key': 'competing-'+str(i)}).status_code == 409
            proceed.set(); assert job.result(5)
            assert client.get(path).json()['status'] == 'completed'
            assert len(invocations) == i+1
    messages = client.get('/assistant/conversation').json()['messages']
    assert len(messages) == 6 and len({m['id'] for m in messages}) == 6


def test_cancel_during_inference_preserves_native_approval_and_accepts_followup(env):
    engine, context = env
    configure(engine, [])
    turns = Turns(engine)
    task = turns.enqueue(context, 'Prepare uma alteração', client_key='cancelled-001')
    def provider(**kwargs):
        turns.cancel(context, task['id'])
        return OpenAIProvider._result(answer('', [('op_not_authorized', {'quantity': 99})]), 'test')
    engine.host.ai.turn = provider
    Turns.run_one(engine.store, lambda _: engine.host)
    assert turns.get(context, task['id'])['status'] == 'cancelled'
    assert engine.list(context, 'operation') == []
    engine.host.ai = AI(engine.store, httpx.MockTransport(lambda _: httpx.Response(200, json=answer('Novo pedido recebido'))))
    next_task = turns.enqueue(context, 'Vamos continuar', client_key='cancelled-002')
    Turns.run_one(engine.store, lambda _: engine.host)
    assert turns.get(context, next_task['id'])['status'] == 'completed'


def test_restart_does_not_replay_running_inference_and_recovers_queued(env):
    engine, context = env
    requests = configure(engine, [answer('Após reinício')])
    turns = Turns(engine)
    task = turns.enqueue(context, 'Pedido interrompido', client_key='restart-001')
    with engine.store.transaction() as db:
        db.execute("UPDATE objects SET state='running',lease='dead',lease_until=? WHERE id=?", (time.time()-1, task['id']))
    assert not Turns.run_one(engine.store, lambda _: engine.host)
    assert turns.get(context, task['id'])['status'] == 'interrupted' and not requests
    queued = turns.enqueue(context, 'Novo pedido', client_key='restart-002')
    Turns.run_one(engine.store, lambda _: engine.host)
    assert turns.get(context, queued['id'])['status'] == 'completed' and len(requests) == 1


@pytest.mark.parametrize('change', ['role', 'consent', 'configuration'])
def test_pending_turn_revalidates_before_provider_call(env, change):
    engine, context = env
    requests = configure(engine, [answer('Não deve ocorrer')])
    task = Turns(engine).enqueue(context, 'Leia os dados', client_key='revalidate-001')
    if change == 'role': engine.host.role = 'v2'
    elif change == 'configuration': engine.host.ai.configure({'revision': 1, 'enabled': False})
    else:
        conversation = engine.conversation(context)
        engine.set_data_sharing(context, conversation['id'], conversation['revision'], True, True)
    Turns.run_one(engine.store, lambda _: engine.host)
    row = engine.store.get(context, 'turn', task['id'])
    assert row['status'] == 'failed' and requests == []
