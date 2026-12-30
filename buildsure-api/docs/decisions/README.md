# Decisions

The two source documents disagree in places. Product scope and screens follow the master development prompt.
Engineering choices follow blueprint v2, which is the later and more specific document.

| Topic | Decision | Why |
|---|---|---|
| Result statuses | `PASS`, `FAIL`, `NEEDS_REVIEW`, `NOT_APPLICABLE`. No `PARTIAL` | Blueprint v2 removed it. "Partly compliant" hides which part failed; one finding covers one property. |
| Workflow | Four agents in a fixed LangGraph graph: read, check, save, review | The steps never vary, and each one can be tested. No model chooses them. |
| Role of the language model | Optional: wording of RFI drafts and assistant answers, checked against the sources | It never extracts a value, decides a finding or approves anything. |
| Deep Agents | Only in the assistant, off by default, with read-only tools | Questions vary, reviews must not. An answer is refused if it used no tool, contains a number the tools did not return, or states a verdict. |
| MCP | Read-only tools, off by default, with personal tokens that expire | Other programs see exactly what the token's owner may see, and can change nothing. |
| Verification | A second reading by another method, including the page image | A model's confidence says nothing reliable about correctness. |
| Rule approval | Each rule version needs a recorded expert approval | Without one, production returns `NEEDS_REVIEW`. |
| PDF libraries | pdfplumber and pypdfium2 | PyMuPDF's AGPL licence is a problem for a commercial product. |
| OCR | RapidOCR, which runs PaddleOCR models on ONNX | The same models, no PaddlePaddle install, works on a CPU. |
| Files and jobs | Files in a local folder or an S3 server such as MinIO. Jobs in the database, with Redis only to wake workers | A job is saved together with the record it belongs to, so none is lost if Redis stops. This is also why Celery is not used. |
| Database | SQLite for development only, PostgreSQL in production | No local server is needed to start; production refuses SQLite. |
| Sign-in | Server sessions in an `HttpOnly` cookie, with an Origin check | Tokens in browser storage can be read by injected scripts. |
| `POST /compliance/evaluate` | `POST`, although the prompt lists `GET` | It writes findings; a `GET` could be repeated by a browser or proxy. |
| Search | Text search, plus optional search by meaning with pgvector | Text search finds model numbers and tags exactly. Meaning adds pages that use other words. |
| Demo data | A marked demo organization, processed by the real pipeline | The UI has no mock mode, so a failed request can never show sample data. |
| Scope of compliance rules | HVAC rooftop units, PDF only | Blueprint v2 limits the pilot to one equipment type. |
| First-release scope | Requirements, takeoff, estimates, coordination imports and Word export | Single sign-on, connectors to other systems and research features come at a later stage. |
| Counting equipment | Printed unit tags, not a trained picture model | There are no labelled symbols to train or test a model with. A tag can be traced and compared with the schedule. |
| Count numbers | Never reused, also after a rejection | A marked-up drawing or an estimate must keep pointing at the same unit. |
| Estimates | Only accepted counts are priced; approved estimates are locked | An unchecked count must not turn into money. |
| BIM | Issue import (BCF, Navisworks XML) and IFC, read-only | These are open formats. RVT, DWG and NWD need licensed Autodesk software. |
| IFC library | ifcopenshell, unmodified, in a separate process | LGPL-3.0. Have the licence reviewed before distributing the product. |
| Malware scan | ClamAV; a file is refused when the scanner does not answer | A scanner that is down must not let files through unseen. |
| Week-4 gate | Not applied; the full build was requested directly | The accuracy measurement it asked for is still needed before real use. |
| Drawing comparison | Text and line differences computed with fixed code | It shows what changed and never judges whether a change is acceptable. |

Left out on purpose: Celery, Docling and any cloud model.
