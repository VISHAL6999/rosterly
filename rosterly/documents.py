"""Local document extraction. No model calls, external uploads, or roster writes."""

import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime, time
from pathlib import Path
from zipfile import ZipFile, BadZipFile

MAX_UPLOAD = 4_000_000
MAX_ROWS = 1001  # Includes a header.
MAX_COLUMNS = 40
MAX_CELL = 4000
MAX_TEXT = 200_000
MAX_TABLES = 20
MAX_PIXELS = 16_000_000
SUPPORTED = {".csv", ".tsv", ".txt", ".xlsx", ".docx", ".pdf", ".png", ".jpg", ".jpeg"}


class DocumentError(ValueError):
    pass


def cell(value):
    if value is None:
        return ""
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    result = str(value).replace("\x00", "").strip()
    if len(result) > MAX_CELL:
        raise DocumentError(
            "A cell exceeds 4,000 characters. Split the document into smaller tables."
        )
    return result


def table(label, rows):
    cleaned = []
    for row in rows:
        if len(row) > MAX_COLUMNS:
            raise DocumentError(
                "A table exceeds 40 columns. Export only the relevant columns."
            )
        values = [cell(v) for v in row]
        if any(values):
            cleaned.append(values)
        if len(cleaned) > MAX_ROWS:
            raise DocumentError(
                "A table exceeds 1,000 data rows. Split it into smaller files."
            )
    if not cleaned:
        return None
    width = max(len(r) for r in cleaned)
    while width and all(len(r) < width or not r[width - 1] for r in cleaned):
        width -= 1
    return {
        "label": label,
        "rows": [r[:width] + [""] * max(0, width - len(r)) for r in cleaned],
    }


def text_rows(text):
    """Keep unstructured prose as one column; never invent names or requirements."""
    if len(text) > MAX_TEXT:
        raise DocumentError(
            "Extracted text exceeds 200,000 characters. Split this document."
        )
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    sample = "\n".join(lines[:30])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        return list(csv.reader(io.StringIO(text), dialect, strict=True))
    except csv.Error:
        return [re.split(r"\t+| {2,}", line) for line in lines]


def checked_zip(data):
    try:
        archive = ZipFile(io.BytesIO(data))
        items = archive.infolist()
        if len(items) > 1000 or sum(i.file_size for i in items) > 30_000_000:
            archive.close()
            raise DocumentError("The Office file expands beyond the document limit.")
        if any(i.flag_bits & 1 for i in items):
            archive.close()
            raise DocumentError("Password-protected documents are not supported.")
        return archive
    except BadZipFile:
        raise DocumentError(
            "This is not a readable Office document. Re-save it as XLSX or DOCX."
        ) from None


def extract_xlsx(data, warnings):
    from openpyxl import load_workbook

    with checked_zip(data) as archive:
        if "xl/workbook.xml" not in archive.namelist():
            raise DocumentError("The file does not contain an Excel workbook.")
    book = load_workbook(
        io.BytesIO(data), read_only=True, data_only=False, keep_links=False
    )
    tables = []
    try:
        if len(book.worksheets) > MAX_TABLES:
            raise DocumentError(
                "The workbook exceeds 20 sheets. Upload the relevant sheets separately."
            )
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                warnings.append(f"Hidden sheet skipped: {sheet.title}.")
                continue
            if (sheet.max_column or 0) > MAX_COLUMNS or (sheet.max_row or 0) > MAX_ROWS:
                raise DocumentError(
                    "A worksheet exceeds 40 columns or 1,001 rows. Remove unused rows/columns and re-save."
                )
            rows = []
            for row in sheet.iter_rows():
                values = []
                for c in row:
                    if c.data_type == "f":
                        raise DocumentError(
                            f"Sheet {sheet.title} contains formulas. In Excel, copy and paste as values before uploading; formulas are never evaluated."
                        )
                    if c.data_type == "e":
                        raise DocumentError(
                            f"Sheet {sheet.title} contains an Excel error. Correct it before uploading."
                        )
                    values.append(c.value)
                rows.append(values)
                if len(rows) > MAX_ROWS:
                    raise DocumentError("Worksheet row limit exceeded.")
            found = table(sheet.title, rows)
            if found:
                tables.append(found)
    finally:
        book.close()
    return tables, ""


