import gzip
import shutil
from io import BytesIO
from zipfile import ZipFile

import pytest
from extract_upload import extract


def pdf_sample():
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 240 Td (DB_CONN_TIMEOUT) Tj ET")
    page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_extract_office_pdf():
    from docx import Document
    from openpyxl import Workbook
    assert "DB_CONN_TIMEOUT" in list(extract("a.pdf", pdf_sample()))[0][1]
    doc = Document()
    doc.add_paragraph("timeout")
    out = BytesIO()
    doc.save(out)
    assert list(extract("a.docx", out.getvalue())) == [("paragraph 1", "timeout")]
    book = Workbook()
    book.active.append(["timeout"])
    out = BytesIO()
    book.save(out)
    assert list(extract("a.xlsx", out.getvalue())) == [("Sheet, row 1", "timeout")]


@pytest.mark.parametrize("name,raw", [
    ("a.csv", b"api,timeout"), ("a.jsonl", b'{"message":"timeout"}'),
    ("a.xml", b"<a>timeout</a>"), ("a.yaml", b"message: timeout"),
    ("a.txt.gz", gzip.compress(b"timeout")), ("a.log", b"timeout")])
def test_text(name, raw):
    assert "timeout" in list(extract(name, raw))[0][1]


def test_archive():
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("a.log", "timeout")
    assert list(extract("a.zip", out.getvalue())) == [("a.log, line 1", "timeout")]
    with ZipFile(out, "a") as z:
        z.writestr("../bad.log", "bad")
    with pytest.raises(ValueError):
        list(extract("a.zip", out.getvalue()))


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Requires Tesseract")
@pytest.mark.parametrize("fmt,ext", [("PNG", "png"), ("JPEG", "jpg"), ("PDF", "pdf")])
def test_ocr(fmt, ext):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (700, 180), "white")
    ImageDraw.Draw(image).text((35, 40), "timeout error", fill="black", font_size=64)
    out = BytesIO()
    image.save(out, format=fmt)
    location, text = next(extract("a." + ext, out.getvalue()))
    assert "OCR" in location and "timeout" in text.lower()


def test_new_migrations():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect
    from importlib import import_module
    modules = [import_module("migrations.versions." + name) for name in
               ["ab9012345678_personal_accounts", "ab9012345679_evidence"]]
    with create_engine("sqlite://").begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            for module in modules:
                module.upgrade()
            assert "evidence_files" in inspect(conn).get_table_names()
            for module in reversed(modules):
                module.downgrade()
            assert not inspect(conn).get_table_names()
