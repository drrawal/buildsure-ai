"""Finds what changed between two PDF pages: printed text, and the lines and symbols of a drawing.

Everything here is measured, not guessed: the same two pages always give the same changes. Text comes from the PDF
itself. Lines and symbols come from comparing the two page images, so scanned pages work too.
"""

import hashlib
import threading
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
import pypdfium2 as pdfium

from app.extraction.geometry import BBox, displayed_to_unrotated, union
from app.extraction.reader import PDFIUM_LOCK, PageContent, Word, page_words

METHOD = "1"  # part of every change's key: a new method starts with nothing checked
MAX_SIDE = 4000  # pixels; a 36 x 24 inch sheet keeps about 110 dots per inch
MAX_SCALE = 2.5
DARK = 190  # grey level below which a pixel counts as drawn
TOLERANCE = 2  # pixels a line may wander before it counts as changed
JOIN = 6.0  # points; closer marks belong to one change
SMALLEST = 3.0  # points
MAX_REGIONS = 200
COLOURS = {"old": (38, 38, 220), "new": (74, 163, 22), "same": (170, 160, 150)}  # blue, green, red order

Kind = Literal["ADDED", "REMOVED", "CHANGED", "MOVED"]


@dataclass(frozen=True)
class Change:
    kind: Kind
    group: Literal["TEXT", "DRAWING"]
    old_text: str = ""
    new_text: str = ""
    old_box: BBox | None = None  # points, unrotated, like every stored box
    new_box: BBox | None = None


@dataclass(frozen=True)
class PageDiff:
    changes: list[Change]
    left_out: int  # small regions beyond the limit
    has_text: tuple[bool, bool]
    same_size: bool
    marks: dict[str, bytes]  # PNG pictures: old, new, overlay


@dataclass
class _Side:
    content: PageContent
    words: list[Word]
    ink: np.ndarray


@dataclass(frozen=True)
class _Phrase:
    text: str
    box: BBox
    size: float


def _read(data: bytes, number: int, scale: float | None) -> tuple[_Side, float]:
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[number - 1]
            across, down = page.get_size()
            rotation = page.get_rotation() % 360
            turned = rotation in (90, 270)
            content = PageContent(number, down if turned else across, across if turned else down, rotation, "")
            scale = scale or min(MAX_SCALE, MAX_SIDE / max(across, down))
            image = page.render(scale=scale, grayscale=True).to_numpy().copy()
            words = page_words(page, content)
            page.close()
        finally:
            pdf.close()
    if image.ndim == 3:
        image = image[:, :, 0]
    return _Side(content, words, image < DARK), scale


