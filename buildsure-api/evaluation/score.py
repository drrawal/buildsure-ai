"""Scores the real pipeline on labelled packages. Nothing is written to the application's database or files.

Each package is a folder with the PDFs and a labels.json; see README.md in this folder.
"""

import json
import os
import shutil
import tempfile
from collections import Counter
from pathlib import Path

TARGETS = {
    "correct": ("Critical values read correctly", "90%", "95%"),
    "wrong": ("Wrong or missing values that were not flagged", "3% or less", "1% or less"),
    "region": ("Evidence region correct", "90%", "95%"),
    "review": ("Values sent to review", "30% or less", "20% or less"),
    "false_pass": ("False PASS", "not measured", "0 observed"),
    "checks": ("Findings with the expected result", "-", "-"),
}


def main(folder: Path, *, example: bool = False) -> int:
    if example:
        from evaluation.example import write_example

        write_example(folder / "example-package")
    packages = sorted(p.parent for p in folder.glob("*/labels.json"))
    if not packages:
        print(f"No packages found. Expected {folder}/<package>/labels.json")
        return 1
    work = Path(tempfile.mkdtemp(prefix="buildsure-eval-"))
    # Settings are read when the application is first imported, so this must happen before that.
    os.environ.update(
        BUILDSURE_ENV="test",
        BUILDSURE_DATABASE_URL=f"sqlite:///{work.as_posix()}/eval.db",
        BUILDSURE_STORAGE_DIR=str(work / "files"),
    )
    try:
        return _run(packages)
    finally:
        from app.core.db import engine

        engine.dispose()
        shutil.rmtree(work, ignore_errors=True)


def _run(packages: list[Path]) -> int:
    from app.cli import migrate
    from app.demo.seed import create_organization

    migrate()
    organization = create_organization("Evaluation", "evaluation@example.com", "Evaluation", "not-used-anywhere")
    digital, scanned, errors = Counter(), Counter(), []
    for package in packages:
        labels = json.loads((package / "labels.json").read_text(encoding="utf-8"))
        problems = _package(organization, package, labels, digital, scanned)
        errors += [f"{package.name}: {p}" for p in problems]

    print(f"\n{len(packages)} package(s), {digital['values'] + scanned['values']} labelled values, ", end="")
    print(f"{digital['checks_total']} labelled checks")
    _table("Digital PDFs", digital, list(TARGETS))
    if scanned["values"]:
        _table("Scanned PDFs", scanned, ["correct", "wrong", "region", "review"])
    if errors:
        print(f"\nRead every one of these {len(errors)} differences:")
        print("\n".join(f"  {e}" for e in errors))
    print(
        "\nZero observed errors does not mean a zero error rate. Always publish the number of packages and checks "
        "with these results."
    )
    return 0


def _table(title: str, c: Counter, rows: list[str]) -> None:
    parts = {
        "correct": (c["correct"], c["values"]),
        "wrong": (c["wrong"], c["values"]),
        "region": (c["region"], c["region_total"]),
        "review": (c["flagged"], c["read"]),
        "false_pass": (c["false_pass"], c["should_not_pass"]),
        "checks": (c["checks_right"], c["checks_total"]),
    }
    print(f"\n{title}\n{'Measure':48}{'Result':>22}{'Week 4 gate':>16}{'Before pilot':>16}")
    for key in rows:
        part, whole = parts[key]
        result = f"{100 * part / whole:.1f}% ({part}/{whole})" if whole else "no labels"
        name, gate, pilot = TARGETS[key]
        print(f"{name:48}{result:>22}{gate:>16}{pilot:>16}")


