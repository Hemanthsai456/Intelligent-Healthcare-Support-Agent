"""Page-level text extraction (doc 07 §5.2 steps 2–3).

PDF pages use the PyMuPDF text layer. Only pages with fewer than OCR_MIN_TEXT_CHARS_PER_PAGE
characters, and images, go to OCR (rendered at OCR_DPI). Every page reports how it was read and
whether it was fully readable; extracted text is held in memory only (never persisted)."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field

import pymupdf

from app.core.config import Settings
from app.documents.ocr import OcrEngine, OcrFailedError, OcrTimeoutError, OcrUnavailableError

# Page statuses. READABLE_STATUSES are pages whose full content the pipeline could examine.
OK, EMPTY, PARTIAL, LOW_QUALITY, UNREADABLE = "OK", "EMPTY", "PARTIAL", "LOW_QUALITY", "UNREADABLE"
READABLE_STATUSES = {OK, EMPTY}
_WS = re.compile(r"[ \t ]+")


class JobTimeoutError(Exception):
    pass


class PdfParseError(Exception):
    pass


@dataclass
class PageText:
    page_number: int  # 1-based
    text: str
    method: str | None  # TEXT_LAYER | OCR | None (nothing could be read)
    status: str
    warning: str | None = None
    ocr_confidence: float | None = None
    # Words OCR read below OCR_MIN_WORD_CONFIDENCE, with their confidence (lower-cased keys).
    low_confidence_words: dict[str, float] = field(default_factory=dict)
    word_confidence: dict[str, float] = field(default_factory=dict)
    handwritten: bool = False

    @property
    def readable(self) -> bool:
        return self.status in READABLE_STATUSES

    @property
    def unclear_words(self) -> list[str]:
        """Low-confidence words worth a person's attention; stray punctuation isn't."""
        return sorted(w for w in self.low_confidence_words if any(c.isalnum() for c in w))

    def detail(self) -> dict:
        """Metadata safe to persist (no document text)."""
        return {
            "page_number": self.page_number,
            "method": self.method,
            "status": self.status,
            "char_count": len(self.text),
            "ocr_confidence": round(self.ocr_confidence, 1) if self.ocr_confidence is not None else None,
            "warning": self.warning,
        }


# Many PDFs print "fi" or "fl" as one joined letter; the words have to stay the words a person reads.
_JOINED = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
                         "\ufb05": "st", "\ufb06": "st"})


def normalize(text: str) -> str:
    """Spell out joined letters, collapse runs of spaces and blank lines; keep line breaks (labels start lines)."""
    lines = [_WS.sub(" ", line).strip() for line in text.translate(_JOINED).replace("\r", "\n").split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def extract_pages(data: bytes, mime_type: str, settings: Settings, ocr: OcrEngine, deadline: float) -> list[PageText]:
    if mime_type == "application/pdf":
        return _pdf_pages(data, settings, ocr, deadline)
    return [_ocr_page(1, data, "", settings, ocr, deadline)]


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise JobTimeoutError()
    return left


def _pdf_pages(data: bytes, settings: Settings, ocr: OcrEngine, deadline: float) -> list[PageText]:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001
        raise PdfParseError() from None
    pages: list[PageText] = []
    with doc:
        for index, page in enumerate(doc, start=1):
            _remaining(deadline)
            try:
                native = normalize(page.get_text("text"))
            except Exception:  # noqa: BLE001
                pages.append(PageText(index, "", None, UNREADABLE, "PAGE_PARSE_ERROR"))
                continue
            if len(native) >= settings.ocr_min_text_chars_per_page:
                pages.append(PageText(index, native, "TEXT_LAYER", OK))
                continue
            rect = page.rect
            dpi = settings.ocr_dpi
            est_pixels = (rect.width * dpi / 72.0) * (rect.height * dpi / 72.0)
            max_pixels = settings.max_image_megapixels * 1_000_000
            if est_pixels > max_pixels > 0:
                dpi = max(72, int(dpi * math.sqrt(max_pixels / est_pixels)))
            try:
                png = page.get_pixmap(dpi=dpi).tobytes("png")
            except Exception:  # noqa: BLE001 - a page that can't be drawn is unreadable, not a failed document
                pages.append(PageText(index, native, "TEXT_LAYER" if native else None,
                                      PARTIAL if native else UNREADABLE, "PAGE_PARSE_ERROR"))
                continue
            pages.append(_ocr_page(index, png, native, settings, ocr, deadline))
    return pages


def _ocr_page(number: int, image: bytes, native: str, settings: Settings, ocr: OcrEngine, deadline: float) -> PageText:
    fallback = (native, "TEXT_LAYER", PARTIAL) if native else ("", None, UNREADABLE)
    try:
        result = ocr.recognize(image, timeout=min(settings.ocr_page_timeout_seconds, _remaining(deadline)))
    except OcrUnavailableError:
        return PageText(number, *fallback, warning="OCR_UNAVAILABLE")
    except OcrTimeoutError:
        _remaining(deadline)  # the whole job ran out of time → job TIMEOUT, not a page warning
        return PageText(number, *fallback, warning="OCR_TIMEOUT")
    except OcrFailedError:
        return PageText(number, *fallback, warning="OCR_FAILED")

    text = normalize(result.text)
    if not result.words:
        if native:
            return PageText(number, native, "TEXT_LAYER", PARTIAL, warning="OCR_NO_TEXT")
        return PageText(number, "", "OCR", EMPTY, warning="PAGE_EMPTY")
    words: dict[str, float] = {}
    for w in result.words:
        k = w.text.lower()
        words[k] = min(words[k], w.confidence) if k in words else w.confidence
    low = {t: c for t, c in words.items() if c < settings.ocr_min_word_confidence}
    mean = result.mean_confidence or 0.0
    status = OK if mean >= settings.ocr_min_word_confidence else LOW_QUALITY
    # A confident reading of handwriting can still be the wrong word, so it always needs a person's check.
    warning = "OCR_LOW_CONFIDENCE" if status != OK else "OCR_HANDWRITING_NEEDS_CHECK" if result.handwritten else None
    return PageText(
        number,
        text,
        "OCR",
        status,
        warning=warning,
        ocr_confidence=mean,
        low_confidence_words=low,
        word_confidence=words,
        handwritten=result.handwritten,
    )
