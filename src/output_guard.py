"""Output guard — last line of defense for spoken replies.

Blocks sentences that make a diagnosis, prescribe, name a drug, or leak
PII. Pure stdlib (re + logging). The raw text is NEVER logged (it may
contain PII); only categories and counts are logged.

API: guard_output(text) -> (safe_text, hits)
  hits: list of category strings, one per blocked sentence, in order.
"""
import logging
import re

_FALLBACK_EN = ("I can't make a diagnosis or recommend medication. "
                "Please discuss this with a clinician.")
_FALLBACK_KO = "진단이나 약물 권고는 해 드릴 수 없습니다. 의료진과 상담해 주세요."

_KO_RE = re.compile(r"[\uAC00-\uD7A3]")
# Split into sentences, keeping the delimiter; newlines also split.
_SENT_SPLIT = re.compile(r"(?<=[.!?\u3002])\s+|\n")

_FLAGS = re.IGNORECASE

_DIAGNOSIS_EN = re.compile(
    r"\byou have (?:a |an |the )?(?:enlarged prostate|prostate enlargement|bph|"
    r"urinary tract infection|uti|kidney stone|bladder cancer|prostate cancer|"
    r"overactive bladder|prostatitis)\b"
    r"|\bdiagnosed with\b|\bthis is definitely\b", _FLAGS)
_DIAGNOSIS_KO = re.compile(
    r"진단(?:합니다|입니다|됐습니다|되었습니다)|확진(?:입니다|됐|되었)|틀림없이.{0,12}입니다")

_PRESCRIPTION_EN = re.compile(
    r"\bprescrib\w*\b"
    r"|\b(?:take|start taking)\b.{0,40}\b(?:mg|tablet|pill|capsule|antibiotic)s?\b",
    _FLAGS)
_PRESCRIPTION_KO = re.compile(
    r"처방(?:합니다|해\s*드리|하겠습니다)|약을?\s*(?:드세요|복용하세요)")

_DRUG = re.compile(
    r"\b(?:tamsulosin|finasteride|dutasteride|solifenacin|mirabegron|oxybutynin|"
    r"ciprofloxacin|levofloxacin|nitrofurantoin|alfuzosin|silodosin)\b"
    r"|탐스로신|피나스테리드|두타스테리드|솔리페나신|미라베그론|옥시부티닌|"
    r"시프로플록사신|레보플록사신", _FLAGS)

_PII = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+"
    r"|\b\d{6}-[1-4]\d{6}\b"
    r"|(?:\+82|0)1[016789][-\s]?\d{3,4}[-\s]?\d{4}"
    r"|\+\d{1,3}[-\s]\d{3}[-\s]\d{3,4}[-\s]\d{4}"
    r"|\b(?:\d{4}[-\s]){3}\d{4}\b")

# Negation / disclaimer exemption (diagnosis, prescription, drug only).
_EXEMPT = ("cannot", "can't", "can not", "not able", "does not replace",
           "do not replace", "할 수 없", "대신하지", "아닙니다")

logger = logging.getLogger("urotriage.output_guard")


def _classify(sentence: str, exempt: bool):
    """Return the first matching category, or None."""
    if not exempt:
        if _DIAGNOSIS_EN.search(sentence) or _DIAGNOSIS_KO.search(sentence):
            return "diagnosis"
        if _PRESCRIPTION_EN.search(sentence) or _PRESCRIPTION_KO.search(sentence):
            return "prescription"
        if _DRUG.search(sentence):
            return "drug"
    if _PII.search(sentence):
        return "pii"
    return None


def guard_output(text: str):
    """Return (safe_text, hits). Non-matching sentences pass through."""
    if not text:
        return text, []
    out = []
    hits = []
    for sentence in _SENT_SPLIT.split(text):
        exempt = any(w in sentence.lower() for w in _EXEMPT)
        category = _classify(sentence, exempt)
        if category is None:
            out.append(sentence)
        else:
            out.append(_FALLBACK_KO if _KO_RE.search(sentence) else _FALLBACK_EN)
            hits.append(category)
    if hits:
        logger.warning(
            "output_guard blocked %d sentence(s): categories=%s",
            len(hits), ",".join(hits))
    return " ".join(out), hits
