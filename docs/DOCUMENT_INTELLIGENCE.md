# Agricultural Document Intelligence

The private Document Intelligence Center is available at `/document-intelligence`
after sign-in. It uses the existing private storage, organization permissions,
PostgreSQL and ASK worker. Uploaded documents are private to their owner in their
organization. A document is an unverified submission and approval records a
human review of extracted values. It does not authenticate the original.

## Local setup

From PowerShell in the repository root:

```powershell
Set-Location 'D:\AGO AI\Aggro-AI'
.\scripts\start_local.ps1
```

The preview uses the local PostgreSQL instance, applies migrations and starts
the API, web app and ASK worker. Open
[Document Intelligence](http://127.0.0.1:3001/document-intelligence).
If an older preview is already running, stop only the AGROVERSE preview
processes and rerun the command. The migration is
`a8d2f4c6e901`; use the existing local database setup and credentials.
Do not point local scripts at production.

Digital PDFs, UTF-8 TXT/CSV, DOCX and XLSX use local parsers. PNG, JPEG and
WebP images and scanned PDF pages require the local `tesseract` executable
on PATH. Scanned PDFs also require `pdftoppm` on PATH. Install the appropriate
OCR language data for the documents you process. English is the default.
Set `AGROVERSE_DOCUMENT_OCR_LANGUAGES` before starting the worker to use
installed language codes, for example `eng+hin`. Verify with
`tesseract --version` and `pdftoppm -v` before starting the worker.
Without these tools scanned pages are flagged or processing fails with a
local setup message. No external OCR is invoked.

## Processing and review

The API accepts the existing validated upload formats, subject to the smaller
of the configured upload cap and 20 MB. Extraction runs in a timed subprocess
from the durable database queue. The worker uses leases, recovers expired
leases, and limits processing to three attempts. PDFs are limited to 80 pages,
with OCR attempted on up to 20 pages. Extraction is bounded to 2 million
characters and 120 seconds per job. OCR word coordinates are retained when
available. PDF page navigation and extracted-text highlighting are available
in the review screen. DOCX sections and spreadsheet/CSV locations are logical
locations rather than physical page numbers.

Field extraction is deterministic and recognizes explicit English labels such
as `Invoice number:`, `Seller:`, `Quantity:`, `Unit price:`, `Currency:`
and `Invoice total:`. Optional rows use
`Item: commodity | quantity | unit | unit_price | currency | total`.
Unrecognized layouts require manual entry. The original file and extracted
values remain available during review. Corrections are versioned; stale saves
are rejected. Invoice required fields, numeric values and arithmetic are
checked before approval. Comparisons use recorded values without converting
units or currencies. Differences require human investigation.

Approved documents can be linked to an authorized RFQ, quotation, order,
shipment, supplier profile or research report. Linking stores a private
reviewed snapshot and leaves existing trade fields unchanged. It does not
publish, authenticate or overwrite records. Repeated links are rejected.
The review screen can index extracted passages for ASK and open an ASK draft.
Indexing uses keyword search by default. Semantic indexing is limited to a
configured loopback Ollama embedding service with compatible vectors.
Documents and their indexes are removed when the original is deleted.
The user must separately authorize any cloud processing in ASK.

## API surface

All routes are under `/api/v1/document-intelligence` and require authentication.
Read/write permissions and owner/organization checks apply.

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/` | Filter/page documents or upload and queue |
| GET | `/{id}`, `/{id}/original` | Review details and private original |
| PUT | `/{id}/review` | Save corrections, approve or reject with version |
| POST | `/{id}/retry`, `/{id}/ask` | Retry failed extraction or index for ASK |
| GET | `/compare/{left}/{right}` | Compare recorded fields and line items |
| GET | `/targets/{kind}`, `/{id}/links` | Authorized link targets and existing links |
| POST | `/{id}/link` | Preview or confirm a private snapshot link |
| GET | `/{id}/export?format=csv\|json\|pdf` | Authorized review export |
| DELETE | `/{id}?confirm=true` | Delete original, indexes and links |

## Verification

Run the isolated PostgreSQL integration suite from `backend`:

```powershell
.\.venv\Scripts\python.exe -m scripts.test_document_intelligence_local
.\.venv\Scripts\python.exe -m ruff check app/models/document_intelligence.py app/services/document_intelligence.py app/services/document_intelligence_extract.py app/api/v1/document_intelligence.py tests/test_document_intelligence.py
```

The test helper refuses non-loopback databases and requires port 5439. It
creates and removes a uniquely named test database and uses temporary local
file storage. OCR integration is skipped when Tesseract is unavailable.
Synthetic tests exercise extraction, comparisons, review, exports, deletion,
ASK indexing and cross-organization denial. Real OCR language accuracy,
complex invoice layouts, document authenticity, cloud inference and production
storage require separate verification.

Local verification included an isolated PostgreSQL migration and test run,
targeted Ruff checks, frontend ESLint, TypeScript, auth tests and a Next.js
production build. Headless Edge checked the library and review layouts at
375, 390, 768 and 1440 pixels with synthetic API responses. No horizontal
overflow was observed. The scanned-PDF test uses the local renderer and a
mock OCR response. Actual Tesseract OCR was skipped because it was unavailable
on the test machine.
