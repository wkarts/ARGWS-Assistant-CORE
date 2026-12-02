import importlib.util
from pathlib import Path
import sys

import pytest

from argws_assistant.contracts import Context, Fault
from argws_assistant.engine import validate
from argws_assistant.integrity import verify


def test_bundle_integrity_and_reproducibility_without_runtime_network(tmp_path, monkeypatch):
    scripts = Path(__file__).resolve().parents[1] / 'scripts'
    monkeypatch.syspath_prepend(str(scripts))
    from bundle_core import bundle
    from package_sdk import package
    lock = bundle(tmp_path / 'embedded')
    import socket
    monkeypatch.setattr(socket, 'create_connection', lambda *a, **k: pytest.fail('Runtime attempted network access'))
    assert verify(tmp_path / 'embedded/argws_assistant')['sha256'] == lock['sha256']
    package(tmp_path / 'first.zip')
    package(tmp_path / 'second.zip')
    assert (tmp_path / 'first.zip').read_bytes() == (tmp_path / 'second.zip').read_bytes()
    (tmp_path / 'embedded/argws_assistant/engine.py').write_text('tampered')
    with pytest.raises(Fault, match='integridade'):
        verify(tmp_path / 'embedded/argws_assistant')


def test_native_context_is_immutable_and_formats_are_enforced():
    source = {'unit': 'one'}
    context = Context('rehearsal', 'installation', 'native-user', source, 'roles')
    source['unit'] = 'two'
    assert context.business['unit'] == 'one'
    with pytest.raises(TypeError): context.business.update(unit='two')
    assert context.data()['business'] == {'unit': 'one'}
    with pytest.raises(Fault): validate({'type': 'string', 'format': 'date'}, '2026-02-31')
    with pytest.raises(Fault): validate({'type': 'string', 'format': 'uuid'}, '../../other')
