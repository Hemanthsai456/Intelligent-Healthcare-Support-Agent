"""Document type by similarity to labelled examples (IHSA 2.0 Phase 13).

The rule classifier (app.documents.classifier) needs a rule for every way a title or label can be worded, so a
"Statement of Charges" or an "Office Visit Note" stayed UNRECOGNIZED until someone wrote a rule for it. This
module compares a document with labelled example documents and short descriptions of each type, using the local
embedding model the assistant already runs. It is used only when the rules cannot decide.

What is compared is the *kind* of document, not its contents: the heading, the label names ("Referring
physician:", "Specimen collected:") and the sentences, with values removed (names, IDs, dates, amounts), so two
referrals for different people look alike and a referral looks different from a lab report.

Safety:
- It only labels documents with some health content (a member number or a health word). Anything else, such as
  a car repair bill or a library card form, stays UNRECOGNIZED and goes to a person.
- A "not a health document" group (OTHER) competes with the ten types; when it wins, the result is UNRECOGNIZED.
- A result needs a minimum similarity and a margin over the runner-up; otherwise UNRECOGNIZED.
- The nearest examples are returned as signals, so a reviewer sees why ("similar to referral example ...").
Examples come from development data only (data/documents/classifier_examples.json, built by
scripts/build_classifier_examples.py); held-out sets are never read."""

from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.rag.embeddings import Embedder, get_embedder

logger = logging.getLogger(__name__)

EXAMPLES_FILE = Path(__file__).resolve().parents[2] / "data" / "documents" / "classifier_examples.json"
MIN_SIMILARITY = 0.70
MIN_MARGIN = 0.02
MIN_WORDS = 6
# IHSA 2.0 Phase 15: the heading alone is compared too, and a type's score is (page + 0.5 x heading) / 1.5.
# Chosen leave-one-set-out on final_v4 and final_v5 (examples from the other development sets): 0.5 and 1.0 gave
# 34/40 correct with no wrong type, 0 gave 33/40 with two wrong types.
HEADING_WEIGHT = 0.5
OTHER = "OTHER"

_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z ()#/'.&-]{1,40}?)\s*:\s*(.*)$")
_VALUES = [re.compile(p, re.I) for p in (
    r"\((synthetic|fictional)\)", r"\bSYN-[A-Z]+(?:-[A-Z0-9]+)+\b", r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b",
    r"\$\s?\d[\d,.]*",
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+\d{4}\b",
    r"\bdr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?", r"\b\d+\b", r"\.{3,}",
)]
# Health content: a synthetic member number or a common health-care word. Without one, the document is not
# labelled by similarity (it may still be classified by an explicit rule).
_HEALTH = re.compile(
    r"\bSYN-M-\d{6}\b|\b(patient|member|physician|clinician|doctor|dr\.|nurse|therap\w*|clinic\w*|hospital\w*|"
    r"diagnos\w*|medica\w*|medicine|prescri\w*|dosage|refills?|surg\w*|procedure|referr\w*|specialist|"
    r"cardio\w*|radiolog\w*|imaging|mri|x-?ray|laborator\w*|lab|specimen|blood|pathology|symptom\w*|pain|"
    r"treatment|visit|admission|admitted|discharge\w*|claim|insurance|health plan|copay|npi|encounter)\b",
    re.I,
)

