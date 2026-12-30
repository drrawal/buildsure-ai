"""Reads words, tables and page images from a PDF."""

import logging
import threading
from ctypes import c_double
from dataclasses import dataclass, field

import numpy as np
import pdfplumber
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from app.core.config import get_settings
from app.extraction.geometry import BBox, displayed_to_unrotated, union

log = logging.getLogger("buildsure.extraction")

PDFIUM_LOCK = threading.Lock()  # PDFium is not thread-safe
# Floor plans can hold millions of line segments, which pdfplumber needs minutes and gigabytes for.
DENSE_OBJECTS = 60_000
FEW_CHARACTERS, OUTLINES = 400, 300
RENDER_SCALE = 4  # 288 dpi: small schedule text stays legible


@dataclass(frozen=True)
class Word:
    text: str
    box: BBox  # as displayed
    size: float = 0.0


@dataclass(frozen=True)
class Cell:
    text: str
    box: BBox
    merged: bool = False  # part of the cell to its left or above


@dataclass
class PageContent:
    number: int
    width: float  # unrotated
    height: float
    rotation: int
    source: str  # TEXT_LAYER | OCR | NONE
    lines: list[list[Word]] = field(default_factory=list)
    tables: list[list[list[Cell]]] = field(default_factory=list)
    confidence: float | None = None
    pictures: list[BBox] = field(default_factory=list)  # words read by OCR on a page that also has a text layer
    dense: bool = False  # too many shapes to look for tables; only its text was read

    def in_picture(self, box: BBox) -> bool:
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in self.pictures) or any(
            box[0] <= (b[0] + b[2]) / 2 <= box[2] and box[1] <= (b[1] + b[3]) / 2 <= box[3] for b in self.pictures
        )

    @property
    def shown_width(self) -> float:
        return self.height if self.rotation in (90, 270) else self.width

    @property
    def shown_height(self) -> float:
        return self.width if self.rotation in (90, 270) else self.height

    @property
    def text(self) -> str:
        return "\n".join(" ".join(w.text for w in line) for line in self.lines)


class ImageReader:
    """OCR over page images. Loaded once; recognition of one cropped cell takes milliseconds."""

    name = "rapidocr"

    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()

    def _run(self, image: np.ndarray, *, detect: bool):
        with self._lock:
            if self._engine is None:
                from rapidocr import RapidOCR

                self._engine = RapidOCR(
                    params={
                        "Global.log_level": "error",
                        "EngineConfig.onnxruntime.intra_op_num_threads": get_settings().ocr_threads,
                    }
                )
            return self._engine(image, use_det=detect, use_cls=False, use_rec=True)

    def read_line(self, image: np.ndarray) -> str:
        """Empty when the picture cannot be read. The value then stays unverified; the document must not fail."""
        height, width = image.shape[:2]
        if min(height, width) < 4 or max(height, width) > 60 * min(height, width):
            return ""
        try:
            result = self._run(image, detect=False)
        except Exception:
            log.warning("could not read a %s x %s cell image", width, height, exc_info=True)
            return ""
        return " ".join(result.txts or ())

    def read_page(self, image: np.ndarray) -> list[tuple[str, BBox, float]]:
        result = self._run(image, detect=True)
        if result.boxes is None or result.txts is None:
            return []
        rows = []
        for box, text, score in zip(result.boxes, result.txts, result.scores, strict=True):
            xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
            rows.append((text, (min(xs), min(ys), max(xs), max(ys)), float(score)))
        return rows