def extract_docx(data, warnings):
    from defusedxml.ElementTree import fromstring

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with checked_zip(data) as archive:
        if "word/document.xml" not in archive.namelist():
            raise DocumentError("The file does not contain a Word document.")
        root = fromstring(archive.read("word/document.xml"))
    paragraphs = [
        "".join(t.text or "" for t in p.findall(".//w:t", ns))
        for p in root.findall(".//w:body/w:p", ns)
    ]
    text = "\n".join(paragraphs)
    tables = []
    for n, node in enumerate(root.findall(".//w:body/w:tbl", ns), 1):
        rows = []
        for tr in node.findall("w:tr", ns):
            rows.append(
                [
                    " ".join(
                        "".join(t.text or "" for t in p.findall(".//w:t", ns))
                        for p in tc.findall("w:p", ns)
                    )
                    for tc in tr.findall("w:tc", ns)
                ]
            )
        found = table(f"Word table {n}", rows)
        if found:
            tables.append(found)
    if not tables and text.strip():
        found = table("Word text", text_rows(text))
        if found:
            tables.append(found)
        warnings.append(
            "No Word table was found. Text was split by delimiters or spacing; check the result carefully."
        )
    warnings.append(
        "Merged cells, headers, footers, text boxes, and embedded images may need manual transcription. Review the original document."
    )
    return tables, text


def ocr_binary():
    """Use an installed engine or an app-local conda environment; never upload-supplied paths."""
    installed = shutil.which("tesseract")
    if installed:
        return installed
    local = Path(__file__).resolve().parents[1] / ".ocr" / "bin" / "tesseract"
    return str(local) if local.is_file() and os.access(local, os.X_OK) else None


def ocr_image(image):
    binary = ocr_binary()
    if not binary:
        raise DocumentError(
            "OCR is not installed on this server. Install Tesseract with English language data, or upload a text-based PDF/XLSX/DOCX instead. See deploy/DOCUMENTS.md."
        )
    if image.width * image.height > MAX_PIXELS:
        raise DocumentError("Image exceeds 16 megapixels. Resize it before uploading.")
    with tempfile.TemporaryDirectory(prefix="rosterly-ocr-") as directory:
        path = Path(directory) / "page.png"
        image.convert("RGB").save(path, format="PNG")
        try:
            result = subprocess.run(
                [
                    binary,
                    str(path),
                    "stdout",
                    "-l",
                    "eng",
                    "--psm",
                    "6",
                    "-c",
                    "preserve_interword_spaces=1",
                ],
                capture_output=True,
                timeout=15,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise DocumentError(
                "OCR took too long. Upload a clearer, smaller image."
            ) from None
        if result.returncode:
            raise DocumentError(
                "OCR could not read this image. Confirm Tesseract English data is installed and try a clearer scan."
            )
        return result.stdout.decode("utf-8", errors="replace")


def extract_pdf(data, warnings):
    import pdfplumber

    tables, texts = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) > 20:
            raise DocumentError("PDFs are limited to 20 pages. Split this document.")
        scan_pages = 0
        for index, page in enumerate(pdf.pages, 1):
            raw = page.extract_text(layout=True) or ""
            extracted = page.extract_tables()
            if not raw.strip():
                scan_pages += 1
                if scan_pages > 5:
                    raise DocumentError(
                        "OCR is limited to five scanned PDF pages per conversion."
                    )
                if page.width * page.height * (150 / 72) ** 2 > MAX_PIXELS:
                    raise DocumentError(
                        "A PDF page is too large to scan. Resize it first."
                    )
                image = page.to_image(resolution=150).original
                try:
                    raw = ocr_image(image)
                finally:
                    image.close()
                warnings.append(
                    f"Page {index} used OCR. Verify every name, role, location, and number against the original."
                )
            texts.append(raw)
            if extracted:
                for n, rows in enumerate(extracted, 1):
                    found = table(f"Page {index} · table {n}", rows)
                    if found:
                        tables.append(found)
            elif raw.strip():
                found = table(f"Page {index} · text", text_rows(raw))
                if found:
                    tables.append(found)
                warnings.append(
                    f"Page {index} has no detected table grid. Check column boundaries and repeated headers."
                )
            if len(tables) > MAX_TABLES:
                raise DocumentError("More than 20 tables found. Split the document.")
    warnings.append(
        "PDF reading order and merged cells can be ambiguous. Check extracted rows against the original."
    )
    return tables, "\n".join(texts)


