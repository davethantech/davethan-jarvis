import base64
from io import BytesIO
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from test_app import clients


def fixture(name, body, **fields):
    return {'filename': name, 'content_base64': base64.b64encode(body).decode(), **fields}


def test_file_import_is_atomic_and_private_by_default(clients):
    admin, employee = clients
    files = [
        fixture('orchid.md', 'Orchid watering café'.encode(), visibility='staff'),
        fixture('archive.csv', b'confidential,orchid'),
    ]
    route = '/api/knowledge/import'
    assert employee.post(route, json={'files': files}).status_code == 403
    invalid = files + [fixture('../escape.txt', b'invalid')]
    assert admin.post(route, json={'files': invalid}).status_code == 422
    assert admin.get('/api/knowledge/ranked?q=orchid').json() == []
    assert admin.post(route, json={'files': files}).status_code == 200
    assert len(admin.get('/api/knowledge/ranked?q=orchid').json()) == 2
    [source] = employee.get('/api/knowledge/ranked?q=orchid').json()
    assert 'café' in source['excerpt']
    assert employee.post('/api/knowledge/reindex', json={'ids': [1]}).status_code == 403


def test_binary_document_import_is_bounded_and_private(clients):
    admin, employee = clients
    word = BytesIO()
    with ZipFile(word, 'w') as archive:
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Binary orchard</w:t></w:r></w:p></w:body></w:document>')
    odt = BytesIO()
    with ZipFile(odt, 'w') as archive:
        archive.writestr('content.xml', '<document xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><text:p>Binary orchard</text:p></document>')
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    name = NameObject
    page[name('/Resources')] = DictionaryObject({
        name('/Font'): DictionaryObject({name('/F1'): DictionaryObject({
            name('/Type'): name('/Font'), name('/Subtype'): name('/Type1'), name('/BaseFont'): name('/Helvetica'),
        })}),
    })
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 10 10 Td (Binary orchard) Tj ET')
    page.replace_contents(stream)
    pdf = BytesIO()
    writer.write(pdf)
    result = admin.post('/api/knowledge/import', json={'files': [
        fixture('fixture.docx', word.getvalue()), fixture('fixture.pdf', pdf.getvalue()),
        fixture('fixture.odt', odt.getvalue()),
    ]})
    assert result.status_code == 200, result.text
    assert len(admin.get('/api/knowledge/ranked?q=orchard').json()) == 3
    assert employee.get('/api/knowledge/ranked?q=orchard').json() == []
    assert admin.post('/api/knowledge/import', json={'files': [fixture('invalid.pdf', b'bad')]}).status_code == 422


def test_import_resume_and_malicious_archives(clients):
    admin, _ = clients
    route = '/api/knowledge/import'
    headers = {'Idempotency-Key': 'fixture-batch'}
    files = {'files': [fixture('memo.txt', b'Batch fixture')]}
    first = admin.post(route, headers=headers, json=files)
    assert first.status_code == 200
    assert admin.post(route, headers=headers, json=files).json() == first.json()
    assert admin.post(route, headers=headers, json={'files': [fixture('new.txt', b'new')]}).status_code == 409
    from zipfile import ZIP_DEFLATED
    archive = BytesIO()
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as file:
        file.writestr('word/document.xml', b'x' * 1_000_001)
    assert admin.post(route, json={'files': [fixture('oversized.docx', archive.getvalue())]}).status_code == 422
    archive = BytesIO()
    with ZipFile(archive, 'w') as file:
        file.writestr('word/document.xml', b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///tmp/fixture">]><x>&x;</x>')
    assert admin.post(route, json={'files': [fixture('entity.docx', archive.getvalue())]}).status_code == 422