def _pad(ink: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    padded = np.zeros(shape, dtype=bool)
    padded[: ink.shape[0], : ink.shape[1]] = ink
    return padded


def _move(ink: np.ndarray, dx: int, dy: int) -> np.ndarray:
    height, width = ink.shape
    moved = np.zeros_like(ink)
    moved[max(0, dy) : height + min(0, dy), max(0, dx) : width + min(0, dx)] = ink[
        max(0, -dy) : height - max(0, dy), max(0, -dx) : width - max(0, dx)
    ]
    return moved


def _offset(old: np.ndarray, new: np.ndarray) -> tuple[int, int]:
    """How far the whole sheet moved, in pixels. Exports often shift everything by a little."""
    if not old.any() or not new.any():
        return 0, 0
    step = 4
    small = (old.shape[1] // step, old.shape[0] // step)
    coarse = [cv2.resize(i.astype(np.float32), small, interpolation=cv2.INTER_AREA) for i in (old, new)]
    (dx, dy), _ = cv2.phaseCorrelate(*coarse)
    dx, dy = round(dx * step), round(dy * step)
    limit = max(old.shape) // 20
    if max(abs(dx), abs(dy)) > limit:
        return 0, 0
    thin = old[::2, ::2], new[::2, ::2]
    still = np.count_nonzero(thin[0] & thin[1])
    best = (still * 1.1, 0, 0)  # moving must clearly help
    for y in range(dy // 2 - 3, dy // 2 + 4):
        for x in range(dx // 2 - 3, dx // 2 + 4):
            score = np.count_nonzero(_move(thin[0], x, y) & thin[1])
            if score > best[0]:
                best = (score, x * 2, y * 2)
    return best[1], best[2]


def _shift(box: BBox, dx: float, dy: float) -> BBox:
    return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy


def _grow(box: BBox, x: float, y: float) -> BBox:
    return box[0] - x, box[1] - y, box[2] + x, box[3] + y


def _overlap(a: BBox, b: BBox) -> float:
    """Shared area, as a share of the smaller box."""
    width, height = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / max(1e-6, min((c[2] - c[0]) * (c[3] - c[1]) for c in (a, b)))


# --- Text -----------------------------------------------------------------------------------------


def _unmatched(old: list[Word], new: list[Word]) -> tuple[list[bool], list[bool]]:
    """Marks the words that are not printed in the same place on the other page."""
    places: dict[str, list[int]] = defaultdict(list)
    for index, word in enumerate(new):
        places[word.text].append(index)
    left, right = [True] * len(old), [True] * len(new)
    for index, word in enumerate(old):
        near = max(3.0, 0.4 * word.size)
        for other in places[word.text]:
            box = new[other].box
            if right[other] and abs(box[0] - word.box[0]) <= near and abs(box[1] - word.box[1]) <= near:
                left[index] = right[other] = False
                break
    return left, right


def _phrases(words: list[Word], wanted: list[bool]) -> list[_Phrase]:
    """Joins neighbouring words, so a changed sentence is one change."""
    groups: list[list[Word]] = []
    previous = None
    for word, take in zip(words, wanted, strict=True):
        if not take:
            previous = None
            continue
        height = max(word.size, 1.0)
        joins = (
            previous is not None
            and min(previous.box[3], word.box[3]) - max(previous.box[1], word.box[1]) > 0.4 * height
            and -height < word.box[0] - previous.box[2] < 0.8 * height
        )
        if joins:
            groups[-1].append(word)
        else:
            groups.append([word])
        previous = word
    return [_Phrase(" ".join(w.text for w in g), union([w.box for w in g]), max(w.size for w in g)) for g in groups]


def _moved(old: list[_Phrase], new: list[_Phrase]) -> list[tuple[int, int]]:
    """Pairs text that only moved.

    Two swapped numbers look like two moves, and that must never be reported as harmless. So text counts as moved only
    when its neighbours moved the same way, or when nothing else took its place.
    """
    places: dict[str, list[int]] = defaultdict(list)
    for index, phrase in enumerate(new):
        places[phrase.text].append(index)
    pairs = []
    for i, phrase in enumerate(old):
        for j in places[phrase.text][:100]:
            way = round(new[j].box[0] - phrase.box[0]), round(new[j].box[1] - phrase.box[1])
            pairs.append((i, j, way))
    ways = Counter(way for *_, way in pairs)
    support = {w: sum(ways[w[0] + x, w[1] + y] for x in (-1, 0, 1) for y in (-1, 0, 1)) for w in ways}
    pairs.sort(key=lambda p: (-support[p[2]], abs(p[2][0]) + abs(p[2][1])))
    left, right, found = set(), set(), []
    for i, j, way in pairs:
        if i in left or j in right:
            continue
        free = not any(_overlap(old[i].box, n.box) for n in new) and not any(_overlap(new[j].box, o.box) for o in old)
        if support[way] >= 4 or free:
            left.add(i)
            right.add(j)
            found.append((i, j))
    return found


def _text_changes(old: list[_Phrase], new: list[_Phrase]) -> list[tuple[Kind, _Phrase | None, _Phrase | None]]:
    moved = _moved(old, new)
    found: list[tuple[Kind, _Phrase | None, _Phrase | None]] = [("MOVED", old[i], new[j]) for i, j in moved]
    left = [p for i, p in enumerate(old) if i not in {m[0] for m in moved}]
    right = [p for j, p in enumerate(new) if j not in {m[1] for m in moved}]
    near = []
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            share = _overlap(_grow(a.box, 0.5 * a.size, 0.1 * a.size), b.box)
            if share > 0.2:
                near.append((share, i, j))
    used_left, used_right = set(), set()
    for _, i, j in sorted(near, reverse=True):
        if i not in used_left and j not in used_right:
            used_left.add(i)
            used_right.add(j)
            found.append(("CHANGED", left[i], right[j]))
    found += [("REMOVED", p, None) for i, p in enumerate(left) if i not in used_left]
    found += [("ADDED", None, p) for j, p in enumerate(right) if j not in used_right]
    return found


# --- Lines and symbols ----------------------------------------------------------------------------


def _without_text(ink: np.ndarray, words: list[Word], scale: float) -> np.ndarray:
    clean = ink.copy()
    for word in words:
        x0, top, x1, bottom = (v * scale for v in _grow(word.box, 1, 1))
        clean[max(0, int(top)) : int(bottom) + 1, max(0, int(x0)) : int(x1) + 1] = False
    return clean


def _dilate(ink: np.ndarray, by: int) -> np.ndarray:
    return cv2.dilate(ink.astype(np.uint8), np.ones((2 * by + 1, 2 * by + 1), np.uint8)).astype(bool)


def _regions(ink: np.ndarray, scale: float) -> tuple[list[BBox], np.ndarray]:
    """Boxes in points around connected marks, and the ink that belongs to them."""
    if not ink.any():
        return [], ink
    _, labels = cv2.connectedComponents(_dilate(ink, max(1, round(JOIN * scale / 2))).astype(np.uint8))
    ys, xs = np.nonzero(ink)
    owner = labels[ys, xs]
    count = int(labels.max()) + 1
    x0, y0 = np.full(count, ink.shape[1]), np.full(count, ink.shape[0])
    x1, y1 = np.zeros(count, int), np.zeros(count, int)
    np.minimum.at(x0, owner, xs)
    np.minimum.at(y0, owner, ys)
    np.maximum.at(x1, owner, xs)
    np.maximum.at(y1, owner, ys)
    amount = np.bincount(owner, minlength=count)
    keep = (np.maximum(x1 - x0, y1 - y0) >= SMALLEST * scale) & (amount >= 8)
    keep[0] = False
    kept = np.zeros_like(ink)
    chosen = keep[owner]
    kept[ys[chosen], xs[chosen]] = True
    boxes = [(x0[n] / scale, y0[n] / scale, (x1[n] + 1) / scale, (y1[n] + 1) / scale) for n in np.flatnonzero(keep)]
    return [tuple(float(v) for v in b) for b in boxes], kept


def _pair(old: list[BBox], new: list[BBox]) -> list[tuple[Kind, BBox | None, BBox | None]]:
    """A mark replaced by another in the same place is one change."""
    near = sorted(
        ((s, i, j) for i, a in enumerate(old) for j, b in enumerate(new) if (s := _overlap(a, b)) > 0.3), reverse=True
    )
    left, right, found = set(), set(), []
    for _, i, j in near:
        if i not in left and j not in right:
            left.add(i)
            right.add(j)
            found.append(("CHANGED", old[i], new[j]))
    found += [("REMOVED", b, None) for i, b in enumerate(old) if i not in left]
    found += [("ADDED", None, b) for j, b in enumerate(new) if j not in right]
    return found


def _area(change: tuple) -> float:
    return max((b[2] - b[0]) * (b[3] - b[1]) for b in change[1:] if b)


# --- Pictures -------------------------------------------------------------------------------------


def _png(layers: list[tuple[np.ndarray, tuple[int, int, int]]], shape: tuple[int, int], *, solid: bool) -> bytes:
    picture = np.full((*shape, 4), 255 if solid else 0, dtype=np.uint8)
    for ink, colour in layers:
        picture[ink[: shape[0], : shape[1]]] = (*colour, 255)
    return cv2.imencode(".png", picture, [cv2.IMWRITE_PNG_COMPRESSION, 3])[1].tobytes()


def _inside(ink: np.ndarray, phrases: list[_Phrase], scale: float) -> np.ndarray:
    chosen = np.zeros_like(ink)
    for phrase in phrases:
        x0, top, x1, bottom = (v * scale for v in _grow(phrase.box, 1, 1))
        area = slice(max(0, int(top)), int(bottom) + 1), slice(max(0, int(x0)), int(x1) + 1)
        chosen[area] = ink[area]
    return chosen


# --- The comparison -------------------------------------------------------------------------------


def compare_pages(old_pdf: bytes, new_pdf: bytes, old_page: int, new_page: int) -> PageDiff:
    old, scale = _read(old_pdf, old_page, None)
    new, _ = _read(new_pdf, new_page, scale)
    sizes = old.ink.shape, new.ink.shape
    shape = max(s[0] for s in sizes), max(s[1] for s in sizes)
    before, after = _pad(old.ink, shape), _pad(new.ink, shape)
    dx, dy = _offset(before, after)
    before = _move(before, dx, dy)
    move_x, move_y = dx / scale, dy / scale
    old_words = [Word(w.text, _shift(w.box, move_x, move_y), w.size) for w in old.words]

    texts = _text_changes(
        *(_phrases(w, u) for w, u in zip((old_words, new.words), _unmatched(old_words, new.words), strict=True))
    )
    removed = _without_text(before, old_words, scale) & ~_dilate(after, TOLERANCE)
    added = _without_text(after, new.words, scale) & ~_dilate(before, TOLERANCE)
    (old_boxes, removed), (new_boxes, added) = _regions(removed, scale), _regions(added, scale)
    shapes = sorted(_pair(old_boxes, new_boxes), key=_area, reverse=True)

    def place(box: BBox | None, side: _Side) -> BBox | None:
        if box is None:
            return None
        if side is old:
            box = _shift(box, -move_x, -move_y)
        c = side.content
        return displayed_to_unrotated(box, c.rotation, c.width, c.height)

    changes = [
        Change(kind, "TEXT", a.text if a else "", b.text if b else "",
               place(a and a.box, old), place(b and b.box, new))
        for kind, a, b in texts
    ]  # fmt: skip
    changes += [Change(k, "DRAWING", old_box=place(a, old), new_box=place(b, new)) for k, a, b in shapes[:MAX_REGIONS]]
    changes.sort(key=lambda c: (c.kind == "MOVED", c.group == "DRAWING", *(c.new_box or c.old_box)[1::-1]))

    real = [t for t in texts if t[0] != "MOVED"]
    gone = removed | _inside(before, [a for _, a, _ in real if a], scale)
    fresh = added | _inside(after, [b for _, _, b in real if b], scale)
    marks = {
        "old": _png([(_move(gone, -dx, -dy), COLOURS["old"])], sizes[0], solid=False),
        "new": _png([(fresh, COLOURS["new"])], sizes[1], solid=False),
        "overlay": _png(
            [(before | after, COLOURS["same"]), (gone, COLOURS["old"]), (fresh, COLOURS["new"])], shape, solid=True
        ),
    }
    return PageDiff(
        changes, max(0, len(shapes) - MAX_REGIONS), (bool(old.words), bool(new.words)), sizes[0] == sizes[1], marks
    )


def change_key(change: Change, old_page: int, new_page: int) -> str:
    """Names one change. The same files always give the same key, so a check stays with its change."""
    boxes = [[round(v) for v in b] if b else None for b in (change.old_box, change.new_box)]
    parts = (METHOD, old_page, new_page, change.group, change.kind, change.old_text, change.new_text, boxes)
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:24]


_cache: OrderedDict[tuple[str, str, int, int], PageDiff] = OrderedDict()
_lock = threading.Lock()  # one comparison at a time: each needs a few hundred megabytes


def cached(old_id: str, new_id: str, old_page: int, new_page: int, load) -> PageDiff:  # noqa: ANN001
    """Stored files never change, so a comparison can be kept. The caller checks access first, every time."""
    key = old_id, new_id, old_page, new_page
    with _lock:
        if key not in _cache:
            _cache[key] = compare_pages(load(old_id), load(new_id), old_page, new_page)
        _cache.move_to_end(key)
        while len(_cache) > 12:
            _cache.popitem(last=False)
        return _cache[key]


def forget(revision_ids: list[str]) -> None:
    with _lock:
        for key in [k for k in _cache if k[0] in revision_ids or k[1] in revision_ids]:
            del _cache[key]


# --- Which page belongs to which ------------------------------------------------------------------


def pair_pages(old: list[str], new: list[str]) -> list[tuple[int | None, int | None]]:
    """Matches pages by their text, in order, so an inserted sheet does not shift every later page."""
    a, b = [set(t.split()) for t in old], [set(t.split()) for t in new]

    def alike(i: int, j: int) -> float:
        if not a[i] and not b[j]:
            return 0.5 if i == j else 0.3  # scanned pages: only the position is known
        return len(a[i] & b[j]) / len(a[i] | b[j]) + (0.01 if i == j else 0)

    rows, columns = len(a), len(b)
    if rows * columns > 250_000:  # very long documents: by page number
        return [(n if n <= rows else None, n if n <= columns else None) for n in range(1, max(rows, columns) + 1)]
    best = np.zeros((rows + 1, columns + 1))
    match = np.zeros((rows, columns))
    for i in range(rows):
        for j in range(columns):
            score = alike(i, j)
            match[i, j] = score if score >= 0.25 else -1
            best[i + 1, j + 1] = max(best[i, j + 1], best[i + 1, j], best[i, j] + match[i, j])
    pairs: list[tuple[int | None, int | None]] = []
    i, j = rows, columns
    while i or j:
        if i and j and match[i - 1, j - 1] > 0 and best[i, j] == best[i - 1, j - 1] + match[i - 1, j - 1]:
            pairs.append((i, j))
            i, j = i - 1, j - 1
        elif j and best[i, j] == best[i, j - 1]:
            pairs.append((None, j))
            j -= 1
        else:
            pairs.append((i, None))
            i -= 1
    return pairs[::-1]
