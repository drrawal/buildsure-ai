"""Runs the real extractor, PDFium and OCR on synthetic PDFs."""

import io

import pdfplumber
import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader as PypdfReader
from pypdf import PdfWriter, Transformation
from pypdf.generic import RectangleObject
from reportlab.lib.utils import ImageReader as RlImage
from reportlab.pdfgen import canvas

from app.agents.supervisor.agent import image_reader, read_document
from app.core.errors import ApiError
from app.demo import documents as demo
from app.documents.validation import check_pdf, clean_filename
from app.extraction.geometry import displayed_to_unrotated
from app.extraction.parsers import Candidate
from app.extraction.properties import match_label, normalize_tag
from app.extraction.reader import PdfReader
from app.extraction.verify import verify


def extract(data, category):
    with PdfReader(data, image_reader) as pdf:
        pages, found = read_document(pdf, category, set())
        by = {p.number: p for p in pages}
        return pages, [(c, verify(c, by[c.page], pdf, True)) for c in found]


def pick(found, prop, tag=None):
    return [(c, v) for c, v in found if c.property == prop and c.tag == tag]


def test_schedule_values_units_and_verification():
    _, found = extract(demo.schedule(demo.SCHEDULE_REV0, "Test", "0"), "SCHEDULE")
    expected = {"AIRFLOW": ("5000", "cfm"), "ESP": ("1.5", "in.wg"), "COOLING_TOTAL": ("180.0", "MBH"),
                "VOLTAGE": ("460", "V"), "PHASE": ("3", ""), "WEIGHT": ("2200", "lb"), "REFRIGERANT": ("R-454B", ""),
                "ENTERING_AIR": ("80/67", "F")}  # fmt: skip
    for prop, (value, unit) in expected.items():
        [(c, v)] = pick(found, prop, "RTU-1")
        assert (c.value, c.unit, v.status) == (value, unit, "VERIFIED"), prop
    assert {c.tag for c, _ in found if c.tag} == {"RTU-1", "RTU-2", "RTU-3", "RTU-4"}


def test_specification_requirements():
    _, found = extract(demo.specification("14.6", "R-454B", "Test"), "SPECIFICATION")
    assert [c.value for c, _ in pick(found, "REQUIRED_DOCUMENT")] == [
        "Product data", "Fan performance", "Wiring diagrams", "Warranty",
    ]  # fmt: skip
    [(c, _)] = pick(found, "EFFICIENCY")
    assert (c.value, c.conditions) == ("14.6", {"metric": "IEER"})


def rotated(data: bytes, angle: int) -> bytes:
    """A page whose stored content is turned, with /Rotate set so that it displays upright."""
    page = PypdfReader(io.BytesIO(data)).pages[0]
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    turn = {
        0: Transformation(),
        90: Transformation().rotate(90).translate(h, 0),
        180: Transformation().rotate(180).translate(w, h),
        270: Transformation().rotate(270).translate(0, w),
    }[angle]
    writer = PdfWriter()
    size = (h, w) if angle in (90, 270) else (w, h)
    target = writer.add_blank_page(*size)
    target.merge_transformed_page(page, turn)
    target.rotate(angle)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_highlight_coordinates_on_rotated_pages(angle):
    data = rotated(demo.schedule(demo.SCHEDULE_REV0, "Test", "0"), angle)
    pages, found = extract(data, "SCHEDULE")
    page = pages[0]
    assert page.rotation == angle
    [(c, v)] = pick(found, "AIRFLOW", "RTU-1")
    assert (c.value, v.status) == ("5000", "VERIFIED")
    # Independent check: PDFium must find the value at the stored, unrotated coordinates.
    x0, top, x1, bottom = displayed_to_unrotated(c.box, page.rotation, page.width, page.height)
    doc = pdfium.PdfDocument(data)
    text = doc[0].get_textpage().get_text_bounded(x0 - 1, page.height - bottom - 1, x1 + 1, page.height - top + 1)
    assert text.strip() == "5,000"


