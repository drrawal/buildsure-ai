"""The original drawing with counts and reviewers' marks added as PDF annotations.

The drawing itself is not redrawn. Each annotation brings its own picture, so every PDF program shows the same thing,
and it can be hidden or deleted there.
"""

import io

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

COLORS = {
    "ACCEPTED": (0.08, 0.5, 0.24),
    "PROPOSED": (0.85, 0.45, 0.0),
    "MUST_RESOLVE": (0.8, 0.1, 0.1),
    "ADVISORY": (0.1, 0.35, 0.8),
}


class Mark:
    def __init__(self, key: str, page: int, box: list[float], label: str, text: str, color: str, author: str) -> None:
        self.key, self.page, self.box, self.label, self.text = key, page, box, label, text
        self.color, self.author = COLORS[color], author


def _numbers(values) -> ArrayObject:  # noqa: ANN001
    return ArrayObject([FloatObject(round(v, 2)) for v in values])


def _picture(writer: PdfWriter, mark: Mark, box: tuple, frame: tuple, rotation: int) -> DictionaryObject:
    """A frame around the unit and the label just above it, upright on the page as people see it."""
    r, g, b = mark.color
    x0, y0, x1, y1 = box
    label = mark.label.encode("latin-1", "replace").decode("latin-1")
    text = label.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    wide = 4.4 * len(label) + 4
    turn = {
        0: (1, 0, 0, 1, x0, y1 + 1),
        90: (0, 1, -1, 0, x0 - 1, y0),
        180: (-1, 0, 0, -1, x1, y0 - 1),
        270: (0, -1, 1, 0, x1 + 1, y1),
    }[rotation % 360]
    matrix = " ".join(f"{v:.2f}" for v in turn)
    stream = DecodedStreamObject()
    stream.set_data(
        f"q {r} {g} {b} RG 1.5 w {x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re S "
        f"{matrix} cm {r} {g} {b} rg 0 0 {wide:.2f} 9 re f 1 1 1 rg BT /F 7 Tf 2 2.2 Td ({text}) Tj ET Q".encode(
            "latin-1"
        )
    )
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica-Bold"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): _numbers(frame),
            NameObject("/Resources"): DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F"): writer._add_object(font)})}
            ),
        }
    )
    return DictionaryObject({NameObject("/N"): writer._add_object(stream)})


def add_marks(data: bytes, marks: list[Mark]) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    for mark in marks:
        page = writer.pages[mark.page - 1]
        crop, rotation = page.cropbox, page.rotation or 0
        left, top = float(crop.left), float(crop.top)
        a, b, c, d = mark.box
        box = (left + min(a, c) - 2, top - max(b, d) - 2, left + max(a, c) + 2, top - min(b, d) + 2)
        long, high = 4.4 * len(mark.label) + 6, 12
        grow = {0: (0, 0, long, high), 90: (high, 0, 0, long), 180: (long, high, 0, 0), 270: (0, long, high, 0)}[
            rotation % 360
        ]
        frame = (box[0] - grow[0] - 2, box[1] - grow[1] - 2, box[2] + grow[2] + 2, box[3] + grow[3] + 2)
        note = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Square"),
                NameObject("/Rect"): _numbers(frame),
                NameObject("/NM"): TextStringObject(mark.key),
                NameObject("/T"): TextStringObject(mark.author),
                NameObject("/Subj"): TextStringObject(mark.label),
                NameObject("/Contents"): TextStringObject(mark.text),
                NameObject("/F"): NumberObject(4),
                NameObject("/C"): _numbers(mark.color),
                NameObject("/P"): page.indirect_reference,
                NameObject("/AP"): _picture(writer, mark, box, frame, rotation),
            }
        )
        if "/Annots" not in page:
            page[NameObject("/Annots")] = ArrayObject()
        page["/Annots"].get_object().append(writer._add_object(note))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
