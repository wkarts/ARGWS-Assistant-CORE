from dataclasses import replace
from io import BytesIO
import zipfile

import pytest

from argws_assistant.attachments import inspect, unpack
from argws_assistant.contracts import Context, Fault
from argws_assistant.store import Store
from argws_assistant.vault import Vault, local_cipher


def archive(entries):
    output = BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in entries: z.writestr(name, data)
    return output.getvalue()


@pytest.mark.parametrize('name,raw', [('fake.xml', b'not XML'), ('x.exe', b'MZ'), ('../x.xml', b'<x/>'),
    ('x.xml', b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///etc/passwd">]><x>&x;</x>')])
def test_spoof_traversal_and_active_xml_rejected(name, raw):
    with pytest.raises(Fault): inspect(name, raw)


def test_zip_is_bounded_and_contains_only_passive_admitted_documents():
    good = b'<synthetic>example</synthetic>'
    items, errors = unpack([('batch.zip', archive([('sub/ok.xml', good), ('../outside.xml', good), ('program.exe', b'MZ')]))])
    assert [item.name for item in items] == ['ok.xml']
    assert errors
    nested = archive([('inner.zip', archive([('ok.xml', good)]))])
    assert unpack([('outer.zip', nested)])[1]
    bomb = archive([('bomb.xml', b'<x>'+b'a'*2_000_000+b'</x>')])
    assert unpack([('bomb.zip', bomb)])[1]


def test_originals_are_encrypted_integrity_checked_and_private(tmp_path):
    store = Store(tmp_path/'state', 'rehearsal')
    context = Context('rehearsal', store.installation, 'ana', {'school': 'one'}, 'v1')
    vault = Vault(store, local_cipher(store.root))
    conversation = store.create(context, 'conversation', {}, status='active')
    raw = b'<private>synthetic evidence</private>'
    item = vault.put(context, raw, name='doc.xml', kind='xml', conversation=conversation['id'])
    assert vault.put(context, raw, name='resent.xml', kind='xml', conversation=conversation['id'])['id'] == item['id']
    for other in (replace(context, principal='bia'), replace(context, business={'school': 'two'})):
        with pytest.raises(Fault): vault.read(other, item['id'])
    files = list(vault.root.iterdir())
    assert len(files) == 1 and raw not in files[0].read_bytes()
    files[0].write_bytes(b'damaged')
    with pytest.raises(Fault, match='corrompido'): vault.read(context, item['id'])
    with pytest.raises(Fault): vault.delete_conversation(replace(context, principal='bia'), conversation['id'], conversation['revision'])
    vault.delete_conversation(context, conversation['id'], conversation['revision'])
    assert list(vault.root.iterdir()) == []
    with pytest.raises(Fault): vault.read(context, item['id'])
