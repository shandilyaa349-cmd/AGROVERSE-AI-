# Research Report Builder

## Local use

Run the local PostgreSQL instance and apply the new migration from the backend directory before starting the app. Confirm the configured database is the documented loopback development instance first.

```powershell
Set-Location 'D:\AGO AI\Aggro-AI\backend'
.\.venv\Scripts\alembic.exe upgrade head
Set-Location ..
.\scripts\start_local.ps1
```

Open [Research Reports](http://127.0.0.1:3001/research-reports). Create a blank draft or import an authorized completed ASK job, saved market report, approved supplier listings, or shipment record. To generate AI content, start research in ASK, select an approved model and privacy settings, then choose **Build editable report** on the completed answer. The builder imports recorded output and never calls a provider itself. Provider availability and paid usage remain governed by ASK.

Edit Markdown sections, reorder them, add a pipe-delimited table, and use print preview to review the report. Save section headings as a reusable private template, or explicitly share the template with the organization. Draft changes autosave after a pause. Conflicting saves return HTTP 409; copy local edits before reloading. Finalization requires an explicit evidence-review confirmation and rejects unknown citation numbers. Reopen a finalized version to edit it. Restore creates a new draft version and keeps history.

## Architecture and permissions

- `research_reports` holds the current document, source snapshot, owner and explicit member grants. `research_report_versions` holds immutable application-level snapshots with actor and timestamp. `research_report_templates` holds reusable section headings. All three tables use organization RLS.
- Reports are private to their creator initially. Owners with sharing permission can grant viewer or editor access to a workspace member and revoke it. Editors also need research execution permission. Reports with private source records cannot be shared, including when those records appear only in history.
- Private document sources are checked against current document visibility and document permissions on access. Removing a source document makes its report unavailable. Shipment sources require order access. Exports and changes record audit events without report content.
- Imported market statistics and prices are filtered for current redistribution permissions and revision where applicable. Imported supplier details are listing declarations. Check verification and availability before relying on them.
- Text is rendered as React text and escaped PDF paragraphs. Exports never fetch images or URLs. Unknown citations and older retrieval dates are flagged. The checks establish reference integrity, and semantic support still requires human review.

## API

All routes are under `/api/v1/research-reports` and require an authenticated workspace member.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/templates` | Available section templates |
| POST | `/{id}/template` | Save section headings as a reusable template |
| GET | `/members` | Eligible workspace members for sharing |
| GET | `/sources?kind=ask\|market\|suppliers\|shipment&q=&offset=0` | Authorized source picker |
| GET | `?q=&commodity=&country=&status=&since=&until=&offset=&limit=` | Filtered report library |
| POST | empty path | Create draft with optional source IDs |
| GET / PUT | `/{id}` | Read or save with the current version |
| GET | `/{id}/versions` | Historical snapshots |
| POST | `/{id}/versions/{version}/restore` | Restore with current version in the request |
| POST | `/{id}/sharing` | Confirm a member grant or revocation |
| GET | `/{id}/export?format=pdf\|csv\|md` | Authorized download |

PDFs include branding, page numbers, source references and printable tables. Wide tables become labeled records. CSV exports Markdown tables with spreadsheet formula escaping. Markdown preserves report text and source URLs. DOCX and embedded images are not supported. Source links are never fetched during export.

## Local verification

From `backend`, run `.\.venv\Scripts\python.exe -m scripts.test_research_reports_local`. This creates and removes a uniquely named scratch database only on the documented loopback PostgreSQL port 5439, runs Alembic upgrades and synthetic tests, and requires local database creation privileges. It refuses non-development environments and non-loopback database URLs. Run frontend lint, TypeScript, auth tests and build from `frontend` using the repository commands.

The builder has no independent model inference, automated semantic citation verifier, DOCX export, or chart editor. Browser and assistive-technology checks remain necessary after applying the migration locally. Staging and live provider verification require separate authorization.
