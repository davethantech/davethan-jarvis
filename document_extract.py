"""Bounded subprocess parser for text-bearing PDF and office files."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as xml
import zipfile

MAX_INPUT = 120000
MAX_TEXT = 30000
WORD_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
ODT_NS = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'


def recognize(image, cwd):
    completed = subprocess.run(
        ['/usr/bin/tesseract', str(image), 'stdout', '-l', 'eng'],
        cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=5, check=True, env=dict(os.environ, OMP_THREAD_LIMIT='1'),
    )
    return completed.stdout.decode('utf-8')


def scanned_text(binary, suffix):
    if sys.platform != 'linux':
        raise ValueError('OCR requires the Linux staging runtime')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        path = root / ('input' + suffix)
        path.write_bytes(binary)
        if suffix != '.pdf':
            return recognize(path, root)
        subprocess.run(
            ['/usr/bin/pdftoppm', '-f', '1', '-l', '5', '-scale-to', '1400', '-png',
             str(path), str(root / 'page')], timeout=5, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=root,
        )
        return '\n'.join(recognize(page, root) for page in sorted(root.glob('page-*.png')))


def extract(binary, suffix, ocr=False):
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
        text = '\n'.join(pages)
        if ocr and not text.strip():
            if len(document.pages) > 5:
                raise ValueError('Scanned PDF exceeds five-page OCR limit')
            return scanned_text(binary, suffix)
        return text
    if ocr and suffix == '.png' and binary.startswith(b'\x89PNG\r\n\x1a\n'):
        return scanned_text(binary, suffix)
    raise ValueError('Unsupported document type')


if __name__ == '__main__':
    if sys.platform.startswith('linux'):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (9, 9))
        resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))
    content = extract(sys.stdin.buffer.read(MAX_INPUT + 1), sys.argv[1], '--ocr' in sys.argv[2:]).strip()
    if not content or len(content) > MAX_TEXT or '\x00' in content:
        raise ValueError('Invalid extracted text')
    sys.stdout.buffer.write(content.encode())
