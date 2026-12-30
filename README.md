<div align="center">

<img src="buildsure-ui/public/favicon.svg" width="72" alt="">

# BuildSure AI

**Check HVAC submittals against your project requirements, and see the exact place in the document behind every result.**

<img alt="Python 3.12" src="https://img.shields.io/badge/Python_3.12-3776AB?style=flat-square&logo=python&logoColor=white"> <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white"> <img alt="React 19" src="https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react&logoColor=white"> <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white"> <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white"> <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langchain&logoColor=white"> <img alt="Playwright tested" src="https://img.shields.io/badge/Playwright_tested-2EAD33?style=flat-square&logo=playwright&logoColor=white">

[About](#about-this-project) ·
[What it does](#what-it-does) ·
[Start the app](#start-the-app) ·
[First review](#your-first-review) ·
[Screens](#screens) ·
[Architecture](#architecture) ·
[Limits](#know-the-limits) ·
[Problems](#if-something-goes-wrong)

<img src="docs/images/login-dark.webp" alt="The BuildSure AI sign-in page">

<img src="docs/images/dashboard.webp" alt="The BuildSure AI dashboard">

</div>

## About this project

BuildSure AI is a web application for mechanical (HVAC) contractors, engineers and project managers.

**The problem.** Before HVAC equipment is ordered, someone must check that the product a supplier offers matches what the project
asks for. The requirements are spread over drawings, schedules and specifications, and the answers are inside long product PDFs.
Checking them by hand is slow, and one missed value can mean the wrong unit arrives on site.

**What BuildSure AI does.** You upload the equipment schedule and the manufacturer's product data. It reads both, compares them unit
by unit, and shows what matches, what does not, and what needs a closer look. Every value links to the exact place on the page
it came from. The same project also holds your RFIs, drawing revisions, equipment counts, cost estimates and coordination issues.

**Who decides.** You do. The software proposes findings, and a person accepts or rejects them and approves the submittal.

**Who it is for**

| Person | Uses it to |
|---|---|
| Engineer or reviewer | Check submittals and decide on each finding |
| Project manager | See what is late, who is next, and what is holding up an order |
| Estimator | Count equipment on drawings and price it |
| Contractor | Send submittals and ask questions |
| Coordinator | Follow clashes from the building model until they are settled |

> [!IMPORTANT]
> **Trial version.** Use it for supervised trials, not as the only check. No mechanical expert has approved its rules yet,
> and it can misread a value. Check every result against the document before you rely on it.

## What it does

| Task | What you get |
|---|---|
| **Review a submittal** | Required and submitted values side by side, each linked to its page |
| **Ask a question (RFI)** | A tracked question, from draft to official answer, with Word export |
| **Compare drawing revisions** | Both versions side by side or overlaid, with a list of changes |
| **Mark up drawings** | Shapes and notes on a sheet, which must be resolved or are only advice |
| **List requirements** | Every specification clause with its page, for you to confirm |
| **Count equipment (takeoff)** | Units found on floor plans and compared with the schedule |
| **Estimate cost** | Your counts multiplied by your own prices, exported to Excel with formulas |
| **Track clashes** | Issues imported from BCF or Navisworks, which you can turn into RFIs |
| **Report** | PDF, Excel, Word or CSV |

**Three ideas behind it**

- **Every value has a source.** Click a value to see it highlighted on the page it came from.
- **Fixed rules, not a language model, compare the values.** The same documents always give the same findings.
- **Doubt goes to a person.** Each value is read twice. If the readings differ, it cannot pass on its own.

## Start the app

**Already installed by someone else?** Open the address they gave you, sign in, and go to
[Your first review](#your-first-review).

**Installing it on your own computer (Windows)?** You need [Python 3.12](https://www.python.org/downloads/) and
[Node.js 22.12 or newer](https://nodejs.org/). Open a terminal in this folder.

**1. Install (first time only)**

```powershell
cd buildsure-api
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]" -c requirements-dev.lock
copy .env.example .env
.venv\Scripts\python -m app.cli migrate
.venv\Scripts\python -m app.cli seed-demo
cd ..\buildsure-ui
npm ci
cd ..
```

`seed-demo` adds sample projects to practise with.

**2. Start (every time)**

Use two terminals, both opened in this folder. Keep them open while you work.

| Terminal 1: the server | Terminal 2: the website |
|---|---|
| `cd buildsure-api` | `cd buildsure-ui` |
| `.venv\Scripts\python -m uvicorn app.main:app --port 8000` | `npm run dev` |

**3. Open <http://localhost:5173>** and sign in:

- Click **Try Demo Project**, which needs no password, or
- enter the email `admin@demo.buildsure.example` and the password `demo-password-2026`.

After you sign in, the dashboard opens. The menu on the left leads to everything else.

![The dashboard after signing in](docs/images/dashboard-dark.webp)

The sun and moon switch at the top right of the sign-in page changes between light and dark.

To stop the app, press **Ctrl + C** in both terminals. Your data is kept.

<details>
<summary>Use it for your own company instead of the demo</summary>

Run this in `buildsure-api`, with your own details. It asks for a password and creates your administrator account.

```powershell
.venv\Scripts\python -m app.cli create-admin --organization "Your Company" --email you@company.com --name "Your Name"
```

Sign in, then add colleagues under **Team Members**. The demo accounts share a public password, so never put real project
files in the demo organization on a server that other people can reach.

</details>

## Your first review

You need two PDFs: an **equipment schedule or drawing** that states the requirements, and the **product data** from the
manufacturer. A specification is optional, but it helps.

1. On the **Dashboard**, click **Start a New Review**.
2. Choose a project, or click **New project**.
3. Drop your PDFs on the page. **Check the type shown beside each file**, because the checks depend on it.
4. Enter a submittal number and a title, then click **Start review**.
5. Wait while the documents are read. The findings open by themselves when they are ready.
6. Open each finding, compare the two highlighted values, and decide.
7. When you are done, click **Official decision** to approve the submittal, approve it as noted, or send it back.

![The start page for a new review](docs/images/start-review.webp)

### What is checked

Equipment tag, airflow, static pressure, cooling and heating capacity, efficiency, voltage, phase, frequency, MCA, MOCP, weight,
dimensions, refrigerant, and required documents.

### What the results mean

| Result | Meaning | What to do |
|---|---|---|
| **Pass** | The submitted value meets the requirement | Spot-check it |
| **Fail** | The submitted value does not meet the requirement | Check both sources, then accept or reject the finding |
| **Needs review** | A value is missing, unclear, or could not be confirmed | Read the document and decide yourself |
| **Not applicable** | The check does not apply to this unit | Usually nothing |

### Your decision on a finding

| Button | Key | Meaning |
|---|---|---|
| **Accept** | `A` | You agree with the finding. This does **not** approve the submittal |
| **Reject** | `R` | The finding is wrong |
| **Clarify** | `C` | More information is needed |
| **Defer** | `D` | Decide later |

`N` opens the next finding without a decision, and `?` lists all shortcuts. If a value was read wrongly, correct it with the
pencil beside the evidence.

## Other tasks

Open a project from **Projects**. Each task has its own tab.

**Requirements.** Clauses appear after a specification has been read. Open one to see it in the document, then confirm or
correct it. For older documents, click **Read specifications again**.

**Takeoff.** Click **Count equipment**, then accept or reject each unit. Use **Add a missed unit** for anything without a printed
tag. **Marked drawing** downloads the drawing with the counts on it.

![Counted equipment compared with the schedule](docs/images/takeoff.webp)

**Estimates.** First add your prices to the **Price library**, by hand or from an Excel or CSV list. Use codes such as `VAV` or `FCU`
so they match the counted equipment. Then click **New estimate** and **Fill from counts and prices**. Only accepted counts are used, and an approved
estimate is locked.

<details>
<summary>Columns for a price list</summary>

The first row must contain the column names. `Code` and `Description` are required.

| Code | Description | Unit | Equipment | Material | Labor hours | Subcontract | Source |
|---|---|---|---|---|---|---|---|
| VAV | VAV terminal unit | EA | 1450 | 180 | 6.5 | 0 | Quote 123 |

</details>

**Coordination.** Click **Import a file** and choose a BCF file, a Navisworks XML clash report, or an IFC model. Assign each issue to
a person and set its state, or create an RFI from it. The app does not find clashes itself.

**RFIs.** Open **RFI Management** and click **New RFI**. You can also start one from a drawing change.

**Find something.** Press **Ctrl + K** anywhere, or ask the **AI Assistant** a question about a project.

## Who can do what

An administrator gives each person a role under **Team Members**. The **Permissions** page shows the full list.

| Role | Upload | Decide findings | Approve submittals | Counts | Prices and estimates | Manage team |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Organization admin | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Project admin | ✓ | ✓ | ✓ | ✓ | ✓ | – |
| Project manager | ✓ | – | – | ✓ | ✓ | – |
| Engineer | ✓ | ✓ | ✓ | ✓ | ✓ | – |
| Reviewer | – | ✓ | – | ✓ | – | – |
| Contractor | ✓ | – | – | – | – | – |
| Read only | – | – | – | – | – | – |

To try a role in the demo, sign in as `manager`, `engineer`, `reviewer`, `contractor` or `viewer`, followed by
`@demo.buildsure.example`. The password is the same.

## Know the limits

- **Compliance checks are written for packaged rooftop units.** Fan coils and air handlers can be read, but their rules are not
  ready. Check them by hand.
- **It can misread.** On two real submittals it read 85 of 107 values correctly (79%). Of the 22 it got wrong or missed, 12
  had no warning.
- **Documents must be PDF**, up to 100 MB and 1,000 pages. RVT, DWG and NWD files are not supported.
- **Counting finds printed tags only.** Count units without a tag, and scanned drawings, by hand.
- **Prices are yours.** The app never makes one up.

## If something goes wrong

| Problem | Try this |
|---|---|
| The page does not open | Check that both terminals are still running. Use `localhost`, not `127.0.0.1` |
| The page opens but shows errors | The server has stopped. Start terminal 1 again |
| A new feature is missing, or errors appear after an update | In `buildsure-api`, stop the server, run `.venv\Scripts\python -m app.cli migrate`, start it again, then press **Ctrl + F5** |
| A tab or button is missing | Your role may not allow it. Ask an administrator |
| A PDF is refused | Remove its password, and check its size and page count |
| A unit is missing from the review | Its tag must be readable in the schedule. Check the document's reading results |
| You forgot your password | Click **Forgot password?** If no email arrives, an administrator can create a password link for you |

**Back up your work.** Stop the app, then copy the folder `buildsure-api/var`. It holds the database and all uploaded files.

## Screens

All pictures show the demo projects, which are synthetic. Click one to enlarge it.

### Review submittals

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/review.webp"><img src="docs/images/review.webp" alt="Review workspace"></a><br><b>Review workspace</b><br>The required value above, the submitted value below, and your decision on the right.</td>
<td width="50%" valign="top"><a href="docs/images/review-overview.webp"><img src="docs/images/review-overview.webp" alt="Overview of all units"></a><br><b>Overview of all units</b><br>Every check for every unit on one page.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/start-review.webp"><img src="docs/images/start-review.webp" alt="Start a review"></a><br><b>Start a review</b><br>Add documents, and the checklist shows what is still missing.</td>
<td width="50%" valign="top"><a href="docs/images/submittal.webp"><img src="docs/images/submittal.webp" alt="Submittal"></a><br><b>Submittal</b><br>Where it stands, who is next, and whether a document has changed.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/submittals.webp"><img src="docs/images/submittals.webp" alt="Submittals board"></a><br><b>Submittals board</b><br>From draft to approved.</td>
<td width="50%" valign="top"><a href="docs/images/queue.webp"><img src="docs/images/queue.webp" alt="Review queue"></a><br><b>Review queue</b><br>Every failed or uncertain finding that waits for a person.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/compliance.webp"><img src="docs/images/compliance.webp" alt="Compliance reviews"></a><br><b>Compliance reviews</b><br>Progress of each review across projects.</td>
<td width="50%" valign="top"><a href="docs/images/equipment.webp"><img src="docs/images/equipment.webp" alt="Equipment"></a><br><b>Equipment</b><br>Scheduled and submitted values for each unit.</td>
</tr>
</table>

### Documents and drawings

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/document.webp"><img src="docs/images/document.webp" alt="Document viewer"></a><br><b>Document viewer</b><br>Every value that was read, highlighted on the page.</td>
<td width="50%" valign="top"><a href="docs/images/drawing-marks.webp"><img src="docs/images/drawing-marks.webp" alt="Drawing markup"></a><br><b>Drawing markup</b><br>Clouds, arrows and notes, with replies.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/drawing-compare.webp"><img src="docs/images/drawing-compare.webp" alt="Compare revisions"></a><br><b>Compare revisions</b><br>What was added, removed or changed between two versions.</td>
<td width="50%" valign="top"><a href="docs/images/requirements.webp"><img src="docs/images/requirements.webp" alt="Requirements"></a><br><b>Requirements</b><br>Specification clauses, exactly as printed.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/requirement.webp"><img src="docs/images/requirement.webp" alt="Requirement and its source"></a><br><b>Requirement and its source</b><br>Confirm a clause while looking at it.</td>
<td width="50%" valign="top"><a href="docs/images/documents.webp"><img src="docs/images/documents.webp" alt="Documents"></a><br><b>Documents</b><br>Every file, its type and whether it was read.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/upload.webp"><img src="docs/images/upload.webp" alt="Upload"></a><br><b>Upload</b><br>Several files at once, and a list of what needs attention.</td>
<td width="50%"></td>
</tr>
</table>

### Takeoff, estimates and coordination

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/takeoff.webp"><img src="docs/images/takeoff.webp" alt="Equipment takeoff"></a><br><b>Equipment takeoff</b><br>Counts per level, compared with the schedule.</td>
<td width="50%" valign="top"><a href="docs/images/count.webp"><img src="docs/images/count.webp" alt="One counted unit"></a><br><b>One counted unit</b><br>See it on the drawing, then accept, correct or reject it.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/estimate.webp"><img src="docs/images/estimate.webp" alt="Estimate"></a><br><b>Estimate</b><br>Accepted counts, your prices, labor and tax.</td>
<td width="50%" valign="top"><a href="docs/images/prices.webp"><img src="docs/images/prices.webp" alt="Price library"></a><br><b>Price library</b><br>Your own prices, entered by hand or imported.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/coordination.webp"><img src="docs/images/coordination.webp" alt="Coordination issues"></a><br><b>Coordination issues</b><br>Clashes imported from BIM programs.</td>
<td width="50%" valign="top"><a href="docs/images/issue.webp"><img src="docs/images/issue.webp" alt="One issue"></a><br><b>One issue</b><br>Assign it, settle it, or prepare an RFI.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/parts.webp"><img src="docs/images/parts.webp" alt="Parts and cut list"></a><br><b>Parts and cut list</b><br>A read-only parts list from an IFC model.</td>
<td width="50%"></td>
</tr>
</table>

### RFIs, search and reports

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/rfis.webp"><img src="docs/images/rfis.webp" alt="RFI board"></a><br><b>RFI board</b><br>What is waiting, answered or closed.</td>
<td width="50%" valign="top"><a href="docs/images/rfi.webp"><img src="docs/images/rfi.webp" alt="One RFI"></a><br><b>One RFI</b><br>The question, the answer and the steps in between.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/assistant.webp"><img src="docs/images/assistant.webp" alt="AI assistant"></a><br><b>AI assistant</b><br>Answers from project records, with links.</td>
<td width="50%" valign="top"><a href="docs/images/search.webp"><img src="docs/images/search.webp" alt="Search"></a><br><b>Search</b><br>Finds words in documents, submittals and RFIs.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/reports.webp"><img src="docs/images/reports.webp" alt="Reports"></a><br><b>Reports</b><br>Software findings and human decisions are kept apart.</td>
<td width="50%" valign="top"><a href="docs/images/activity.webp"><img src="docs/images/activity.webp" alt="Activity"></a><br><b>Activity</b><br>Who did what, and when.</td>
</tr>
</table>

### Projects and administration

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/login.webp"><img src="docs/images/login.webp" alt="Sign in"></a><br><b>Sign in</b><br>With optional two-step verification.</td>
<td width="50%" valign="top"><a href="docs/images/projects.webp"><img src="docs/images/projects.webp" alt="Projects"></a><br><b>Projects</b><br>All projects and their results.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/project.webp"><img src="docs/images/project.webp" alt="Project overview"></a><br><b>Project overview</b><br>Details, results and team.</td>
<td width="50%" valign="top"><a href="docs/images/team.webp"><img src="docs/images/team.webp" alt="Team members"></a><br><b>Team members</b><br>Give each person a role.</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/images/permissions.webp"><img src="docs/images/permissions.webp" alt="Permissions"></a><br><b>Permissions</b><br>What each role may do.</td>
<td width="50%" valign="top"><a href="docs/images/settings.webp"><img src="docs/images/settings.webp" alt="Settings"></a><br><b>Settings</b><br>Organization, rules, services and audit log.</td>
</tr>
</table>

### Dark mode and phone

<table>
<tr>
<td width="50%" valign="top"><a href="docs/images/dashboard-dark.webp"><img src="docs/images/dashboard-dark.webp" alt="Dark dashboard"></a><br><b>Dark dashboard</b><br>Follows your system, or choose it yourself.</td>
<td width="50%" valign="top"><a href="docs/images/review-dark.webp"><img src="docs/images/review-dark.webp" alt="Dark review workspace"></a><br><b>Dark review workspace</b><br>Documents keep their own colors.</td>
</tr>
</table>

<p align="center">
<img src="docs/images/dashboard-mobile.webp" width="30%" alt="Dashboard on a phone">
<img src="docs/images/submittals-mobile.webp" width="30%" alt="Submittals on a phone">
<img src="docs/images/takeoff-mobile.webp" width="30%" alt="Takeoff on a phone">
</p>

## Architecture

### Agentic architecture

<a href="docs/images/agentic-architecture.png"><img src="docs/images/agentic-architecture.png" alt="Agentic architecture: a fixed workflow of four review agents, an optional assistant agent with read-only tools, shared knowledge, and a person who decides"></a>

- **Review agents** are always on. Four agents work in a fixed order, so the same documents always give the same findings.
- **The assistant agent** is optional and off by default. A local language model plans its own steps, but its tools can only read.
- **A person decides.** No agent can approve a submittal.

### The whole system

The website talks only to the API. The API answers at once and leaves slow work, such as reading a PDF, to a worker. Dashed parts are
optional and are off until you set them up.

```mermaid
flowchart TB
  person(["You, in a browser"])
  other(["Other AI programs"])
  ui["Website: buildsure-ui<br/>React, PDF viewer with highlights"]
  api["API: buildsure-api<br/>sign-in, permissions, records"]
  mcp["MCP server<br/>read only"]
  clam["ClamAV<br/>malware scan"]
  llm["Ollama<br/>local language model"]
  files[("Files<br/>original PDFs and models")]
  db[("Database<br/>records and job queue")]
  redis["Redis<br/>wakes the worker"]
  worker["Worker<br/>reads PDFs, counts equipment"]
  rules["Compliance rules<br/>fixed code, versioned"]

  person --> ui --> api
  other -.-> mcp -.-> db
  api -.-> clam
  api -.-> llm
  api --> files
  api --> db
  api -.-> redis
  files --> worker
  db <--> worker
  redis -.-> worker
  worker --> rules

  classDef main fill:#1d4ed8,stroke:#1e3a8a,color:#ffffff
  classDef store fill:#0f766e,stroke:#134e4a,color:#ffffff
  classDef optional fill:#f1f5f9,stroke:#64748b,color:#0f172a,stroke-dasharray:5 5
  class ui,api,worker,rules main
  class db,files store
  class clam,redis,llm,mcp,other optional
```

### How a document becomes a finding

```mermaid
flowchart TD
  pdf["PDF uploaded"] --> valid{"Valid PDF, within limits,<br/>no password?"}
  valid -- No --> refused["Refused, with the reason"]
  valid -- Yes --> read["1. Read<br/>pdfplumber for text and tables, OCR for scans"]
  read --> check["2. Read again<br/>PDFium and OCR of the page image"]
  check --> same{"Same value?"}
  same -- Yes --> verified["Verified value"]
  same -- No --> flagged["Flagged value"]
  verified --> save["3. Save the value<br/>with its page and position"]
  flagged --> save
  save --> compare["4. Compare with the requirements<br/>units and rating conditions included"]
  compare --> pass["Pass"]
  compare --> fail["Fail"]
  compare --> review["Needs review"]
  compare --> na["Not applicable"]
  fail --> human["A person must decide"]
  review --> human
  pass --> spot["Listed, for you to spot-check"]
```

A flagged value never leads to a pass by itself. It goes to **Needs review**.

### The agents

Four agents run in a fixed order as a LangGraph graph. No language model chooses the steps, extracts a value or decides a finding.

```mermaid
sequenceDiagram
  autonumber
  actor P as Person
  participant A as API
  participant Q as Job queue
  participant S as Supervisor
  participant D as Document agent
  participant V as Verification agent
  participant H as HVAC compliance agent

  P->>A: Upload documents and start a review
  A->>Q: Save the record and its job together
  A-->>P: Accepted, reading has started
  Q->>S: Next job
  S->>D: Read the file
  D-->>S: Values with page and position
  S->>V: Read every value a second time
  V-->>S: Verified or flagged
  S->>S: Save pages and values
  S->>H: Check the waiting submittals
  H-->>S: Findings with evidence
  S-->>P: Notification that findings are ready
  P->>A: Decide each finding, then the submittal
```

### The life of a submittal

```mermaid
stateDiagram-v2
  direction LR
  state "Draft" as draft
  state "Being checked" as checking
  state "Needs a decision" as review
  state "Approved" as approved
  state "Sent back" as back
  state "New revision" as revision

  [*] --> draft
  draft --> checking: send for review
  checking --> review: findings ready
  review --> approved: approved, or approved as noted
  review --> back: resubmission required, or rejected
  back --> revision: contractor updates it
  revision --> checking: send again
  approved --> [*]
```

### The main records

The database has 47 tables. These are the ones that carry a decision back to its source.

```mermaid
erDiagram
  ORGANIZATION ||--o{ PROJECT : owns
  PROJECT ||--o{ DOCUMENT : has
  DOCUMENT ||--|{ DOCUMENT_REVISION : "keeps every"
  DOCUMENT_REVISION ||--o{ EXTRACTED_VALUE : contains
  DOCUMENT_REVISION ||--o{ REQUIREMENT : lists
  DOCUMENT_REVISION ||--o{ TAKEOFF_ITEM : shows
  PROJECT ||--o{ SUBMITTAL : has
  SUBMITTAL ||--o{ COMPLIANCE_RUN : "is checked by"
  COMPLIANCE_RUN ||--o{ FINDING : produces
  FINDING ||--o{ FINDING_EVIDENCE : "is based on"
  FINDING_EVIDENCE }o--|| EXTRACTED_VALUE : "points to"
  FINDING ||--o{ DECISION : receives
  PROJECT ||--o{ RFI : has
  PROJECT ||--o{ ESTIMATE : has
  PROJECT ||--o{ COORDINATION_ISSUE : has
```

### Built with

| Part | Technology |
|---|---|
| Website | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query and Table, Radix UI, Recharts, PDF.js |
| API | Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic |
| Reading documents | pdfplumber, PDFium, RapidOCR, OpenCV |
| Agents | LangGraph; Deep Agents, Ollama and MCP are optional |
| Models and exports | ifcopenshell, openpyxl, python-docx, ReportLab, pypdf |
| Storage | PostgreSQL, or SQLite for development; a folder or an S3-compatible server for files |
| Tests | pytest, Vitest, Playwright, axe |

### Folders

```text
buildsure-api/            Python server
  app/agents/             supervisor and three specialists
  app/extraction/         reading and verifying PDFs
  app/rules/              compliance rules
  app/requirements/       specification clauses
  app/takeoff/            counting, prices and estimates
  app/coordination/       BCF, Navisworks and IFC import
  migrations/             database changes
  tests/
buildsure-ui/             React website
  src/features/           one folder per screen
  e2e/                    browser tests
docs/images/              pictures in this file
docker-compose.yml        server installation, not tested yet
```

## Security

- Passwords are stored as Argon2 hashes. Sign-in locks after repeated wrong attempts, and two-step verification is available.
- The session is kept in an `HttpOnly` cookie, which scripts on the page cannot read.
- The API checks the person's role on every request. Hidden buttons are only a convenience.
- Uploads are checked for type, size, password and page count. Malware scanning works through ClamAV once it is set up.
- An audit log records who did what. Corrections add a new record and keep the old one.
- No cloud AI service is used. The optional language model runs on your own machine.

## Tests

Results on 30 December 2026:

| Tests | Passed |
|---|---|
| API, including access and security | 415 |
| Website units and components | 41 |
| Browser, covering the main workflows and every page in light, dark, tablet and phone form | 48 |

What has not been tested yet is listed in [Progress](DEVELOPMENT_PROGRESS.md).

## More documentation

| Document | Contents |
|---|---|
| [API guide](buildsure-api/README.md) | Settings, optional parts, tests, and what to do before real use |
| [Website guide](buildsure-ui/README.md) | Structure and tests |
| [Progress](DEVELOPMENT_PROGRESS.md) | What is tested, what is not, and known limits |
| [Decisions](buildsure-api/docs/decisions/README.md) | Why it was built this way |

[`docker-compose.yml`](docker-compose.yml) describes a server installation with PostgreSQL. It has not been started or tested yet.

## Licence

No licence has been chosen yet, so all rights are reserved. Please ask the owner before you reuse the code.