def cropped(data: bytes) -> bytes:
    """The same page inside a larger one that does not start at zero and shows only the original area."""
    writer = PdfWriter(clone_from=io.BytesIO(data))
    page = writer.pages[0]
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    page.mediabox = RectangleObject((-90, -40, w + 25, h + 70))
    page.cropbox = RectangleObject((0, 0, w, h))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_positions_on_cropped_pages_match_what_is_shown(angle):
    plain = rotated(demo.schedule(demo.SCHEDULE_REV0, "Test", "0"), angle)
    [before], expected = extract(plain, "SCHEDULE")
    [after], found = extract(cropped(plain), "SCHEDULE")
    assert (after.width, after.height) == pytest.approx((before.width, before.height))
    assert [(c.property, c.value, v.status) for c, v in found] == [(c.property, c.value, v.status) for c, v in expected]
    for (a, _), (b, _) in zip(found, expected, strict=True):
        assert a.box == pytest.approx(b.box, abs=0.05)


def test_positions_on_very_large_scanned_sheets():
    data = demo.product_data([("RTU-1", demo.unit_rows())], "Test maker", [])
    image = pdfium.PdfDocument(data)[0].render(scale=4).to_pil()
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(2448, 3168))  # rendered at a reduced scale to limit memory
    page.drawImage(RlImage(image), 0, 0, 2448, 3168)
    page.save()
    _, found = extract(out.getvalue(), "PRODUCT_DATA")
    [(c, _)] = pick(found, "WEIGHT", "RTU-1")
    with pdfplumber.open(io.BytesIO(data)) as original:
        [truth] = [w for w in original.pages[0].extract_words() if w["text"] == c.raw.split()[0]]
    assert c.box[0] == pytest.approx(truth["x0"] * 4, abs=25) and c.box[1] == pytest.approx(truth["top"] * 4, abs=25)


def test_scanned_page_is_read_but_never_trusted():
    source = pdfium.PdfDocument(demo.product_data([("RTU-1", demo.unit_rows())], "Test maker", []))
    image = source[0].render(scale=3).to_pil()
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(612, 792))
    page.drawImage(RlImage(image), 0, 0, 612, 792)
    page.save()
    pages, found = extract(out.getvalue(), "PRODUCT_DATA")
    assert pages[0].source == "OCR"
    values = [(c, v) for c, v in found if c.property == "AIRFLOW"]
    assert values and values[0][0].value == "5000"
    assert {v.status for _, v in found} == {"UNVERIFIED"}