def extract_document(name, data):
    if not isinstance(name, str) or not 1 <= len(name) <= 180:
        raise DocumentError("Use a filename of at most 180 characters.")
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise DocumentError(
            "Supported formats: XLSX, DOCX, PDF, PNG, JPG, CSV, TSV, and UTF-8 TXT. Re-save older XLS/DOC files first."
        )
    if not data or len(data) > MAX_UPLOAD:
        raise DocumentError("Choose a nonempty document up to 4 MB.")
    warnings = []
    try:
        if suffix == ".xlsx":
            tables, text = extract_xlsx(data, warnings)
        elif suffix == ".docx":
            tables, text = extract_docx(data, warnings)
        elif suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise DocumentError("The file does not contain a PDF document.")
            tables, text = extract_pdf(data, warnings)
        elif suffix in {".png", ".jpg", ".jpeg"}:
            from PIL import Image, ImageOps

            Image.MAX_IMAGE_PIXELS = MAX_PIXELS
            with Image.open(io.BytesIO(data)) as source:
                if source.format not in {"PNG", "JPEG"}:
                    raise DocumentError("Upload a PNG or JPEG image.")
                if source.width * source.height > MAX_PIXELS:
                    raise DocumentError(
                        "Image exceeds 16 megapixels. Resize it before uploading."
                    )
                image = ImageOps.exif_transpose(source)
                try:
                    text = ocr_image(image)
                finally:
                    image.close()
            tables = [table("Image text (OCR)", text_rows(text))]
            warnings.append(
                "OCR can misread handwriting, names, columns, and digits. Verify every value against the original."
            )
        else:
            text = data.decode("utf-8-sig", errors="strict")
            tables = [table("Text table", text_rows(text))]
        tables = [t for t in tables if t]
        if not tables:
            raise DocumentError(
                "No readable rows were found. Try a clearer document or use the CSV templates."
            )
        if len(tables) > MAX_TABLES or len(text) > MAX_TEXT:
            raise DocumentError(
                "Document exceeds the extraction limit. Split it into smaller files."
            )
        if sum(len(t["rows"]) for t in tables) > MAX_ROWS * 2:
            raise DocumentError("Too many total rows. Split this document.")
        if sum(len(v) for t in tables for r in t["rows"] for v in r) > 500_000:
            raise DocumentError("Extracted cells exceed 500 KB. Split this document.")
        if any(len(t["rows"][0]) == 1 for t in tables):
            warnings.append(
                "Some content has only one detected column. Unstructured prose needs manual editing; missing values are never invented."
            )
        return {
            "name": name,
            "tables": tables,
            "text": text,
            "warnings": list(dict.fromkeys(warnings)),
            "ocr_available": bool(ocr_binary()),
        }
    except DocumentError:
        raise
    except UnicodeDecodeError:
        raise DocumentError(
            "Text files must use UTF-8 encoding. Re-save as UTF-8 and upload again."
        ) from None
    except Exception:
        raise DocumentError(
            "This document could not be read. It may be damaged, password-protected, or use an unsupported layout. Re-save it or use a CSV template."
        ) from None
