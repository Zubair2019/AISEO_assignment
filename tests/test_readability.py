from app.services.aeo_checks.readability import ReadabilityCheck

# Grade 8.8 on FK scale — verified with textstat
GRADE_8_TEXT = (
    "Social media helps small businesses connect with local customers. "
    "Posting regular updates keeps followers engaged and informed. "
    "Photos and short videos tend to get more attention than text-only posts. "
    "Many businesses use paid ads to reach new customers beyond their current followers. "
    "Tracking likes, shares, and comments shows which content works best for a given audience."
)

# Grade 12+ on FK scale — long, jargon-heavy sentences
GRADE_12_TEXT = (
    "The multifaceted epistemological ramifications of contemporary "
    "algorithmic content dissemination necessitate a comprehensive "
    "reevaluation of heuristic methodologies. "
    "Longitudinal empirical investigations corroborate the postulation "
    "that syntactically convoluted constructions impede extractability "
    "by generative AI architectures. "
    "Consequently, practitioners must iteratively deconstruct their "
    "communicative frameworks to ameliorate informational accessibility."
)


def test_grade_8_text_scores_20():
    result = ReadabilityCheck().run(GRADE_8_TEXT)
    assert result.score == 20
    assert result.passed is True
    assert 7 <= result.details["fk_grade_level"] <= 9


def test_high_grade_text_scores_less():
    result = ReadabilityCheck().run(GRADE_12_TEXT)
    assert result.score < 20
    assert result.passed is False


def test_complex_sentences_returned():
    result = ReadabilityCheck().run(GRADE_12_TEXT)
    assert isinstance(result.details["complex_sentences"], list)
    assert len(result.details["complex_sentences"]) <= 3


def test_target_range_always_present():
    result = ReadabilityCheck().run(GRADE_8_TEXT)
    assert result.details["target_range"] == "7-9"


def test_below_grade_7_scores_less_than_20():
    # Very simple text scores below grade 7
    simple = (
        "This is a cat. The cat sat. It ran fast. We can see it. "
        "It is big. The dog ran too. They ran far away."
    )
    result = ReadabilityCheck().run(simple)
    assert result.score < 20
    assert result.details["fk_grade_level"] < 7