def test_hidden_text_that_differs_from_the_image_is_flagged():
    """The text layer says 5,000 but the page shows 3,000. Only reading the image reveals this."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=(612, 792))
    page.setFont("Helvetica", 11)
    page.drawString(72, 700, "Unit Tag: RTU-1")
    page.drawString(72, 680, "Supply Airflow")
    page.drawString(300, 680, "3,000 CFM")
    page.setFillColorRGB(1, 1, 1)
    page.rect(295, 676, 120, 16, stroke=0, fill=1)
    page.setFillColorRGB(0, 0, 0)
    page.save()
    shown = out.getvalue()
    hidden = canvas.Canvas(over := io.BytesIO(), pagesize=(612, 792))
    hidden.setFont("Helvetica", 11)
    hidden.drawString(72, 700, "Unit Tag: RTU-1")
    hidden.drawString(72, 680, "Supply Airflow")
    text = hidden.beginText(300, 680)
    text.setTextRenderMode(3)  # invisible, as in a searchable scan
    text.textOut("5,000 CFM")
    hidden.drawText(text)
    image = canvas.Canvas(pic := io.BytesIO(), pagesize=(120, 16))
    image.setFont("Helvetica", 11)
    image.drawString(5, 4, "3,000 CFM")
    image.save()
    picture = pdfium.PdfDocument(pic.getvalue())[0].render(scale=4).to_pil()
    hidden.drawImage(RlImage(picture), 295, 676, 120, 16)
    hidden.save()
    assert shown
    _, found = extract(over.getvalue(), "PRODUCT_DATA")
    [(c, v)] = pick(found, "AIRFLOW", "RTU-1")
    assert c.value == "5000"
    assert v.status == "DISAGREEMENT"
    assert "3,000" in v.detail


def test_implausible_values_are_flagged():
    data = demo.product_data([("RTU-1", demo.unit_rows(airflow="9 CFM", power="208-230/3/60"))], "Test", [])
    _, found = extract(data, "PRODUCT_DATA")
    [(_, airflow)] = pick(found, "AIRFLOW", "RTU-1")
    [(_, phase)] = pick(found, "PHASE", "RTU-1")
    assert airflow.status == phase.status == "DISAGREEMENT"


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("SUPPLY AIRFLOW (CFM)", ("AIRFLOW",)), ("OUTSIDE AIR CFM", None), ("E.S.P. (IN. W.G.)", ("ESP",)),
        ("MIN. O.A. (CFM)", None), ("SENSIBLE COOLING", ("COOLING_SENSIBLE",)), ("HEATING TYPE", None),
        ("V/PH/HZ", ("VOLTAGE", "PHASE", "FREQUENCY")), ("NOTES", None), ("SHIPPING WEIGHT", None),
    ],
)  # fmt: skip
def test_labels(label, expected):
    found = match_label(label)
    assert (found.keys if found else None) == expected


def test_similar_tags():
    assert normalize_tag("RTU-01") == normalize_tag("rtu 1") == "RTU1"
    assert normalize_tag("RTU-1") != normalize_tag("RTU-10")
    assert normalize_tag("RTU-1A") != normalize_tag("RTU-1B")


@pytest.mark.parametrize(
    ("data", "code"),
    [(b"MZ executable", "not_pdf"), (b"%PDF-1.7 broken", "damaged"), (b"", "not_pdf")],
)
def test_bad_files_are_refused(data, code):
    with pytest.raises(ApiError) as error:
        check_pdf(data)
    assert error.value.code == code


def test_password_protected_file_is_refused():
    writer = PdfWriter(clone_from=PypdfReader(io.BytesIO(demo.specification("14", "R-32", "Test"))))
    writer.encrypt("secret", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(ApiError) as error:
        check_pdf(out.getvalue())
    assert error.value.code == "encrypted"


def test_filenames_are_cleaned():
    assert clean_filename("..\\..\\windows\\evil.pdf") == "evil.pdf"
    assert clean_filename('a"b\r\n.pdf') == "a_b__.pdf"
    assert clean_filename(None) == "document.pdf"


def test_candidate_defaults_are_not_shared():
    first, second = (Candidate("MCA", "1", "1", (0, 0, 1, 1), 1) for _ in range(2))
    first.conditions["x"] = 1
    assert second.conditions == {}


def test_tags_with_several_parts():
    assert normalize_tag("AHU-0.3") != normalize_tag("AHU-3")
    assert normalize_tag("WH-1-1") != normalize_tag("WH-11")
    rows = [["AHU-0.3", *demo.SCHEDULE_REV0[0][1:]], ["WH-1-1", *demo.SCHEDULE_REV0[1][1:]]]
    _, found = extract(demo.schedule(rows, "Test", "0"), "SCHEDULE")
    assert {c.tag for c, _ in found if c.tag} == {"AHU-0.3", "WH-1-1"}


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_dense_pages_keep_their_text_and_say_that_tables_were_not_read(angle, monkeypatch):
    data = rotated(demo.product_data([("RTU-1", demo.unit_rows())], "Test maker", []), angle)
    [normal], _ = extract(data, "DRAWING")
    monkeypatch.setattr("app.extraction.reader.DENSE_OBJECTS", 0)
    [dense], found = extract(data, "DRAWING")
    assert dense.dense and not dense.tables
    # The two libraries split words on turned pages differently, but every character must be there.
    assert sorted("".join(dense.text.split())) == sorted("".join(normal.text.split()))
    [(c, v)] = pick(found, "WEIGHT", "RTU-1")
    assert v.status == "VERIFIED"