# One generic description per type, written from what the type is, plus a "not a health document" group.
DESCRIPTIONS: dict[str, tuple[str, ...]] = {
    "PA_REQUEST_FORM": (
        "Prior authorization request\nA provider asks the health plan to approve a procedure, test or surgery "
        "before it is done.\nProcedure code:\nRequested service:\nService date:\nOrdering provider:\nProvider NPI:\n"
        "Treatment tried so far:\nMedical necessity:\nRequest date:",
    ),
    "REFERRAL_LETTER": (
        "Referral\nOne clinician asks another clinician or specialist to see, evaluate or treat a patient.\n"
        "Referring physician:\nReferral date:\nReferred to:\nReason for referral:",
    ),
    "CLINICAL_NOTE_SUMMARY": (
        "Clinical visit note\nA clinician's notes from seeing a patient: history, examination, assessment and "
        "plan.\nVisit date:\nClinician:\nHistory:\nAssessment:\nPlan:",
    ),
    "CLAIM_SUPPORT_LETTER": (
        "Letter supporting a claim\nA provider writes to the health plan to explain or support a claim for a "
        "service already given.\nClaim number:\nLetter date:\nThe service was medically necessary.",
    ),
    "ITEMIZED_BILL": (
        "Itemized medical bill\nA list of the health care services given to a patient, the charge for each, and "
        "the total owed.\nClaim number:\nProvider:\nService date:\nCharges:\nTotal amount due:",
    ),
    "PRESCRIPTION": (
        "Prescription\nA prescriber orders a medicine for a patient: drug, strength, directions and refills.\n"
        "Prescriber:\nDate:\nMedication:\nDirections:\nRefills:",
    ),
    "LAB_REPORT": (
        "Laboratory report\nResults of tests run on a blood, urine or tissue sample.\nSpecimen collected:\n"
        "Ordering provider:\nTest:\nResult:\nReference range:\nReport date:",
    ),
    "DISCHARGE_SUMMARY": (
        "Hospital discharge summary\nA summary written when a patient leaves the hospital after an inpatient "
        "stay.\nAdmission date:\nDischarge date:\nAttending physician:\nHospital course:\nDischarge diagnosis:",
    ),
    "MEDICAL_REPORT": (
        "Medical report\nA physician's report on an examination, imaging study or consultation, with findings and "
        "conclusions.\nExam date:\nReporting physician:\nFindings:\nImpression:",
    ),
    "INSURANCE_FORM": (
        "Health insurance form\nA form a member fills in and signs for the health plan, such as a claim or "
        "reimbursement request.\nPolicy number:\nGroup number:\nSubscriber:\nClaim number:\nSignature:\n"
        "Date signed:",
    ),
    OTHER: (
        "Utility bill\nAccount number:\nBilling period:\nElectricity used:\nAmount due:",
        "Mobile phone bill\nAccount:\nPlan:\nData used:\nTotal due:",
        "Store receipt\nItems:\nSubtotal:\nTax:\nTotal:",
        "School newsletter\nUpcoming events for families. The library will be closed on Friday.",
        "Apartment lease renewal notice\nTenant:\nUnit:\nNew monthly rent:\nLease term:",
        "Event ticket\nVenue:\nSeat:\nDoors open:",
        "Bank account statement\nAccount number:\nOpening balance:\nDeposits:\nWithdrawals:\nClosing balance:",
        "Club membership confirmation\nMember name:\nMembership start:\nMonthly fee:",
    ),
}


# IHSA 2.0 Phase 15: a short line in which every word is capitalised, after the heading, is a name (a clinic, a
# signature, an address): it says who wrote the page, not what kind of page it is, and two pages from one
# clinic should not look alike because of it.
_NAME_LINE = re.compile(r"^(?:[A-Z][\w'&.,-]*|of|and|the|for|&|\([a-z]+\))(?:\s+(?:[A-Z][\w'&.,-]*|of|and|the|for|&|"
                        r"\([a-z]+\)))*$")


def heading(text: str) -> str:
    """The first non-empty line: usually the document's title."""
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def shape(text: str, max_lines: int = 40) -> str:
    """The heading, label names and sentences of a page, with values and name lines removed."""
    out = []
    first = True
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        heading, first = first, False
        if not heading and ":" not in line and len(line.split()) <= 8 and _NAME_LINE.match(line):
            continue
        m = _LABEL.match(line)
        if m and len(m.group(2)) < 80:
            out.append(m.group(1).strip() + ":")
            continue
        for rx in _VALUES:
            line = rx.sub(" ", line)
        line = re.sub(r"\s+", " ", line).strip(" ,.-")
        if len(line) > 2:
            out.append(line)
    return "\n".join(out[:max_lines])


