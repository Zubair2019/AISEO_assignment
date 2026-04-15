"""
Direct Answer Detection.

Uses spaCy's dependency parser to verify the first paragraph is a declarative
sentence — specifically that it contains a subject (nsubj/nsubjpass) and a
root verb. This replaces the V1 heuristic that only checked word count and
whether the sentence ended with "?", which passed fragments and imperatives.
"""

import spacy
from app.services.aeo_checks.base import BaseCheck
from app.models.schemas import CheckResult
from app.services.content_parser import get_first_paragraph

HEDGE_PHRASES = [
    "it depends",
    "may vary",
    "in some cases",
    "this varies",
    "generally speaking",
]

_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        _nlp = spacy.load("en_core_web_sm")
    return _nlp


def _is_declarative(text: str) -> bool:
    """Returns True if the text is a declarative sentence — has a subject and a
    root verb or copula, and is not a question.

    Two checks:
    1. Surface: reject anything ending in '?' — the fastest and most reliable
       signal for direct questions.
    2. Structural: require nsubj/nsubjpass dependent and a ROOT token with
       pos=VERB or pos=AUX. spaCy tags copulas (is/are/was) as AUX at ROOT,
       so we accept both to handle 'Python is a programming language.'

    Without the '?' check, interrogatives like 'What are the best AI tools?'
    satisfy the structural test (they have a subject and an aux ROOT) and
    incorrectly score as declarative.
    """
    if text.strip().endswith("?"):
        return False
    nlp = _get_nlp()
    doc = nlp(text)
    has_subject = any(tok.dep_ in ("nsubj", "nsubjpass") for tok in doc)
    has_root = any(tok.dep_ == "ROOT" and tok.pos_ in ("VERB", "AUX") for tok in doc)
    return has_subject and has_root


class DirectAnswerCheck(BaseCheck):
    def run(self, content: str) -> CheckResult:
        para = get_first_paragraph(content)
        words = para.split()
        word_count = len(words)
        text_lower = para.lower()

        has_hedge = any(h in text_lower for h in HEDGE_PHRASES)
        is_declarative = _is_declarative(para)

        if word_count <= 60 and is_declarative and not has_hedge:
            score = 20
        elif word_count <= 60:
            score = 12
        elif word_count <= 90:
            score = 8
        else:
            score = 0

        passed = score == 20

        if passed:
            recommendation = None
        elif word_count > 90:
            recommendation = (
                f"Your opening paragraph is {word_count} words. "
                "Trim it to under 60 words with a direct, declarative answer."
            )
        elif has_hedge:
            recommendation = (
                "Your opening paragraph contains hedge phrases. "
                "Remove uncertainty language to give a direct answer."
            )
        else:
            recommendation = (
                f"Your opening paragraph is {word_count} words. "
                "Make it a clear declarative statement under 60 words."
            )

        return CheckResult(
            check_id="direct_answer",
            name="Direct Answer Detection",
            passed=passed,
            score=score,
            max_score=20,
            details={
                "word_count": word_count,
                "threshold": 60,
                "is_declarative": is_declarative,
                "has_hedge_phrase": has_hedge,
            },
            recommendation=recommendation,
        )
