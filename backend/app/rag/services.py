"""Named health services, and whether the evidence is about the service that was asked about.

The extractive generator quotes the passage most similar to the question. When the documents do not cover the
service asked about, the most similar passage is often about a neighbouring one: asked about urgent care, it
quoted the emergency room copay (final_v1 F-039, final_v2 G-040). The answer cited its source, but it was about
the wrong service.

This check stops that: if a question names a service from the list below, and none of the passages found
mentions that service, the question is treated as not covered instead of being answered from the nearest text.

The list follows the service rows of the standard US Summary of Benefits and Coverage form (emergency
transportation, urgent care, hospital stay, mental health, pregnancy, home health, rehabilitation, skilled
nursing, durable medical equipment, hospice, eye and dental care, prescription drugs and so on), plus common
plain words for them. It was written from that form and the Phase 8 failures, not from any held-out item.
(IHSA 2.0 Phase 11.)"""

from __future__ import annotations

import re

# service -> (words that name it in a question, words that show a passage is about it)
_SERVICES: dict[str, tuple[str, str]] = {
    "urgent care": (r"urgent[- ]care|walk[- ]in(\s+clinic)?|minute\s*clinic", r"urgent[- ]care|walk[- ]in"),
    "ambulance": (r"ambulance|emergency\s+(medical\s+)?transport\w*|air\s+lift", r"ambulance|transport"),
    "hospital stay": (r"hospital\s+stay|inpatient\s+stay|overnight\s+in\s+(the\s+)?hospital",
                      r"hospital\s+stay|inpatient|admitted"),
    "mental health": (r"mental\s+health|behaviou?ral\s+health|counsel(l)?ing|psychiatric|psycholog\w*",
                      r"mental\s+health|behaviou?ral|counsel"),
    "substance use": (r"substance\s+(use|abuse)|addiction|rehab\s+for\s+(drugs|alcohol)", r"substance|addiction"),
    "pregnancy": (r"pregnan\w*|maternity|prenatal|childbirth|deliver(y|ing)\s+a\s+baby|labou?r\s+and\s+delivery",
                  r"pregnan|maternity|prenatal|childbirth|delivery"),
    "home health": (r"home\s+health|home\s+care|nurse\s+at\s+home|home\s+nurs\w+", r"home\s+health|home\s+care"),
    "skilled nursing": (r"skilled\s+nursing|nursing\s+home|nursing\s+facility",
                        r"skilled\s+nursing|nursing\s+(home|facility)"),
    "medical equipment": (r"durable\s+medical\s+equipment|wheelchair|crutch\w*|walker|cpap|oxygen\s+tank",
                          r"durable\s+medical|equipment|wheelchair"),
    "hospice": (r"hospice|end[- ]of[- ]life\s+care", r"hospice"),
    "eye care": (r"eye\s+exam|vision|glasses|eyeglasses|contact\s+lens\w*|optometrist", r"vision|eye|glasses|lens"),
    "dental": (r"dental|dentist|teeth|tooth|orthodont\w*|braces", r"dental|dentist|teeth|tooth"),
    "hearing": (r"hearing\s+aids?|hearing\s+test|audiolog\w*", r"hearing"),
    "prescription drugs": (r"prescription\s+drugs?|generic\s+drugs?|brand[- ]name\s+drugs?|pharmacy|formulary",
                           r"drug|pharmacy|formulary|prescription"),
    "chiropractic": (r"chiropract\w*", r"chiropract"),
    "acupuncture": (r"acupunct\w*", r"acupunct"),
    "weight loss": (r"weight[- ]loss|bariatric", r"weight|bariatric"),
    "cosmetic": (r"cosmetic|plastic\s+surgery", r"cosmetic"),
    "infertility": (r"infertility|ivf|fertility\s+treatment", r"fertility"),
    "travel care": (r"(care|coverage|covered)\s+(abroad|overseas|outside\s+the\s+country)|travel\w*\s+abroad",
                    r"abroad|overseas|outside\s+the\s+country"),
}
_ASKED = {name: re.compile(rf"\b({asked})\b", re.I) for name, (asked, _) in _SERVICES.items()}
_SHOWN = {name: re.compile(rf"\b({shown})", re.I) for name, (_, shown) in _SERVICES.items()}


def named_services(question: str) -> list[str]:
    return [name for name, pattern in _ASKED.items() if pattern.search(question)]


def uncovered_services(question: str, passages: list[str]) -> list[str]:
    """Services the question names that none of the passages mention."""
    text = "\n".join(passages)
    return [name for name in named_services(question) if not _SHOWN[name].search(text)]
