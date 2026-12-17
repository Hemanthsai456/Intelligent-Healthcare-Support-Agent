"""Policy change comparison (IHSA 2.0 Phase 5, prototype): what changed between two versions of a plan
document, and which documentation requirements sit in the changed text.

Pure functions over section text. Sections are matched by heading; inside a changed section the text is
split into statements (sentences and list items) and compared with difflib, so a reviewer sees removed,
added and reworded statements. Nothing here decides what a change means: it lists candidates for a
person to review. The comparison is lexical, so a reworded statement with the same meaning still shows
as a change, and a change in a table or an image wouldn't be seen.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_SPACE = re.compile(r"\s+")
_VERSION_LABEL = re.compile(r"\(\s*version\s+[\w.]+\s*\)|\bv\d+(?:\.\d+)*\b", re.I)
INTRO = "(Introduction)"
REWORD_MIN_RATIO = 0.5  # below this, an old and a new statement are a removal and an addition


@dataclass(frozen=True)
class Section:
    heading: str | None
    text: str


@dataclass
class StatementChange:
    op: str  # REMOVED | ADDED | REWORDED
    before: str | None = None
    after: str | None = None


@dataclass
class SectionChange:
    heading: str
    status: str  # ADDED | REMOVED | CHANGED | UNCHANGED
    changes: list[StatementChange] = field(default_factory=list)


@dataclass
class RequirementImpact:
    requirement_code: str
    procedure_code: str
    description: str
    status: str  # NEW_IN_VERSION | IN_CHANGED_SECTION | UNCHANGED | NOT_FOUND_IN_NEW_VERSION
    section: str | None


def normalize(text: str) -> str:
    return _SPACE.sub(" ", text).strip().lower()


def statements(text: str) -> list[str]:
    out = []
    for part in _SPLIT.split(text):
        part = _BULLET.sub("", part).strip(" \t>")
        if part and not part.startswith("#"):
            out.append(_SPACE.sub(" ", part))
    return out


def _key(heading: str | None) -> str:
    """Headings match across versions ignoring a version label ("Guide (Version 2.0)" = "Guide (Version 1.0)")."""
    return normalize(_VERSION_LABEL.sub("", heading)) if heading else INTRO.lower()


def _merge(sections: list[Section]) -> dict[str, tuple[str, str]]:
    merged: dict[str, tuple[str, str]] = {}
    for s in sections:
        k = _key(s.heading)
        title, text = merged.get(k, (s.heading or INTRO, ""))
        merged[k] = (title, f"{text}\n{s.text}".strip())
    return merged


def diff_statements(old: str, new: str) -> list[StatementChange]:
    a, b = statements(old), statements(new)
    out: list[StatementChange] = []
    matcher = difflib.SequenceMatcher(a=[normalize(x) for x in a], b=[normalize(x) for x in b], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        olds, news = a[i1:i2], b[j1:j2]
        # Pair each removed statement with the most similar added one (if similar enough): a rewording.
        pairs: dict[int, int] = {}
        for oi, o in enumerate(olds):
            scored = [(difflib.SequenceMatcher(a=normalize(o), b=normalize(n)).ratio(), ni)
                      for ni, n in enumerate(news) if ni not in pairs.values()]
            if scored:
                ratio, ni = max(scored)
                if ratio >= REWORD_MIN_RATIO:
                    pairs[oi] = ni
        by_new = {ni: oi for oi, ni in pairs.items()}
        out += [StatementChange("REMOVED", before=o) for oi, o in enumerate(olds) if oi not in pairs]
        for ni, n in enumerate(news):
            if ni in by_new:
                out.append(StatementChange("REWORDED", olds[by_new[ni]], n))
            else:
                out.append(StatementChange("ADDED", after=n))
    return out


def compare(old: list[Section], new: list[Section]) -> list[SectionChange]:
    before, after = _merge(old), _merge(new)
    result: list[SectionChange] = []
    for k, (title, text) in after.items():
        if k not in before:
            result.append(SectionChange(title, "ADDED", [StatementChange("ADDED", after=s) for s in statements(text)]))
            continue
        changes = diff_statements(before[k][1], text)
        result.append(SectionChange(title, "CHANGED" if changes else "UNCHANGED", changes))
    for k, (title, text) in before.items():
        if k not in after:
            result.append(SectionChange(title, "REMOVED",
                                        [StatementChange("REMOVED", before=s) for s in statements(text)]))
    return result


def _section_of(phrase: str, sections: list[Section]) -> str | None:
    p = normalize(phrase)
    for s in sections:
        if p in normalize(s.text):
            return s.heading or INTRO
    return None


def requirement_impact(requirements: list[tuple[str, str, str, str]], old: list[Section], new: list[Section],
                       changes: list[SectionChange]) -> list[RequirementImpact]:
    """requirements: (requirement_code, procedure_code, description, source_phrase). A requirement is
    affected when its source phrase is new in this version or sits in a section that changed."""
    changed = {normalize(c.heading) for c in changes if c.status in ("CHANGED", "ADDED")}
    out = []
    for code, procedure, description, phrase in requirements:
        in_new, in_old = _section_of(phrase, new), _section_of(phrase, old)
        if in_new is None:
            status = "NOT_FOUND_IN_NEW_VERSION"
        elif in_old is None:
            status = "NEW_IN_VERSION"
        elif normalize(in_new) in changed:
            status = "IN_CHANGED_SECTION"
        else:
            status = "UNCHANGED"
        out.append(RequirementImpact(code, procedure, description, status, in_new))
    return out
