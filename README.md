# BuildSure AI

**Check HVAC submittals against your project requirements, and see the exact place in the document behind every result.**

Upload the equipment schedule and the manufacturer's product data. BuildSure AI reads both, compares them unit by unit,
and shows you what matches, what does not, and what needs a closer look. **You make every decision.**

![A review: the required value on top, the submitted value below, and the decision on the right](docs/images/review.png)

[What you can do](#what-you-can-do) ·
[Start the app](#start-the-app) ·
[Your first review](#your-first-review) ·
[Other tasks](#other-tasks) ·
[Who can do what](#who-can-do-what) ·
[Limits](#know-the-limits) ·
[Problems](#if-something-goes-wrong)

> **Trial version.** Use it for supervised trials, not as the only check. No mechanical expert has approved its rules yet,
> and it can misread a value. Check every result against the document before you rely on it.

## What you can do

| Task | What you get |
|---|---|
| **Review a submittal** | Required and submitted values side by side, each linked to its page |
| **Ask a question (RFI)** | A tracked question, from draft to official answer, with Word export |
| **Compare drawing revisions** | Both versions side by side or overlaid, with a list of changes |
| **List requirements** | Every specification clause with its page, for you to confirm |
| **Count equipment (takeoff)** | Units found on floor plans and compared with the schedule |
| **Estimate cost** | Your counts multiplied by your own prices, exported to Excel with formulas |
| **Track clashes** | Issues imported from BCF or Navisworks, which you can turn into RFIs |
| **Report** | PDF, Excel, Word or CSV |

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

- Email: `admin@demo.buildsure.example`
- Password: `demo-password-2026`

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

![The start page for a new review](docs/images/start-review.png)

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

![Counted equipment compared with the schedule](docs/images/takeoff.png)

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

## For developers and administrators

| Document | Contents |
|---|---|
| [API guide](buildsure-api/README.md) | Settings, optional parts, tests, and what to do before real use |
| [Website guide](buildsure-ui/README.md) | Structure and tests |
| [Progress](DEVELOPMENT_PROGRESS.md) | What is tested, what is not, and known limits |
| [Decisions](buildsure-api/docs/decisions/README.md) | Why it was built this way |

[`docker-compose.yml`](docker-compose.yml) describes a server installation with PostgreSQL. It has not been started or tested yet.
