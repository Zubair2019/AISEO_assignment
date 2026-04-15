from app.services.aeo_checks.direct_answer import DirectAnswerCheck


def _html(para: str) -> str:
    return f"<html><body><p>{para}</p></body></html>"


def test_direct_answer_passes_clean_short_paragraph():
    html = _html("Python is a high-level programming language known for its readability and simplicity.")
    result = DirectAnswerCheck().run(html)
    assert result.score == 20
    assert result.passed is True
    assert result.details["has_hedge_phrase"] is False
    assert result.details["is_declarative"] is True


def test_direct_answer_fails_over_90_words():
    long = " ".join(["word"] * 95)
    html = _html(long)
    result = DirectAnswerCheck().run(html)
    assert result.score == 0
    assert result.passed is False


def test_direct_answer_penalised_for_hedge_phrase():
    html = _html(
        "It depends on your use case but generally speaking a good tool helps you write faster."
    )
    result = DirectAnswerCheck().run(html)
    assert result.details["has_hedge_phrase"] is True
    assert result.score < 20


def test_direct_answer_61_to_90_words_scores_8():
    para = " ".join(["word"] * 70)
    html = _html(para)
    result = DirectAnswerCheck().run(html)
    assert result.score == 8


def test_direct_answer_question_not_declarative():
    # A short question must not score 20 — it satisfies nsubj + ROOT structurally
    # but is not a declarative answer. Bug was: _is_declarative returned True for questions.
    html = _html("What are the best AI writing tools for content marketing?")
    result = DirectAnswerCheck().run(html)
    assert result.details["is_declarative"] is False
    assert result.score < 20
