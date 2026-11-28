"""Bounded subprocess parser for text-bearing PDF and office files."""
import io
import sys
import xml.etree.ElementTree as xml
import zipfile

MAX_INPUT = 120000
MAX_TEXT = 30000
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
ODT_NS = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'


def extract(binary, suffix):
    if not binary or len(binary) > MAX_INPUT:
        raise ValueError('Invalid input bytes')
    if suffix in {'.docx', '.odt'}:
        member = 'word/document.xml' if suffix == '.docx' else 'content.xml'
        with zipfile.ZipFile(io.BytesIO(binary)) as archive:
            with archive.open(member) as doc:
                data = doc.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError('Word XML exceeds limit')
        source = data.decode('utf-8-sig')
        if '<!DOCTYPE' in source or '<!ENTITY' in source:
            raise ValueError('Invalid Word XML declaration')
        root = xml.fromstring(source)
        if suffix == '.odt':
            return '\n'.join(''.join(paragraph.itertext()) for paragraph in root.iter(ODT_NS + 'p'))
        return '\n'.join(''.join(t.text or '' for t in paragraph.iter(WORD_NS + 't'))
                         for paragraph in root.iter(WORD_NS + 'p'))
    if suffix == '.pdf':
        from pypdf import PdfReader

        document = PdfReader(io.BytesIO(binary), strict=True)
        if document.is_encrypted or len(document.pages) > 30:
            raise ValueError('Encrypted PDF or too many pages')
        pages = []
        size = 0
        for page in document.pages:
            text = page.extract_text()
            size += len(text) + 1
            if size > MAX_TEXT:
                raise ValueError('PDF text exceeds limit')
            pages.append(text)
        return '\n'.join(pages)
    raise ValueError('Unsupported document type')


if __name__ == '__main__':
    if sys.platform.startswith('linux'):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    content = extract(sys.stdin.buffer.read(MAX_INPUT + 1), sys.argv[1]).strip()
    if not content or len(content) > MAX_TEXT or '\x00' in content:
        raise ValueError('Invalid extracted text')
    sys.stdout.buffer.write(content.encode())
