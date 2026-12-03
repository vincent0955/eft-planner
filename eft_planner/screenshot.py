"""Read quest names (and the map column) from a screenshot of the in-game task list."""

from pathlib import Path

_engine = None


def _get_engine():
    """RapidOCR: the current `rapidocr` package, or the older `rapidocr_onnxruntime`."""
    global _engine
    if _engine is None:
        try:
            from rapidocr import RapidOCR
        except ImportError:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except ImportError as exc:
                raise SystemExit(
                    "OCR needs the rapidocr package: pip install -r requirements.txt\n"
                    "(or skip the screenshot and pass quest names with --names)"
                ) from exc
        _engine = RapidOCR()
    return _engine


def _ocr(path):
    """Return [(box, text, confidence)] from either RapidOCR API version."""
    result = _get_engine()(str(path))
    if hasattr(result, "txts"):  # rapidocr >= 2: RapidOCROutput object
        if result.txts is None:
            return []
        return list(zip(result.boxes.tolist(), result.txts, result.scores))
    result, _ = result  # rapidocr_onnxruntime: (list, timings)
    return result or []


def read_text_boxes(image_path):
    """Return [(text, x, y_center, height, confidence)] for every text box OCR finds."""
    path = Path(image_path)
    if not path.exists():
        raise SystemExit(f"Screenshot not found: {path}")
    boxes = []
    for box, text, conf in _ocr(path):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        boxes.append((text.strip(), min(xs), (min(ys) + max(ys)) / 2, max(ys) - min(ys), float(conf)))
    return boxes


def group_rows(boxes):
    """Group text boxes into rows by vertical position (task list rows are evenly spaced)."""
    rows = []
    for box in sorted(boxes, key=lambda b: b[2]):
        if rows and abs(rows[-1][0][2] - box[2]) <= max(box[3], rows[-1][0][3]) * 0.8:
            rows[-1].append(box)
        else:
            rows.append([box])
    return [sorted(r, key=lambda b: b[1]) for r in rows]
