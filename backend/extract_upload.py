"""One-shot parser. No credentials, user paths, network clients or database access."""
import csv
import gzip
import json
import re
import sys
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from zipfile import ZipFile

MAX = 32 * 1024**2


def mask(text):
    text = re.sub(r"(?i)\b(?:bearer\s+\S+|gsk_[\w-]+|sk-[\w-]{12,})", "[REDACTED]", text)
    return re.sub(r"""(?i)(?:password|passwd|authorization|secret|api[_-]?key|token)["']?\s*[:=].*""",
                  "[REDACTED]", text)


def check_zip(z):
    if len(z.infolist()) > 128 or sum(m.file_size for m in z.infolist()) > MAX:
        raise ValueError()
    for m in z.infolist():
        path = PurePosixPath(m.filename)
        if (path.is_absolute() or ".." in path.parts or "\\" in m.filename or ":" in m.filename
                or m.flag_bits & 1 or (m.external_attr >> 28) == 10
                or "vbaproject" in m.filename.lower() or path.suffix.lower() in {".exe", ".dll", ".bin"}):
            raise ValueError()


def ocr(image):
    import pytesseract
    if image.width * image.height > 12000000:
        raise ValueError()
    return pytesseract.image_to_string(image, timeout=10)


def extract(name, data, nested=False):
    ext = PurePosixPath(name).suffix.lower()
    src = BytesIO(data)
    if not data or data.startswith((b"MZ", b"\x7fELF")):
        raise ValueError()
    if ext in {".zip", ".gz"}:
        if nested:
            raise ValueError()
        if ext == ".gz":
            with gzip.GzipFile(fileobj=src) as stream:
                raw = stream.read(MAX + 1)
            if len(raw) > MAX:
                raise ValueError()
            yield from extract(name[:-3], raw, True)
        else:
            with ZipFile(src) as archive:
                check_zip(archive)
                for m in archive.infolist():
                    if not m.is_dir():
                        for pos, value in extract(m.filename, archive.read(m), True):
                            yield f"{m.filename}, {pos}", value
        return
    if ext in {".docx", ".xlsx"}:
        with ZipFile(src) as archive:
            check_zip(archive)
            if b"macroenabled" in archive.read("[Content_Types].xml").lower():
                raise ValueError()
        src.seek(0)
        if ext == ".xlsx":
            from openpyxl import load_workbook
            book = load_workbook(src, read_only=True, data_only=True, keep_links=False)
            for sheet in book:
                if (sheet.max_column or 0) > 512 or (sheet.max_row or 0) > 10000:
                    raise ValueError()
                for i, row in enumerate(sheet.values, 1):
                    yield f"{sheet.title}, row {i}", " ".join(str(c) for c in row if c is not None)
        else:
            from docx import Document
            doc = Document(src)
            for i, p in enumerate(doc.paragraphs, 1):
                yield f"paragraph {i}", p.text
            for t, table in enumerate(doc.tables, 1):
                for i, row in enumerate(table.rows, 1):
                    yield f"table {t}, row {i}", " ".join(c.text for c in row.cells)
        return
    if ext == ".pdf" and data.startswith(b"%PDF-"):
        from pypdf import PdfReader
        reader = PdfReader(src, strict=True)
        if reader.is_encrypted or len(reader.pages) > 50:
            raise ValueError()
        for i, page in enumerate(reader.pages):
            text = page.extract_text()
            if text.strip():
                yield f"page {i+1}", text
            else:
                import pypdfium2 as pdfium
                with pdfium.PdfDocument(data) as doc:
                    pg = doc[i]
                    if pg.get_width() * pg.get_height() * 4 > 12000000:
                        raise ValueError()
                    yield f"page {i+1}, OCR", ocr(pg.render(scale=2).to_pil())
        return
    if ext in {".png", ".jpg", ".jpeg"}:
        from PIL import Image
        with Image.open(src, formats=["PNG" if ext == ".png" else "JPEG"]) as image:
            yield "OCR", ocr(image)
        return
    if ext not in {".csv", ".log", ".txt", ".json", ".jsonl", ".xml", ".yaml", ".yml"}:
        raise ValueError()
    text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    if "\0" in text:
        raise ValueError()
    if ext == ".csv":
        for i, row in enumerate(csv.reader(StringIO(text), strict=True), 1):
            yield f"row {i}", ", ".join(row)
    elif ext in {".json", ".jsonl"}:
        if ext == ".json":
            obj = json.loads(text)
            records = obj if isinstance(obj, list) else [obj]
        else:
            records = (json.loads(line) for line in text.splitlines() if line.strip())
        for i, row in enumerate(records, 1):
            yield f"record {i}", json.dumps(row, ensure_ascii=False)
    else:
        if ext == ".xml":
            from defusedxml.ElementTree import fromstring
            fromstring(text, forbid_dtd=True)
        if ext in {".yaml", ".yml"}:
            import yaml
            if any(isinstance(t, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken)) for t in yaml.scan(text)):
                raise ValueError()
            yaml.safe_load(text)
        for i, line in enumerate(text.splitlines(), 1):
            yield f"line {i}", line


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
    rows = []
    size = 0
    for pos, value in extract(sys.argv[1], sys.stdin.buffer.read()):
        if value.strip():
            size += len(value)
            if len(rows) >= 2000 or size > 500000 or len(value) > 32000:
                raise ValueError()
            rows.append([mask(pos), mask(value)])
    if not rows:
        raise ValueError()
    print(json.dumps(rows))