class PdfReader:
    """One open PDF, read by two independent libraries: pdfplumber and PDFium."""

    def __init__(self, data: bytes, images: ImageReader):
        import io

        self._plumber = pdfplumber.open(io.BytesIO(data))
        with PDFIUM_LOCK:
            self._pdfium = pdfium.PdfDocument(data)
        self._images = images
        self._rendered: tuple[int, np.ndarray] | None = None

    def __enter__(self) -> "PdfReader":
        return self

    def __exit__(self, *_: object) -> None:
        self._plumber.close()
        with PDFIUM_LOCK:
            self._pdfium.close()

    @property
    def page_count(self) -> int:
        return len(self._plumber.pages)

    def read(self, number: int) -> PageContent:
        page = self._plumber.pages[number - 1]
        rotation = page.rotation % 360
        turned = rotation in (90, 270)
        dense = self._is_dense(number)
        # Only the visible area counts, and positions are measured from its corner: that is what people see.
        visible = _visible_area(page, rotation)
        if not dense:
            page = page.within_bbox(visible)
        origin = visible[:2]
        across, down = float(visible[2] - visible[0]), float(visible[3] - visible[1])
        content = PageContent(
            number=number,
            width=down if turned else across,
            height=across if turned else down,
            rotation=rotation,
            source="TEXT_LAYER",
            dense=dense,
        )
        if dense:
            words = self._dense_words(content)
            if sum(len(w.text) for w in words) >= 20:
                content.lines = group_lines(words)
            else:
                self._read_scanned(content)
            return content
        words = [
            Word(w["text"], _shift((w["x0"], w["top"], w["x1"], w["bottom"]), origin), float(w["size"]))
            for w in page.extract_words(extra_attrs=["size"], keep_blank_chars=False)
        ]
        if sum(len(w.text) for w in words) >= 20:
            content.lines = group_lines(words)
            _straighten(page)
            tables = page.find_tables()
            # Cropping once for each cell is slow when the page also holds thousands of lines.
            characters = page.filter(lambda shape: shape["object_type"] == "char")
            content.tables = [self._cells(characters, table, origin) for table in tables]
            if _mostly_picture(page):
                self._add_pictured_words(content, words)
        else:
            self._read_scanned(content)
        self._plumber.pages[number - 1].close()
        return content

    def _is_dense(self, number: int) -> bool:
        with PDFIUM_LOCK:
            page = self._pdfium[number - 1]
            count = pdfium_c.FPDFPage_CountObjects(page)
            page.close()
        return count > DENSE_OBJECTS

    def _dense_words(self, content: PageContent) -> list[Word]:
        with PDFIUM_LOCK:
            page = self._pdfium[content.number - 1]
            words = page_words(page, content)
            page.close()
        return words

    @staticmethod
    def _cells(page, table, origin) -> list[list[Cell]]:  # noqa: ANN001
        rows = []
        for row in table.rows:
            cells = []
            for box in row.cells:
                if box is None:
                    cells.append(Cell("", (0, 0, 0, 0), merged=True))
                    continue
                words = page.crop(box, strict=False).extract_words()
                text = " ".join(w["text"] for w in words)
                tight = union([(w["x0"], w["top"], w["x1"], w["bottom"]) for w in words]) if words else box
                cells.append(Cell(text, _shift(tight, origin)))
            rows.append(cells)
        return rows

    def _add_pictured_words(self, content: PageContent, words: list[Word]) -> None:
        """A data sheet pasted as a picture or as outlines under a normal header would otherwise be missed."""
        seen = PageContent(content.number, content.width, content.height, content.rotation, "")
        self._read_scanned(seen)
        read = [w for line in seen.lines for w in line if not any(_touch(w.box, t.box) for t in words)]
        if not any(any(c.isdigit() for c in w.text) for w in read):
            return
        content.pictures = [w.box for w in read]
        content.lines = group_lines([*words, *read])

    def _read_scanned(self, content: PageContent) -> None:
        image = self._image(content.number)
        found = self._images.read_page(image)
        scale = image.shape[1] / (content.height if content.rotation in (90, 270) else content.width)
        content.source = "OCR" if found else "NONE"
        words: list[Word] = []
        for text, box, _score in found:
            x0, top, x1, bottom = (v / scale for v in box)
            per_char, cursor = (x1 - x0) / max(len(text), 1), 0
            for part in text.split():
                start = text.index(part, cursor)
                cursor = start + len(part)
                words.append(Word(part, (x0 + start * per_char, top, x0 + cursor * per_char, bottom), bottom - top))
        content.lines = group_lines(words)
        if found:
            content.confidence = round(min(score for *_, score in found), 3)

    def _image(self, number: int) -> np.ndarray:
        if self._rendered is None or self._rendered[0] != number:
            with PDFIUM_LOCK:
                page = self._pdfium[number - 1]
                # Very large drawing sheets are rendered smaller so one page cannot exhaust memory.
                scale = min(RENDER_SCALE, 9000 / max(page.get_size()))
                bitmap = page.render(scale=scale)
                image = bitmap.to_numpy().copy()
                page.close()
            self._rendered = (number, image)
        return self._rendered[1]

    # --- second readings, used for verification ---

    def text_in(self, number: int, box: BBox) -> str:
        """PDFium's text for an unrotated top-left box."""
        with PDFIUM_LOCK:
            page = self._pdfium[number - 1]
            crop, media = page.get_cropbox(), page.get_mediabox()
            left, top = max(crop[0], media[0]), min(crop[3], media[3])
            textpage = page.get_textpage()
            text = textpage.get_text_bounded(left + box[0] - 1, top - box[3] - 1, left + box[2] + 1, top - box[1] + 1)
            textpage.close()
            page.close()
        return text

    def image_text_in(self, page: PageContent, displayed: BBox) -> str:
        """OCR of the rendered pixels inside a displayed box."""
        image = self._image(page.number)
        displayed_width = page.height if page.rotation in (90, 270) else page.width
        scale = image.shape[1] / displayed_width
        x0, top, x1, bottom = displayed
        pad_x, pad_y = 4, 2
        crop = image[
            max(0, int((top - pad_y) * scale)) : int((bottom + pad_y) * scale),
            max(0, int((x0 - pad_x) * scale)) : int((x1 + pad_x) * scale),
        ]
        return self._images.read_line(crop) if crop.size else ""


