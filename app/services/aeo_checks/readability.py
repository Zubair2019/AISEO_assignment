"""
Snippet Readability Scorer.

Uses textstat for Flesch-Kincaid grade level and spaCy's sentence segmenter
for identifying the 3 most complex sentences (syllables/words ratio).
spaCy handles abbreviations and edge cases that naive regex splitting misses.
"""

import textstat
import spacy
from bs4 import BeautifulSoup
from app.services.aeo_checks.base import BaseCheck
from app.models.schemas import CheckResult

BOILERPLATE_TAGS = ["nav", "footer", "header", "script", "style", "aside"]

_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        _nlp = spacy.load("en_core_web_sm", disable=["ner", "tagger", "lemmatizer"])
    return _nlp


def _strip_boilerplate(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in BOILERPLATE_TAGS:
        for el in soup.find_all(tag):
            el.decompose()
    return soup.get_text(separator=" ", strip=True)


def _complexity_score(sentence: str) -> float:
    words = sentence.split()
    if not words:
        return 0.0
    return textstat.syllable_count(sentence) / len(words)


def _fk_band_score(grade: float) -> int:
    if 7 <= grade <= 9:
        return 20
    elif 6 <= grade < 7 or 9 < grade <= 10:
        return 14
    elif 5 <= grade < 6 or 10 < grade <= 11:
        return 8
    else:
        return 0


class ReadabilityCheck(BaseCheck):
    def run(self, content: str) -> CheckResult:
        plain = _strip_boilerplate(content) if ("<" in content and ">" in content) else content

        fk_grade = textstat.flesch_kincaid_grade(plain)
        score = _fk_band_score(fk_grade)
        passed = score == 20

        nlp = _get_nlp()
        doc = nlp(plain)
        sentences = [s.text.strip() for s in doc.sents if len(s.text.split()) > 3]
        ranked = sorted(sentences, key=_complexity_score, reverse=True)
        complex_sentences = ranked[:3]

        if passed:
            recommendation = None
        elif fk_grade < 7:
            recommendation = (
                f"Content reads at Grade {fk_grade:.1f}. "
                "Add more detail and specificity to reach Grade 7–9."
            )
        else:
            recommendation = (
                f"Content reads at Grade {fk_grade:.1f}. "
                "Shorten sentences and replace jargon with plain language "
                "to reach Grade 7–9."
            )

        return CheckResult(
            check_id="readability",
            name="Snippet Readability",
            passed=passed,
            score=score,
            max_score=20,
            details={
                "fk_grade_level": round(fk_grade, 1),
                "target_range": "7-9",
                "complex_sentences": complex_sentences,
            },
            recommendation=recommendation,
        )