def has_health_content(text: str) -> bool:
    return _HEALTH.search(text) is not None


@dataclass(frozen=True)
class SimilarityResult:
    document_type: str  # one of the ten types, or UNRECOGNIZED
    score: float
    runner_up: str | None
    runner_up_score: float | None
    nearest: str | None  # id of the closest example, or "description"
    reason: str


def _cos(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # embeddings are unit length


class SimilarityClassifier:
    def __init__(self, embedder: Embedder, examples: list[dict] | None = None,
                 descriptions: dict[str, tuple[str, ...]] | None = None) -> None:
        self._embedder = embedder
        self._examples = examples
        self._descriptions = DESCRIPTIONS if descriptions is None else descriptions
        self._refs: list[tuple[str, str, list[float]]] | None = None  # (type, id, vector)
        self._heads: list[tuple[str, list[float]]] = []  # (type, heading vector)
        self._lock = threading.Lock()

    def _load(self) -> list[tuple[str, str, list[float]]]:
        with self._lock:
            if self._refs is None:
                examples = self._examples
                if examples is None:
                    examples = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))["examples"]
                items = [(e["type"], e["id"], shape(e["text"])) for e in examples]
                items += [(t, "description", d) for t, ds in self._descriptions.items() for d in ds]
                vectors = self._embedder.embed_documents([text for _, _, text in items])
                heads = [(t, heading(text)) for t, _, text in items]
                head_vectors = self._embedder.embed_documents([h for _, h in heads])
                self._heads = [(t, v) for (t, _), v in zip(heads, head_vectors, strict=True)]
                self._refs = [(t, i, v) for (t, i, _), v in zip(items, vectors, strict=True)]
        return self._refs

    def classify(self, text: str) -> SimilarityResult:
        shaped = shape(text)
        if len(re.findall(r"[A-Za-z]{3,}", shaped)) < MIN_WORDS:
            return SimilarityResult("UNRECOGNIZED", 0.0, None, None, None, "too little text to compare")
        if not has_health_content(text):
            return SimilarityResult("UNRECOGNIZED", 0.0, None, None, None, "no health content")
        vector, head_vector = self._embedder.embed_documents([shaped, heading(shaped)])
        best: dict[str, tuple[float, str]] = {}
        for doc_type, ref_id, ref in self._load():
            s = _cos(vector, ref)
            if s > best.get(doc_type, (-1.0, ""))[0]:
                best[doc_type] = (s, ref_id)
        head_best: dict[str, float] = {}
        for doc_type, ref in self._heads:
            head_best[doc_type] = max(head_best.get(doc_type, -1.0), _cos(head_vector, ref))
        best = {t: ((s + HEADING_WEIGHT * head_best.get(t, s)) / (1 + HEADING_WEIGHT), ref_id)
                for t, (s, ref_id) in best.items()}
        ranked = sorted(best.items(), key=lambda kv: kv[1][0], reverse=True)
        (top, (score, nearest)), (second, (second_score, _)) = ranked[0], ranked[1]
        score, second_score = round(score, 3), round(second_score, 3)
        runner = None if second == OTHER else second
        if top == OTHER:
            return SimilarityResult("UNRECOGNIZED", score, runner, second_score, nearest,
                                    "closest to documents that are not health documents")
        if score < MIN_SIMILARITY:
            return SimilarityResult("UNRECOGNIZED", score, top, score, nearest,
                                    f"closest type {top} is only {score:.2f} similar (needs {MIN_SIMILARITY:.2f})")
        if score - second_score < MIN_MARGIN:
            return SimilarityResult("UNRECOGNIZED", score, top, score, nearest,
                                    f"{top} ({score:.2f}) and {second} ({second_score:.2f}) are too close to call")
        return SimilarityResult(top, score, runner, second_score, nearest,
                                f"similar to {nearest} ({score:.2f}); next {second} ({second_score:.2f})")


