"""Real document fixtures, bounded extraction, authorization, and reviewed CSV imports."""

import base64
import io
import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from rosterly.documents import extract_document, DocumentError, MAX_UPLOAD, ocr_binary
import test_application as helpers


def workbook(formula=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Staffing"
    sheet.append(["Location", "Required L1", "Required L2"])
    sheet.append(["Central Depot", "=1+1" if formula else 4, 2])
    sheet.append(["Riverside Depot", 3, 1])
    stream = io.BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


def word_document(xml=None):
    if xml is None:
        rows = [["Location", "Required L1", "Required L2"], ["Central Depot", "4", "2"]]
        body = (
            "<w:tbl>"
            + "".join(
                "<w:tr>"
                + "".join(
                    f"<w:tc><w:p><w:r><w:t>{v}</w:t></w:r></w:p></w:tc>" for v in row
                )
                + "</w:tr>"
                for row in rows
            )
            + "</w:tbl>"
        )
        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + body
            + "</w:body></w:document>"
        )
    stream = io.BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return stream.getvalue()


def pdf_document():
    # Minimal PDF with a real ruled table; no test-only runtime dependency.
    commands = ["0.5 w"]
    for x in [40, 240, 350, 460]:
        commands.append(f"{x} 650 m {x} 730 l S")
    for y in [650, 690, 730]:
        commands.append(f"40 {y} m 460 {y} l S")
    for x, y, text in [
        (48, 707, "Location"),
        (248, 707, "Required L1"),
        (358, 707, "Required L2"),
        (48, 667, "Central Depot"),
        (248, 667, "4"),
        (358, 667, "2"),
    ]:
        commands.append(f"BT /F1 12 Tf {x} {y} Td ({text}) Tj ET")
    content = "\n".join(commands).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length "
        + str(len(content)).encode()
        + b" >>\nstream\n"
        + content
        + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return bytes(data)


def scan_document(pdf=False):
    image = Image.new("RGB", (1800, 650), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=44)
    for y, row in [
        (60, ["Location", "Required L1", "Required L2"]),
        (200, ["Central Depot", "4", "2"]),
        (340, ["Riverside Depot", "3", "1"]),
    ]:
        for x, value in zip([70, 850, 1350], row):
            draw.text((x, y), value, fill="black", font=font)
    stream = io.BytesIO()
    image.save(
        stream, format="PDF" if pdf else "PNG", **({"resolution": 150} if pdf else {})
    )
    image.close()
    return stream.getvalue()


@unittest.skipUnless(
    ocr_binary(), "Install Tesseract to run real OCR integration tests."
)
class OCRIntegrationTests(unittest.TestCase):
    def test_actual_png_ocr_preserves_staffing_counts(self):
        result = extract_document("scan.png", scan_document())
        self.assertEqual(
            result["tables"][0]["rows"][1:],
            [["Central Depot", "4", "2"], ["Riverside Depot", "3", "1"]],
        )
        self.assertTrue(result["ocr_available"])

    def test_actual_image_only_pdf_uses_ocr(self):
        result = extract_document("scan.pdf", scan_document(pdf=True))
        self.assertEqual(
            result["tables"][0]["rows"][1:],
            [["Central Depot", "4", "2"], ["Riverside Depot", "3", "1"]],
        )
        self.assertTrue(any("used OCR" in warning for warning in result["warnings"]))


