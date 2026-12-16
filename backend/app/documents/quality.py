"""Document quality checks (IHSA 2.0 Phase 3).

Each check returns PASS, WARN or FAIL with a short reason, so a person can see why a document may need a
better copy. The image checks are simple, documented heuristics (pixel size, edge variance, ink at the
border), not a trained quality model; their thresholds are engineering settings to be tuned on real
scans. Only check results are stored, never document text or pixels.

Checks:
- FILE_READABLE: the file could be opened (a file that can't be parsed already fails the job).
- BLANK_PAGES: pages with no text that aren't OCR failures.
- UNREADABLE_PAGES: pages that couldn't be read (OCR missing, failed or low quality).
- HANDWRITING: share of handwritten pages and of words read with low confidence.
- LOW_RESOLUTION / BLUR / CROPPED: for photo and scan uploads (PNG/JPEG).
- DUPLICATE_CONTENT: the same text as another of the owner's current uploads (a different file with the
  same words, e.g. a re-saved copy). Byte-identical files are already de-duplicated at upload."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageStat

from app.documents.extraction import PageText

MIN_SHORT_SIDE_PX = 600  # below this a phone photo of a page is usually too small to read reliably
MIN_EDGE_VARIANCE = 60.0  # edge variance; on a synthetic printed page sharp ≈ 2200, Gaussian blur r=2 ≈ 7
CROPPED_BORDER_INK = 0.25  # share of dark pixels in the outer border that suggests text was cut off
HANDWRITING_WARN = 0.5

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


@dataclass
class Check:
    code: str
    status: str
    detail: str

    def as_dict(self) -> dict:
        return {"code": self.code, "status": self.status, "detail": self.detail}


def text_fingerprint(pages: list[PageText]) -> str | None:
    """Hash of the normalized text: letters and digits only, lower-cased, so a re-scan or re-saved copy
    matches while any real difference (a reference number, an amount) does not."""
    text = " ".join(p.text for p in pages if p.text)
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < 5:
        return None
    return hashlib.sha256(" ".join(words).encode()).hexdigest()


def _image_checks(data: bytes) -> list[Check]:
    try:
        with Image.open(io.BytesIO(data)) as img:
            gray = img.convert("L")
    except Exception:  # noqa: BLE001 - the upload validator already accepted it; just skip the image checks
        return []
    checks: list[Check] = []
    short = min(gray.size)
    checks.append(Check("LOW_RESOLUTION", WARN if short < MIN_SHORT_SIDE_PX else PASS,
                        f"Image is {gray.size[0]}×{gray.size[1]} px"
                        + (f"; under {MIN_SHORT_SIDE_PX} px on the short side" if short < MIN_SHORT_SIDE_PX else "")))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    # The filter marks the image's own outer pixels as edges, so only the interior is measured.
    edges = edges.crop((2, 2, max(3, edges.size[0] - 2), max(3, edges.size[1] - 2)))
    variance = ImageStat.Stat(edges).var[0]
    checks.append(Check("BLUR", WARN if variance < MIN_EDGE_VARIANCE else PASS,
                        f"Edge variance {variance:.0f}" + (" (looks blurry)" if variance < MIN_EDGE_VARIANCE else "")))
    w, h = gray.size
    band = max(2, int(min(w, h) * 0.02))
    border = [gray.crop(box) for box in ((0, 0, w, band), (0, h - band, w, h), (0, 0, band, h), (w - band, 0, w, h))]
    dark = sum(sum(b.histogram()[:100]) for b in border)  # pixels darker than 100 of 255
    total = sum(b.size[0] * b.size[1] for b in border)
    share = dark / total if total else 0.0
    checks.append(Check("CROPPED", WARN if share > CROPPED_BORDER_INK else PASS,
                        f"{share:.0%} of the border is dark"
                        + (" (the page may be cut off)" if share > CROPPED_BORDER_INK else "")))
    return checks


def run(pages: list[PageText], data: bytes, mime_type: str, duplicate_of: str | None) -> tuple[str, list[Check]]:
    """Returns (overall, checks). overall: GOOD (all pass), NEEDS_ATTENTION (a warning) or POOR (a failure)."""
    checks = [Check("FILE_READABLE", PASS, f"{len(pages)} page(s) opened")]
    blank = [p.page_number for p in pages if not p.text.strip() and p.readable]
    checks.append(Check("BLANK_PAGES", WARN if blank else PASS,
                        f"Blank page(s): {', '.join(map(str, blank))}" if blank else "No blank pages"))
    unreadable = [p.page_number for p in pages if not p.readable]
    status = FAIL if pages and len(unreadable) == len(pages) else (WARN if unreadable else PASS)
    checks.append(Check("UNREADABLE_PAGES", status,
                        f"Couldn't read page(s): {', '.join(map(str, unreadable))}" if unreadable
                        else "Every page was read"))
    handwritten = sum(p.handwritten for p in pages)
    words = sum(len(p.word_confidence) for p in pages)
    unclear = sum(len(p.unclear_words) for p in pages)
    share = handwritten / len(pages) if pages else 0.0
    unclear_share = unclear / words if words else 0.0
    checks.append(Check("HANDWRITING", WARN if share >= HANDWRITING_WARN and unclear_share > 0.1 else PASS,
                        f"{handwritten} of {len(pages)} page(s) handwritten; {unclear} unclear word(s)"
                        if handwritten else "No handwriting detected"))
    if mime_type in ("image/png", "image/jpeg"):
        checks += _image_checks(data)
    checks.append(Check("DUPLICATE_CONTENT", WARN if duplicate_of else PASS,
                        f"Same text as your upload {duplicate_of}" if duplicate_of
                        else "No other upload has the same text"))
    overall = "POOR" if any(c.status == FAIL for c in checks) else (
        "NEEDS_ATTENTION" if any(c.status == WARN for c in checks) else "GOOD")
    return overall, checks
