"""Page coordinates.

Stored boxes are [x0, top, x1, bottom] in PDF points on the visible page area (the PDF's
CropBox) *before* rotation, origin top left.
pdfplumber reports boxes on the page as displayed, so they are converted once, here.
"""

BBox = tuple[float, float, float, float]


def displayed_to_unrotated(box: BBox, rotation: int, width: float, height: float) -> BBox:
    """`width` and `height` are the unrotated page size."""

    def point(x: float, y: float) -> tuple[float, float]:
        match rotation % 360:
            case 0:
                return x, y
            case 90:
                return y, height - x
            case 180:
                return width - x, height - y
            case 270:
                return width - y, x
        raise ValueError(f"Unsupported page rotation: {rotation}")

    (ax, ay), (bx, by) = point(box[0], box[1]), point(box[2], box[3])
    x0, x1 = sorted((ax, bx))
    top, bottom = sorted((ay, by))
    return round(x0, 2), round(top, 2), round(x1, 2), round(bottom, 2)


def union(boxes: list[BBox]) -> BBox:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )
