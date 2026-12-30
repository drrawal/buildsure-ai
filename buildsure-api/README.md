# BuildSure API

Reads construction PDFs, compares submitted rooftop units (HVAC RTUs) with project requirements using fixed rules, and
records what people decide. It pairs with [`buildsure-ui`](../buildsure-ui).

## Run it locally

Needs Python 3.12. The commands are for PowerShell or Git Bash on Windows; on Linux and macOS use `.venv/bin/python`.

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]" -c requirements-dev.lock
cp .env.example .env
.venv/Scripts/python -m app.cli migrate
.venv/Scripts/python -m app.cli seed-demo      # optional, synthetic projects
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

API reference: <http://127.0.0.1:8000/api/docs>. The background worker runs inside the API unless
`BUILDSURE_RUN_WORKER_IN_API=false`; then start `python -m app.cli worker` separately.

Demo sign-ins are `admin`, `manager`, `engineer`, `reviewer`, `contractor` and `viewer`, each followed by
`@demo.buildsure.example`, with the password `demo-password-2026`. The demo refuses to install in production.

For a real organization: `python -m app.cli create-admin --organization "Name" --email you@company.com --name "Your Name"`.

## How a finding is made

1. **Read.** pdfplumber reads text and tables; scanned pages go through OCR.
2. **Verify.** Each value is read again by PDFium and by OCR of the page image. If the readings differ, the value is
   marked and cannot produce a pass.
3. **Compare.** Versioned rules in `app/rules` convert units, check rating conditions and return `PASS`, `FAIL`,
   `NEEDS_REVIEW` or `NOT_APPLICABLE`. No language model takes part.
4. **Decide.** People accept, reject, correct or defer. The official decision is a separate record.

Corrections, new runs and rule changes add new records and keep the old ones.

## Requirements, takeoff, estimates and coordination

| Part | What it does | What it does not do |
|---|---|---|
| `app/requirements` | Splits a specification into clauses with number, page and source box. People confirm or correct each one | Judge whether a clause is met |
| `app/takeoff` | Finds printed unit tags on floor plans, gives each a lasting number (`ME-VAV-001`), and compares them with the schedule. People accept, reject or add units | Recognize a symbol that has no printed tag, or read scanned sheets |
| `app/takeoff/estimates.py` | Prices accepted counts from your own price list. Money is exact decimal; the Excel export has live formulas | Supply prices or labour rates |
| `app/coordination` | Imports BCF and Navisworks XML clash reports, and IFC models for a read-only parts list | Find clashes, read RVT/DWG/NWD files, or change a model |

IFC files are read in a separate process with a time limit. Every report can be exported as PDF, Excel, Word or CSV.

## Agents

`app/agents` has the supervisor and three specialists (document, HVAC compliance, verification). Each folder has an
`AGENT.md`; the methods they follow are in `app/skills`. The supervisor is a LangGraph graph with fixed steps, so a review
runs the same way every time and needs no language model.

## Optional parts

All are off until they are set in `.env`. Administrators see their state under Settings.

| Setting | What it adds |
|---|---|
| `BUILDSURE_OLLAMA_URL` | A local model words RFI drafts and assistant answers |
| `BUILDSURE_EMBEDDING_MODEL` | Search by meaning, with pgvector on PostgreSQL |
| `BUILDSURE_DEEP_AGENT` | The assistant can combine several read-only tools for one question |
| `BUILDSURE_MCP_ENABLED` | Other AI programs can read records at `/mcp` |
| `BUILDSURE_STORAGE=s3` | Files are kept in MinIO or another S3-compatible server |
| `BUILDSURE_CLAMAV_HOST` | Uploads are scanned for malware before they are stored |
| `BUILDSURE_REDIS_URL` | Workers start new jobs at once instead of within a second |

## Checks

```sh
.venv/Scripts/python -m pytest          # about 90 seconds
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m alembic check   # the models match the migrations
```

After changing an endpoint, run `python -m app.cli openapi ../buildsure-ui/openapi.json`, then `npm run gen:api` in the UI.

## Measuring accuracy and time

- `python -m app.cli evaluate <folder>` scores the reader and rules on labelled packages. See
  [evaluation/README.md](evaluation/README.md).
- The **Pilot results** report shows active review time and compares it with the manual time entered in Settings. Tell
  reviewers that this time is measured.

## Before real use

- **Rules are proposals.** No mechanical expert has approved them. Outside production their findings are marked
  provisional; in production they return only `NEEDS_REVIEW` until an approval is recorded in Settings.
- **Accuracy on real documents is unknown.** All tests use synthetic PDFs made for this project. Measure it on your own
  submittals first.
- Use PostgreSQL (production refuses SQLite), HTTPS, and tested backups of both the database and the file folder.
- Uploads are checked for type, size, encryption and page count. Set `BUILDSURE_CLAMAV_HOST` to scan them with ClamAV as
  well; a file is then refused when the scanner finds something **or does not answer**. Without the setting there is no
  malware scan, and Settings says so. ClamAV's own size limits must be at least the upload limit; see `../clamd.conf`.
- Nothing is deleted automatically when the retention period ends.

Settings are listed in `.env.example`; the reasons for the main choices are in `docs/decisions`.