def _package(organization: str, folder: Path, labels: dict, digital: Counter, scanned: Counter) -> list[str]:
    from sqlalchemy import select

    from app.agents.hvac_compliance_agent.agent import review_submittal
    from app.agents.supervisor import agent as supervisor  # noqa: F401  (registers the processing job)
    from app.compliance.queries import current_findings
    from app.compliance.service import check_ready
    from app.core import jobs
    from app.core.context import Ctx
    from app.core.db import SessionLocal
    from app.core.permissions import Role
    from app.documents.router import add_revision
    from app.models import (
        Document,
        DocumentRevision,
        ExtractedValue,
        ExtractionRun,
        Organization,
        OrgMembership,
        Project,
        Submittal,
        User,
    )
    from app.models import SubmittalDocument as Link

    problems: list[str] = []
    with SessionLocal() as db:
        org = db.get(Organization, organization)
        user = db.scalar(select(User).join(OrgMembership).where(OrgMembership.organization_id == organization))
        ctx = Ctx(db, user, org, Role.ORG_ADMIN)
        project = Project(organization_id=organization, number=folder.name[:40], name=folder.name, type="OTHER")
        db.add(project)
        db.flush()
        revisions = {}
        for item in labels["documents"]:
            document = Document(
                project_id=project.id, title=item["file"], number="", category=item["category"], created_by_id=user.id
            )
            db.add(document)
            data = (folder / item["file"]).read_bytes()
            revisions[item["file"]] = add_revision(ctx, document, data, item["file"], "0", notify=False).id
        db.commit()
        jobs.run_until_idle()
        db.expire_all()

        for item in labels["documents"]:
            name, count = item["file"], scanned if item.get("scanned") else digital
            revision = db.get(DocumentRevision, revisions[name])
            if revision.status == "FAILED":
                problems.append(f"{name}: processing failed. {revision.status_detail}")
            found = [
                v
                for v in db.scalars(
                    select(ExtractedValue)
                    .join(ExtractionRun)
                    .where(ExtractionRun.revision_id == revision.id, ExtractionRun.is_current)
                )
                if v.property != "DOCUMENT_HEADING"
            ]
            count["read"] += len(found)
            count["flagged"] += sum(v.verification != "VERIFIED" for v in found)
            for label in item["values"]:
                count["values"] += 1
                where = f"{name} p.{label['page']} {label.get('tag') or 'all units'} {label['property']}"
                same = [v for v in found if v.property == label["property"] and v.equipment_tag == label.get("tag")]
                match = next((v for v in same if _same(v, label)), None)
                if match:
                    count["correct"] += 1
                    if "box" in label:
                        count["region_total"] += 1
                        right = _overlaps(match.bbox, label["box"])
                        count["region"] += right
                        if not right:
                            problems.append(f"{where}: read correctly, but the evidence region is wrong")
                    continue
                flagged = any(v.verification != "VERIFIED" for v in same)
                count["wrong"] += not flagged
                read = ", ".join(f"{v.value} {v.unit}".strip() for v in same) or "nothing"
                note = "flagged for review" if flagged else "NOT FLAGGED"
                problems.append(f"{where}: expected {label['value']} {label.get('unit', '')}, read {read} ({note})")

        if labels.get("checks"):
            submittal = Submittal(project_id=project.id, number="1", title=folder.name, created_by_id=user.id)
            submittal.documents = [
                Link(revision_id=revisions[d["file"]], role=d["category"]) for d in labels["documents"]
                if d["category"] != "OTHER"
            ]  # fmt: skip
            db.add(submittal)
            db.flush()
            check_ready(submittal)
            review_submittal(db, submittal, user.id, "EVALUATE")
            results = {}
            for f in current_findings(db, [submittal.id]):
                results.setdefault((f.equipment_tag, f.property), f)  # the most serious one comes first
            for check in labels["checks"]:
                finding = results.get((check.get("tag"), check["property"]))
                got = finding.status if finding else "no finding"
                expected = check["status"]
                digital["checks_total"] += 1
                digital["checks_right"] += got == expected
                digital["should_not_pass"] += expected != "PASS"
                bad = got == "PASS" and expected != "PASS"
                digital["false_pass"] += bad
                if got != expected:
                    mark = "FALSE PASS " if bad else ""
                    where = f"{check.get('tag') or 'all units'} {check['property']}"
                    problems.append(f"{mark}{where}: expected {expected}, got {got}")
        db.commit()
    return problems


def _same(value, label: dict) -> bool:  # noqa: ANN001
    """All parts must be right: the number, its unit, its page and every labelled condition."""
    from app.extraction.units import UNITS, to_base, to_decimal

    if value.page_number != label["page"]:
        return False
    if any(value.conditions.get(k) != v for k, v in label.get("conditions", {}).items()):
        return False
    unit = label.get("unit", "")
    a, b = to_decimal(value.value), to_decimal(str(label["value"]))
    if a is None or b is None:
        return value.value.strip().upper() == str(label["value"]).strip().upper()
    if not unit or not value.unit:
        return a == b and unit == value.unit
    if UNITS[unit][0] != UNITS[value.unit][0]:
        return False
    first, second = to_base(a, value.unit), to_base(b, unit)
    return abs(first - second) <= abs(second) / 1000


def _overlaps(box: list[float], label: list[float]) -> bool:
    width = min(box[2], label[2]) - max(box[0], label[0])
    height = min(box[3], label[3]) - max(box[1], label[1])
    smaller = min((b[2] - b[0]) * (b[3] - b[1]) for b in (box, label))
    return width > 0 and height > 0 and width * height >= smaller / 2