def page_words(page, content: PageContent) -> list[Word]:  # noqa: ANN001
    """The page's words from PDFium, which reads text without building every shape. The caller holds the lock."""
    words: list[Word] = []
    letters, boxes, spaced = "", [], False  # spaced: a space is printed before the current word

    def finish() -> None:
        nonlocal letters, boxes, spaced
        if letters:
            box = _unrotated_to_displayed(union(boxes), content)
            if box[2] > 0 and box[3] > 0 and box[0] < content.shown_width and box[1] < content.shown_height:
                # PDFium starts a new line inside some tags, as in UH / - / 5 / -01.
                if words and not spaced and _continues(words[-1].box, box):
                    box, letters = union([words[-1].box, box]), words.pop().text + letters
                words.append(Word(letters, box, box[3] - box[1]))
            spaced = False
        letters, boxes = "", []

    crop, media = page.get_cropbox(), page.get_mediabox()
    left, top = max(crop[0], media[0]), min(crop[3], media[3])
    textpage = page.get_textpage()
    x0, x1, y0, y1 = c_double(), c_double(), c_double(), c_double()
    for index in range(textpage.count_chars()):
        char = chr(pdfium_c.FPDFText_GetUnicode(textpage, index))
        if char.isspace() or not char.isprintable():
            finish()
            spaced = spaced or (char.isspace() and char not in "\r\n")
            continue
        pdfium_c.FPDFText_GetCharBox(textpage, index, x0, x1, y0, y1)
        letters += char
        boxes.append((x0.value - left, top - y1.value, x1.value - left, top - y0.value))
    finish()
    textpage.close()
    return words


def _continues(left: BBox, right: BBox) -> bool:
    """Whether two pieces of text touch, so that no space can be between them."""
    height = max(left[3] - left[1], right[3] - right[1])
    level = abs((left[1] + left[3]) - (right[1] + right[3])) / 2 <= 0.35 * height
    return level and -0.1 * height <= right[0] - left[2] <= 0.3 * height


def _visible_area(page, rotation: int) -> BBox:  # noqa: ANN001
    """The CropBox in the coordinates pdfplumber uses for text. Its own `cropbox` ignores the turn direction."""
    media, crop = page.page_obj.mediabox, page.page_obj.cropbox or page.page_obj.mediabox
    mx0, my0, mx1, my1 = (
        min(media[0], media[2]),
        min(media[1], media[3]),
        max(media[0], media[2]),
        max(media[1], media[3]),
    )
    left, right = max(0, min(crop[0], crop[2]) - mx0), max(0, mx1 - max(crop[0], crop[2]))
    lower, upper = max(0, min(crop[1], crop[3]) - my0), max(0, my1 - max(crop[1], crop[3]))
    # Margins (left, top, right, bottom) once the page is turned clockwise for display.
    trim = {
        0: (left, upper, right, lower),
        90: (lower, left, upper, right),
        180: (right, lower, left, upper),
        270: (upper, right, lower, left),
    }[rotation]
    x0, top, x1, bottom = page.bbox
    area = (x0 + trim[0], top + trim[1], x1 - trim[2], bottom - trim[3])
    return area if area[2] > area[0] and area[3] > area[1] else page.bbox


def _unrotated_to_displayed(box: BBox, content: PageContent) -> BBox:
    """The turn back is the turn by the remaining angle, on the page as displayed."""
    return displayed_to_unrotated(box, (360 - content.rotation) % 360, content.shown_width, content.shown_height)


def _mostly_picture(page) -> bool:  # noqa: ANN001
    """Few words, and a large picture or text drawn as thousands of outlines."""
    if len(page.chars) >= FEW_CHARACTERS:
        return False
    area = sum((i["x1"] - i["x0"]) * (i["bottom"] - i["top"]) for i in page.images)
    return len(page.curves) >= OUTLINES or area >= 0.15 * float(page.width * page.height)


def _touch(a: BBox, b: BBox) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _shift(box: BBox, origin: tuple[float, float]) -> BBox:
    return box[0] - origin[0], box[1] - origin[1], box[2] - origin[0], box[3] - origin[1]


def _straighten(page) -> None:  # noqa: ANN001
    """Rotating a page leaves tiny rounding noise in ruling lines, and then tables are not recognized."""
    for shape in (*page.lines, *page.rects):
        for side in ("x0", "x1", "top", "bottom", "y0", "y1"):
            shape[side] = round(shape[side], 2)


def group_lines(words: list[Word]) -> list[list[Word]]:
    """Group words that share a baseline, top to bottom, then left to right."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0])):
        middle = (word.box[1] + word.box[3]) / 2
        if lines:
            last = lines[-1][-1].box
            if abs((last[1] + last[3]) / 2 - middle) <= max(2.0, (last[3] - last[1]) * 0.4):
                lines[-1].append(word)
                continue
        lines.append([word])
    return [sorted(line, key=lambda w: w.box[0]) for line in lines]