class ExtractionTests(unittest.TestCase):
    def test_excel_real_workbook_and_multiple_sheets(self):
        result = extract_document("needs.xlsx", workbook())
        self.assertEqual(result["tables"][0]["rows"][1], ["Central Depot", "4", "2"])
        book = Workbook()
        book.active.append(["Name", "Role"])
        book.active.append(["Nina", "L1"])
        book.create_sheet("Second").append(["Location", "L1"])
        book.create_sheet("Hidden").sheet_state = "hidden"
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        result = extract_document("people.xlsx", stream.getvalue())
        self.assertEqual(len(result["tables"]), 2)
        self.assertTrue(any("Hidden" in w for w in result["warnings"]))

    def test_excel_formulas_are_not_executed_or_silently_blank(self):
        with self.assertRaisesRegex(DocumentError, "paste as values"):
            extract_document("needs.xlsx", workbook(True))

    def test_word_table(self):
        result = extract_document("needs.docx", word_document())
        self.assertEqual(
            result["tables"][0]["rows"],
            [["Location", "Required L1", "Required L2"], ["Central Depot", "4", "2"]],
        )

    def test_pdf_table(self):
        result = extract_document("needs.pdf", pdf_document())
        self.assertEqual(result["tables"][0]["rows"][1], ["Central Depot", "4", "2"])

    def test_utf8_delimiters_quoted_cells_and_unstructured_text(self):
        result = extract_document(
            "needs.tsv", "Location\tRequired L1\tRequired L2\nCafé Depot\t4\t2".encode()
        )
        self.assertEqual(result["tables"][0]["rows"][1], ["Café Depot", "4", "2"])
        result = extract_document("people.csv", b'Name,Role\r\n"Smith, Nina",L1\r\n')
        self.assertEqual(result["tables"][0]["rows"][1][0], "Smith, Nina")
        result = extract_document("notes.txt", b"Employees are available tomorrow.")
        self.assertEqual(
            result["tables"][0]["rows"], [["Employees are available tomorrow."]]
        )
        self.assertTrue(any("one detected column" in w for w in result["warnings"]))

    def test_bad_oversized_empty_and_unsupported_files(self):
        for name, data in [
            ("bad.exe", b"x"),
            ("bad.xlsx", b"not a zip"),
            ("bad.docx", b"x"),
            ("bad.pdf", b"x"),
            ("bad.png", b"x"),
            ("bad.txt", b"\xff"),
            ("empty.txt", b""),
            ("large.txt", b"x" * (MAX_UPLOAD + 1)),
        ]:
            with self.subTest(name=name), self.assertRaises(DocumentError):
                extract_document(name, data)

    def test_office_xml_entities_and_expansion_limits(self):
        xml = '<!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>'
        with self.assertRaises(DocumentError):
            extract_document("attack.docx", word_document(xml))
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive:
            for n in range(1001):
                archive.writestr(str(n), "")
        with self.assertRaisesRegex(DocumentError, "expands"):
            extract_document("attack.xlsx", stream.getvalue())

    def test_image_ocr_clear_missing_engine_and_mocked_reader(self):
        stream = io.BytesIO()
        Image.new("RGB", (300, 100), "white").save(stream, format="PNG")
        with patch("rosterly.documents.ocr_binary", return_value=None):
            with self.assertRaisesRegex(DocumentError, "OCR is not installed"):
                extract_document("scan.png", stream.getvalue())
        with patch(
            "rosterly.documents.ocr_binary", return_value="/usr/bin/tesseract"
        ), patch(
            "rosterly.documents.subprocess.run",
            return_value=SimpleNamespace(
                returncode=0,
                stdout=b"Location  Required L1  Required L2\nCentral  4  2\n",
            ),
        ):
            result = extract_document("scan.png", stream.getvalue())
            self.assertEqual(result["tables"][0]["rows"][1], ["Central", "4", "2"])
            self.assertTrue(any("OCR" in w for w in result["warnings"]))

    def test_column_row_and_cell_limits(self):
        for content in [",".join(["col"] * 41), "\n".join(["row"] * 1002), "x" * 4001]:
            with self.assertRaises(DocumentError):
                extract_document("large.txt", content.encode())


