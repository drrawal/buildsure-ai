# Development progress

Last updated 30 December 2026.

## Done and tested

| Area | Tested by |
|---|---|
| Sign-in, two-step verification, password reset, organizations, roles | API tests; browser tests for sign-in and roles |
| Projects, members, dashboard, activity, notifications | API tests; page checks |
| Upload, validation, processing, revisions, page selection, permanent deletion | API tests; browser test for upload |
| Reading PDFs: text, tables, scans, rotated, cropped and very large pages | API tests on synthetic PDFs |
| Document viewer with evidence highlights | Unit tests; browser tests |
| Compliance rules, equipment matching, corrections, decisions, official outcome | API tests; browser tests |
| RFIs, revision comparison, review queue, search, assistant, reports | API tests; browser tests for the main paths |
| Team, permissions, rule versions and approvals, settings, audit log, profile | API tests; browser tests for team and rules |
| Review workspace: required and submitted pages together, progress, overview of all units, shortcuts, one question per unmatched unit | Unit tests; browser tests |
| Upload page: several files with a state for each, retry, new revision and duplicate checks, review started when the files are ready, list of what needs attention | Unit test; browser tests |
| Submittal steps from draft to approved, sent back and resubmitted as a new revision; RFI steps and answers | API tests; browser tests |
| Start a review: upload, create and send in one step | Unit tests; browser test |
| Pilot report: active review time, share sent to review, corrections | API tests on synthetic data |
| Accuracy scoring against labelled packages (`python -m app.cli evaluate`) | API test on one synthetic package |
| Drawing comparison: both revisions side by side or overlaid, changes in text and lines, a decision for each change | API tests; browser test |
| Drawing markup: shapes and notes on a sheet, must resolve or advisory, replies, RFI from a mark | API tests; browser test |
| Four review agents with written skills, run as a fixed LangGraph graph | API tests |
| Read-only MCP server with personal tokens | API tests; browser test; read once with the official MCP client over HTTP |
| Files on an S3 server, Redis wake-up, search by meaning, Deep Agent in the assistant | API tests against stand-ins (moto, fakeredis, a scripted model) only |
| Requirements list: specification clauses with page and source, confirmed or corrected by a person | API tests; browser page checks; one public 87-page specification (296 clauses) |
| Takeoff: tagged equipment counted on floor plans, compared with the schedule, accepted or rejected, marked-up PDF | API tests; browser test; one real 33-page drawing set |
| Price list and estimates: exact money, approval lock, Excel with formulas | API and unit tests; browser test; one export recalculated in Microsoft Excel with the same totals |
| Coordination: BCF and Navisworks XML clash import, RFI from an issue, IFC parts list | API tests and browser test, on files made for this project only |
| Word export for every report and RFI, similar answered RFIs | API tests |
| Malware scanning with ClamAV | API tests against a stand-in that speaks its protocol, not a real scanner |
| Light and dark themes, tablet and phone layouts, keyboard use | Browser tests on every page |

Every screen reads its data again by itself (5 s, 15 s for large answers; hidden tabs wait), keeps it when a refresh fails, and search suggestions come from the submittals.

Results: 415 API tests, 41 UI unit tests and 48 browser tests pass. Lint, type check and production build are clean.

## Not tested

- **Accuracy on submittals the reader was not adjusted to.** Two real returned submittals (six fan coils, two air
  handlers) were measured on 29 December 2026 against 107 values written down from the pages by the developer, not by a
  mechanical expert. The first run read 52 correctly (49%), left 48 wrong or missing without a warning, and marked 6
  wrong values as verified. After general fixes on the same files: 85 correct (79%), 12 without a warning, and no wrong
  value marked as verified. The target is 90% correct and 3% without a warning. New files are needed for a fair result.
- The Docker installation (`docker compose config` accepts the file; it was never started), a real ClamAV, real MinIO and Redis servers, a live Ollama model, and email delivery.
- The full API test suite on PostgreSQL. Migrations up and down, demo data, search by meaning (pgvector) and the
  requirement, takeoff, estimate and coordination endpoints were run on a real PostgreSQL.
- BCF, Navisworks and IFC files from a real project. Takeoff accuracy on more than one real drawing set.
- Several workers or many people at the same time.
- Screen readers. Automated accessibility checks find only part of the problems.

## Known limits, found with real project files

- Stacked schedules (title row, two header rows, "NO." column) are read for airflow, sensible and total cooling, and
  heating. Water flow, coil airflow and latent capacity are ignored. A cell with two numbers goes to a person.
- Product data is linked to a unit when a line says "Tag: FCU-1-01" or the page title names one unit. A page that names
  several units, or none, is not linked.
- A design schedule copied into a submittal is never used as submitted data.
- Without chosen unit tags, only unit types present in the submittal are checked. One finding lists the units left out.
- Tables are not read on drawing pages with more than 60,000 shapes. The document says which pages.
- Comparing two dense real sheets takes about 30 seconds the first time. The page says so while it waits.
- A product page that names only a model, not a unit, is not linked to a unit. Vertical text in tables and entering air
  temperatures split over two lines are not read. A revision mark beside a value can be read first; the value is flagged.
- Values read from a picture inside a page are always flagged for a person.
- Electrical requirements are often on other drawings. Without those drawings, voltage is not compared.
- The rules were written for packaged rooftop units, not for air handlers or fan coils.

- Takeoff finds printed tags only. A unit drawn without a tag, and scanned sheets, must be counted by a person.
- The Word export of 2,000 counts takes about 8 seconds; the parts list of 20,000 parts takes about 4.

## Needed before a pilot

1. Collect more real, permitted submittals, let an expert write the correct answers, and measure again.
2. Have a mechanical expert review each rule and record the approval in Settings.
3. Run the Docker installation with PostgreSQL behind HTTPS, and test restoring a backup.
4. Switch on ClamAV and test it with a real scanner.

## Later

- Automatic deletion after the retention period, once its rules are agreed.
- Word, Excel and image files as sources; other equipment types; recognizing symbols that have no printed tag.
- Usage metering, closeout checklist, and longer-term research features.
- Single sign-on, and connections to systems such as Procore.
- A gateway for cloud models, only with written customer approval.
