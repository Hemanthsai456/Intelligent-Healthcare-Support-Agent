"""Chunking for policy documents (Denial Explanation Assistant, Phase 3).

Policies are quoted by clause, so a chunk has to be a place someone can look up: it stays inside one section and one
page, keeps a numbered clause and a list whole, and keeps a table's rows readable on their own. A table row is stored
as "Column: value | Column: value", because a row without its header means nothing. Packing, sentence splitting and
overlap are the existing chunker's."""

from __future__ import annotations

import re
from pathlib import Path

from app.rag.chunking import Chunk, _Para, normalize, pack
from app.rag.errors import IngestionError
from app.rag.extract import MAX_SOURCE_BYTES, MIN_TEXT_CHARS, Page, extract, source_type_for

POLICY_CHUNKER_VERSION = "policy-clauses-tables-v1"

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_NUMBERED_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.?\s+([A-Z][^\n.;:]{2,80})$")
_LIST_ITEM = re.compile(r"^(?:[-*•]|\(?[a-z0-9]{1,2}[.)])\s+")
_CLAUSE = re.compile(r"^\d{1,2}(?:\.\d{1,2})+\.?\s+\S")
_TABLE_RULE = re.compile(r"^\|?[\s:|-]+\|[\s:|-]*$")


def policy_fingerprint(chunk_words: int, overlap_words: int) -> str:
    return f"{POLICY_CHUNKER_VERSION};words={chunk_words};overlap={overlap_words}"


def extract_policy(path: Path) -> list[Page]:
    """Like `extract`, but a table on a PDF page comes out as a Markdown table instead of loose cells."""
    if source_type_for(path) != "pdf":
        return extract(path)
    import pymupdf

    data = path.read_bytes()
    if len(data) > MAX_SOURCE_BYTES:
        raise IngestionError("FILE_TOO_LARGE")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:  # corrupt or not a PDF
        raise IngestionError("PDF_PARSE_ERROR") from None
    pages = []
    with doc:
        if doc.needs_pass or doc.is_encrypted:
            raise IngestionError("PDF_ENCRYPTED")
        for number, page in enumerate(doc.pages(), start=1):
            tables = [(pymupdf.Rect(t.bbox), [[page.get_textbox(cell) if cell else "" for cell in row.cells]
                                              for row in t.rows]) for t in page.find_tables().tables]
            parts = [(rect.y0, _markdown_table(rows)) for rect, rows in tables]
            for x0, y0, x1, y1, text, _, kind in page.get_text("blocks"):
                box = pymupdf.Rect(x0, y0, x1, y1)
                if kind == 0 and not any(rect.intersects(box) for rect, _ in tables):
                    parts.append((y0, text.strip()))
            pages.append(Page("\n\n".join(t for _, t in sorted(parts, key=lambda p: p[0]) if t), number))
    if sum(len(" ".join(p.text.split())) for p in pages) < MIN_TEXT_CHARS:
        raise IngestionError("NO_TEXT_LAYER")
    return pages


def _markdown_table(rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(" ".join(c.split()) for c in row) + " |" for row in rows]
    return "\n".join([lines[0], "|" + "---|" * len(rows[0]), *lines[1:]]) if lines else ""


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table_rows(lines: list[str]) -> list[str]:
    header, body = _cells(lines[0]), [line for line in lines[1:] if not _TABLE_RULE.match(line)]
    return [" | ".join(f"{h}: {c}" for h, c in zip(header, _cells(line), strict=False) if c) for line in body]


def _unwrap(block: str) -> str:
    """One line per paragraph or list item; PDF text breaks lines at the page margin."""
    out: list[str] = []
    for line in block.split("\n"):
        if out and not (_LIST_ITEM.match(line) or _CLAUSE.match(line)):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return "\n".join(out)


def _paragraphs(pages: list[Page], *, chunk_words: int) -> list[_Para]:
    paras: list[_Para] = []
    path: list[str] = []
    offset = 0
    for page in pages:
        for block in normalize(page.text).split("\n\n"):
            start = offset
            offset += len(block) + 2
            lines = [line for line in block.split("\n") if line]
            while lines:
                md, numbered = _MD_HEADING.match(lines[0]), _NUMBERED_HEADING.match(lines[0])
                if numbered and len(lines) > 1 and not (_CLAUSE.match(lines[1]) or _LIST_ITEM.match(lines[1])):
                    numbered = None  # the first line of a clause that wraps, not a heading
                if md:
                    path = [*path[: len(md.group(1)) - 1], md.group(2)]
                elif numbered:
                    # the document title keeps the first place; "2" is one level below it, "2.1" two
                    path = [*path[: 1 + numbered.group(1).count(".")], lines[0]]
                elif not paras and not path and page.number == 1:
                    path = [" ".join(lines)]  # the title line of a PDF
                    lines = []
                    break
                else:
                    break
                lines = lines[1:]
            if not lines:
                continue
            heading = " > ".join(path[1:] or path) or None
            table = len(lines) > 1 and lines[0].startswith("|") and _TABLE_RULE.match(lines[1])
            texts = _group_rows(_table_rows(lines), chunk_words) if table else [_unwrap("\n".join(lines))]
            for text in texts:
                previous = paras[-1] if paras else None
                # a list belongs to the sentence that introduces it
                if (previous and previous.heading == heading and previous.page == page.number
                        and previous.text.endswith(":") and (table or _LIST_ITEM.match(text))):
                    previous.text, previous.end = f"{previous.text}\n{text}", start + len(block)
                else:
                    paras.append(_Para(text, heading, page.number, start, start + max(len(block), 1)))
    return paras


def _group_rows(rows: list[str], limit: int) -> list[str]:
    out: list[list[str]] = []
    for row in rows:
        if out and len(" ".join([*out[-1], row]).split()) <= limit:
            out[-1].append(row)
        else:
            out.append([row])
    return ["\n".join(group) for group in out]


def chunk_policy(pages: list[Page], *, chunk_words: int, overlap_words: int) -> list[Chunk]:
    return pack(_paragraphs(pages, chunk_words=chunk_words), chunk_words=chunk_words, overlap_words=overlap_words)


def statements(text: str) -> list[str]:
    """The sentences of a chunk that can be checked on their own: a table row is one, and a list item is read together
    with the sentence that introduces it."""
    out: list[str] = []
    lead = ""
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if _LIST_ITEM.match(line) and not _CLAUSE.match(line):
            out.append(f"{lead} {_LIST_ITEM.sub('', line)}".strip())
            continue
        if " | " in line:
            out.append(line)
            continue
        sentences = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", line) if s]
        lead = sentences[-1] if sentences[-1].endswith(":") else ""
        out += sentences
    return out