@lru_cache
def get_similarity_classifier() -> SimilarityClassifier | None:
    """None when only the test embedder (word hashing, no meaning) is configured."""
    embedder = get_embedder()
    if embedder.model_id.startswith("hash-"):
        return None
    return SimilarityClassifier(embedder)


# ------------------------------------------------------------------------------------------------ field labels
# IHSA 2.0 Phase 13: what each field means, so a label never seen before ("Sample drawn", "Surgeon identifier")
# can be matched by meaning. Keyed by field name, with a few per-type meanings where one name differs by type.
FIELD_MEANINGS: dict[str, str] = {
    "member_number": "member number or member ID of the patient",
    "procedure_code": "procedure code",
    "procedure_description": "the procedure, operation, test or service being requested",
    "requested_service_date": "the date the procedure or operation is planned or requested to take place",
    "ordering_provider_name": "the physician or surgeon who orders or requests the service",
    "ordering_provider_npi": "the ordering physician's NPI provider identifier number",
    "facility_name": "the facility where the service will be done",
    "conservative_therapy_duration": "how long treatment, therapy or medication was tried before",
    "supporting_rationale": "the reason, justification or medical necessity for the request",
    "request_date": "the date the request or form was made or submitted",
    "referring_provider_name": "the physician who makes the referral",
    "referral_date": "the date of the referral",
    "referred_service": "what the patient is referred for",
    "note_date": "the date of the visit, encounter or note",
    "author_name": "the clinician who saw the patient or wrote the note",
    "claim_number": "the claim number",
    "letter_date": "the date of the letter",
    "provider_name": "the provider or practice that billed for the services",
    "service_date": "the date the services were provided",
    "total_amount": "the total amount charged or owed",
    "prescriber_name": "the prescriber or physician who ordered the medication",
    "prescription_date": "the date the prescription was written or issued",
    "medication": "the medicine or drug that is prescribed",
    "collection_date": "the date the specimen or sample was collected or drawn",
    "report_date": "the date the results were reported or issued",
    "admission_date": "the date the patient was admitted to the hospital",
    "discharge_date": "the date the patient was discharged or released from the hospital",
    "attending_name": "the attending or responsible physician during the hospital stay",
    "signature_date": "the date the form was signed",
}
TYPE_FIELD_MEANINGS: dict[tuple[str, str], str] = {
    ("MEDICAL_REPORT", "report_date"): "the date of the examination or study",
    ("MEDICAL_REPORT", "author_name"): "the physician or radiologist who interpreted and reported the study",
}
MIN_LABEL_SIMILARITY = 0.65
MIN_LABEL_MARGIN = 0.03  # the best field must lead the second-best by this much


class LabelMatcher:
    """Matches a form label to a field by meaning. Embeddings of meanings and labels are cached."""

    def __init__(self, embedder: Embedder) -> None:
        self._embedder = embedder
        self._cache: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _vectors(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            todo = [t for t in dict.fromkeys(texts) if t not in self._cache]
            if todo:
                for t, v in zip(todo, self._embedder.embed_documents(todo), strict=True):
                    self._cache[t] = v
            return [self._cache[t] for t in texts]

    def meaning(self, doc_type: str, field_name: str) -> str:
        return TYPE_FIELD_MEANINGS.get((doc_type, field_name)) or FIELD_MEANINGS.get(field_name, field_name)

    def scores(self, doc_type: str, field_names: list[str], labels: list[str]) -> list[list[float]]:
        """scores[i][j]: how well label i means field j."""
        meanings = self._vectors([self.meaning(doc_type, f) for f in field_names])
        label_vecs = self._vectors([f"{label.strip().rstrip(':')}" for label in labels])
        return [[round(_cos(lv, mv), 3) for mv in meanings] for lv in label_vecs]


@lru_cache
def get_label_matcher() -> LabelMatcher | None:
    embedder = get_embedder()
    if embedder.model_id.startswith("hash-"):
        return None
    return LabelMatcher(embedder)
