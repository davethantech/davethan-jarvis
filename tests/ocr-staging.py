"""Rehearse local OCR using synthetic raster-only PDF and PNG documents."""
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from knowledge_import import parse_binary, parser_command


def stream(page, data):
    obj = DecodedStreamObject()
    obj.set_data(data)
    page.replace_contents(obj)


def main():
    name = NameObject
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        writer = PdfWriter()
        page = writer.add_blank_page(400, 200)
        page[name('/Resources')] = DictionaryObject({
            name('/Font'): DictionaryObject({name('/F1'): DictionaryObject({
                name('/Type'): name('/Font'), name('/Subtype'): name('/Type1'),
                name('/BaseFont'): name('/Helvetica'),
            })}),
        })
        stream(page, b'BT /F1 32 Tf 18 100 Td (ORCHARD FIXTURE) Tj ET')
        source = folder / 'original.pdf'
        writer.write(source)
        subprocess.run(['/usr/bin/pdftoppm', '-singlefile', '-r', '100', '-png', str(source),
                        str(folder / 'image')], check=True)
        subprocess.run(['/usr/bin/pdftoppm', '-singlefile', '-r', '100', '-gray', str(source),
                        str(folder / 'image')], check=True)
        pgm = (folder / 'image.pgm').read_bytes()
        magic, dimensions, color, pixels = pgm.split(b'\n', 3)
        assert magic == b'P5' and color == b'255'
        width, height = map(int, dimensions.split())
        scanned = PdfWriter()
        page = scanned.add_blank_page(400, 200)
        image = DecodedStreamObject()
        image.set_data(pixels)
        image.update({
            name('/Type'): name('/XObject'), name('/Subtype'): name('/Image'),
            name('/Width'): NumberObject(width), name('/Height'): NumberObject(height),
            name('/ColorSpace'): name('/DeviceGray'), name('/BitsPerComponent'): NumberObject(8),
        })
        page[name('/Resources')] = DictionaryObject({name('/XObject'): DictionaryObject({
            name('/Im1'): scanned._add_object(image.flate_encode()),
        })})
        stream(page, b'q 400 0 0 200 0 0 cm /Im1 Do Q')
        output = BytesIO()
        scanned.write(output)
        raster = (folder / 'image.png').read_bytes()
        if os.getenv('JARVIS_REQUIRE_PARSER_SANDBOX') == '1':
            # Preserve the sandbox diagnostic for this synthetic CI fixture.
            sandbox = parser_command('.png', True)
            subsystem = sandbox[:sandbox.index('--') + 1]
            subprocess.run(subsystem + [sys.executable, '-I', '-c',
                                        'import os,sys; assert not os.path.exists(sys.argv[1])',
                                        str(Path(__file__).resolve())], timeout=10, check=True, env={})
            result = subprocess.run(sandbox, input=raster,
                                    stdout=subprocess.PIPE, timeout=20, check=True, env={})
            assert b'ORCHARD' in result.stdout
        assert 'ORCHARD' in parse_binary(raster, '.png', True)
        assert 'ORCHARD' in parse_binary(output.getvalue(), '.pdf', True)
    print('PNG and scanned PDF OCR verified; namespace required:', os.getenv('JARVIS_REQUIRE_PARSER_SANDBOX', '0'))


if __name__ == '__main__':
    main()
