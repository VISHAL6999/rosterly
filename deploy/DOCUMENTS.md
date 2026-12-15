# Document conversion

Open **People → Import CSV files → Upload documents** (also available from Locations & shifts).

1. Choose Employees, Location requirements, or Another table (download only).
2. Upload one document, up to 4 MB.
3. Choose the sheet/table and the header row. Match source columns to Rosterly fields. Familiar headings are suggested automatically; confirm them yourself.
4. Review the original and correct the editable CSV. No missing counts or roles are guessed. Confirm that you checked every row.
5. Download CSV, or select **Add to import** for employee/location data. Repeat for other documents if needed; up to eight reviewed CSVs can be staged.
6. Set staffing hours for Location / Required L1 / Required L2 files, then validate and review the usual batch import. Only **Import all files** saves company records. Generate the schedule after importing.

Each sheet/table is converted separately. To import another table from the same document, upload it again and select that table. Converted files remain only in the current tab until imported, cleared, signed out, or reloaded. Download reviewed CSVs if you need to keep them. Downloads neutralize cells beginning with spreadsheet formula characters; direct import validates the reviewed values without that download escaping.

## Supported formats

| Format | Behavior |
|---|---|
| XLSX | Visible worksheets, separate table per sheet. Excel dates/times are rendered as text; time cells use HH:MM. Hidden sheets are skipped with a warning. Formula/error cells are rejected: copy and paste as values in Excel before uploading. Hidden rows/columns within visible sheets are included. |
| DOCX | Main-document Word tables; paragraph text fallback when no tables exist. Merged cells, text boxes, headers/footers and embedded images require manual checking/transcription. |
| PDF | Ruled tables first; text split by delimiters/spacing if no grid is found. Separate tables/pages remain separate. Image-only pages use OCR when installed. |
| PNG / JPG / JPEG | English OCR when Tesseract is installed. |
| CSV / TSV / TXT | UTF-8, with optional BOM. Delimiter detection for comma, tab, semicolon and pipe; spacing fallback. |

Old binary XLS/DOC files, password-protected documents, arbitrary prose, handwriting recognition, and every possible layout are not promised. A table containing only prose is shown as a single column; missing employee/staffing details must be entered manually in a CSV template. Blank or ambiguous values remain for review. Repeated page headers are not silently removed. No generative AI is called and no AI API key is required for this feature.

Location document mapping accepts Location with required-role counts, including the specialized FDS/VO/Runner/Cleaner columns and zone metadata, or explicit Role/Need rows. Legacy location files use Location / Required L1 / Required L2. Employee imports require **name**, **days**, **start**, **end**, and **role** or **skills**. You can download any other extracted table as CSV, but it cannot be imported as roster data without the required schema.

## OCR setup

The Python requirements install the document readers. Tesseract is a separate program. Local launch does not automatically install or change system programs. Rosterly checks PATH first, then an app-local `.ocr/bin/tesseract` environment. The current working folder has an app-local conda-forge installation; that environment is excluded from the source ZIP. On a fresh Mac installation, use `Install-OCR.command` or the commands below.

On macOS, if Homebrew is already installed:

```sh
brew install tesseract
```

On Debian/Ubuntu:

```sh
sudo apt-get update
sudo apt-get install tesseract-ocr tesseract-ocr-eng
```

Confirm `tesseract --version` works in the environment that starts Rosterly. Restart the application after installation. The supplied Dockerfile includes Tesseract and English data; the Docker deployment has not been exercised on this delivery machine. Other languages are not configured in this release.

See the [official Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html). OCR mistakes are possible even on a clear scan. Names and staffing counts must be checked by the manager.

## Processing and limits

- Verified administrators and schedulers only; viewers cannot extract documents. Existing CSRF/origin checks apply.
- Processing runs locally on the application server, without external AI or cloud extraction services. Original uploads and extracted results are not saved to the roster or audit payload. OCR uses a temporary local directory that is cleaned after processing. The browser holds results while reviewing.
- Extractors run in disposable subprocesses, with a 35-second wall timeout and two concurrent conversions per application process. POSIX workers have a CPU limit; Linux workers also have an address-space limit. These are resource limits, not a separate operating-system security sandbox. Deploy the app as the supplied unprivileged container/user.
- Maximum 20 sheets/tables, 20 PDF pages, five OCR PDF pages, 16 megapixels per rendered/image page, 40 columns, 1,001 rows per table (including header), 4,000 characters per cell, 200,000 extracted text characters, and 500,000 extracted cell characters. Office archives have member-count and expanded-size bounds.
- Existing CSV limits and roster quotas still apply at preview/commit. Additive imports do not overwrite existing employees or shifts. Approved history remains preserved.

## Verification in this release

Synthetic XLSX/DOCX/PDF fixtures, text, malformed files, hostile XML, expansion bounds, formula rejection, auth/CSRF, timeout recovery and extraction → normal import are tested. Frontend checks exercise mapping → editable CSV → reviewed staging → preview → commit.

The real browser completed Excel document conversion, location and employee imports, schedule generation and approval. Real Tesseract 5.5.5 OCR tests read a PNG and an image-only PDF with names/counts preserved, including the authenticated worker API. The sample documents are deliberately clear; handwriting and arbitrary layouts are not promised. No browser scan upload was performed; scan handling was verified through the real extraction API and engine. Docker execution remains unverified on a deployment host. See LOCAL-PILOT.md.