class DocumentAPITests(unittest.TestCase):
    setUp = helpers.ApplicationTests.setUp
    tearDown = helpers.ApplicationTests.tearDown
    post = helpers.ApplicationTests.post
    get = helpers.ApplicationTests.get
    login = helpers.ApplicationTests.login

    def upload(self, data=None, name="needs.xlsx", client=None, token=None):
        return self.post(
            client or self.a,
            "/api/documents/extract",
            {
                "name": name,
                "content": base64.b64encode(
                    data if data is not None else workbook()
                ).decode(),
            },
            token if token is not None else self.csrf_a,
        )

    def test_disposable_worker_extracts_without_changing_either_company(self):
        before_a = self.get(self.a, "/api/workspace").json
        before_b = self.get(self.b, "/api/workspace").json
        r = self.upload()
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(r.json["tables"][0]["rows"][1], ["Central Depot", "4", "2"])
        self.assertEqual(self.get(self.a, "/api/workspace").json, before_a)
        self.assertEqual(self.get(self.b, "/api/workspace").json, before_b)
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        from pathlib import Path

        self.assertFalse(list(Path(self.temp.name).rglob("*.xlsx")))

    @unittest.skipUnless(
        ocr_binary(), "Install Tesseract to run real OCR integration tests."
    )
    def test_disposable_worker_reads_real_scan(self):
        result = self.upload(scan_document(), "scan.png")
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(
            result.json["tables"][0]["rows"][1], ["Central Depot", "4", "2"]
        )

    def test_extracted_locations_pass_normal_preview_and_import(self):
        import csv

        extracted = self.upload().json
        stream = io.StringIO()
        csv.writer(stream).writerows(extracted["tables"][0]["rows"])
        files = [
            dict(
                name="converted.csv",
                kind="locations",
                content=stream.getvalue(),
                staffing_start="09:00",
                staffing_end="17:00",
            )
        ]
        version = self.get(self.a, "/api/workspace").json["version"]
        p = self.post(
            self.a,
            "/api/import/preview",
            dict(version=version, files=files),
            self.csrf_a,
        )
        self.assertEqual(p.status_code, 200, p.json)
        self.assertEqual(sum(s["need"] for s in p.json["summary"]["shifts"]), 10)
        r = self.post(
            self.a,
            "/api/action",
            dict(
                version=version,
                action="import_batch",
                data=dict(
                    files=files,
                    preview_version=version,
                    fingerprint=p.json["fingerprint"],
                ),
            ),
            self.csrf_a,
        )
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(len(r.json["shifts"]), 4)
        self.assertEqual(self.get(self.b, "/api/workspace").json["locations"], [])

    def test_auth_roles_and_csrf(self):
        self.assertEqual(self.upload(client=self.app.test_client()).status_code, 401)
        self.assertEqual(self.upload(token="wrong").status_code, 403)
        self.auth.create_user(
            "Viewer",
            "viewer@example.test",
            helpers.PASSWORD,
            "viewer",
            company_id=self.company_a,
        )
        viewer = self.app.test_client()
        token = self.login(viewer, "viewer@example.test")
        self.assertEqual(self.upload(client=viewer, token=token).status_code, 403)
        self.auth.create_user(
            "Planner",
            "planner@example.test",
            helpers.PASSWORD,
            "scheduler",
            company_id=self.company_a,
        )
        planner = self.app.test_client()
        token = self.login(planner, "planner@example.test")
        self.assertEqual(
            self.upload(
                b"Location,L1\nCentral,4", "needs.csv", planner, token
            ).status_code,
            200,
        )

    def test_bad_uploads_and_timeouts_return_actionable_errors(self):
        for payload in [
            dict(name="needs.txt", content="%%%"),
            dict(name="needs.exe", content="eA=="),
            dict(name="needs.txt", content=""),
            dict(name="needs.txt", content=4),
        ]:
            self.assertEqual(
                self.post(
                    self.a, "/api/documents/extract", payload, self.csrf_a
                ).status_code,
                400,
            )
        self.assertEqual(self.upload(b"bad", "needs.pdf").status_code, 422)
        with patch(
            "rosterly.application.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 35),
        ):
            r = self.upload()
            self.assertEqual(r.status_code, 422)
            self.assertIn("timed out", r.json["error"])
        # Timeout releases the conversion slot; another valid request succeeds.
        self.assertEqual(
            self.upload(b"Name,Role\nNina,L1", "people.csv").status_code, 200
        )
