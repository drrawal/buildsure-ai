"""Effective values: what was extracted, with the latest human correction applied on top."""

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import ExtractedValue, ExtractionRun
from app.rules.engine import Reading


@dataclass(frozen=True)
class Effective:
    source: ExtractedValue
    value: str
    unit: str
    conditions: dict
    verified: bool
    corrected: bool

    @property
    def reading(self) -> Reading:
        return Reading(self.value, self.unit, self.conditions, self.verified)

    @property
    def verification(self) -> str:
        return "HUMAN_CHECKED" if self.corrected else self.source.verification


def on_schedule_page(value: Effective) -> bool:
    """Whether the value comes from a page with an engineer's schedule, whatever document holds that page."""
    return value.source.page_number in value.source.run.summary.get("schedule_pages", [])


def effective(value: ExtractedValue) -> Effective:
    if value.corrections:
        last = value.corrections[-1]
        return Effective(value, last.new_value, last.new_unit, last.new_conditions, True, True)
    accepted = {"VERIFIED"} if get_settings().require_image_verification else {"VERIFIED", "TEXT_ONLY"}
    return Effective(value, value.value, value.unit, value.conditions, value.verification in accepted, False)


def current_values(db: Session, revision_ids: Iterable[str]) -> list[Effective]:
    rows = db.scalars(
        select(ExtractedValue)
        .join(ExtractionRun)
        .where(ExtractedValue.revision_id.in_(list(revision_ids)), ExtractionRun.is_current)
        .options(selectinload(ExtractedValue.corrections), selectinload(ExtractedValue.run))
        .order_by(ExtractedValue.page_number, ExtractedValue.created_at)
        .execution_options(populate_existing=True)
    )
    return [effective(v) for v in rows]
