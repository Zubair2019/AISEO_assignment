from app.services.aeo_checks.htag_hierarchy import HtagHierarchyCheck


def test_valid_hierarchy_scores_20():
    html = "<html><body><h1>Title</h1><h2>Section</h2><h3>Sub</h3></body></html>"
    result = HtagHierarchyCheck().run(html)
    assert result.score == 20
    assert result.passed is True
    assert result.details["violations"] == []


def test_missing_h1_scores_0():
    html = "<html><body><h2>Section</h2><h3>Sub</h3></body></html>"
    result = HtagHierarchyCheck().run(html)
    assert result.score == 0
    assert result.passed is False
    assert any("h1" in v.lower() for v in result.details["violations"])


def test_skipped_level_is_violation():
    html = "<html><body><h1>Title</h1><h3>Jumped</h3></body></html>"
    result = HtagHierarchyCheck().run(html)
    assert len(result.details["violations"]) >= 1
    assert result.score < 20


def test_multiple_h1_is_violation():
    html = "<html><body><h1>First</h1><h1>Second</h1><h2>Section</h2></body></html>"
    result = HtagHierarchyCheck().run(html)
    assert result.passed is False
    assert any("multiple" in v.lower() for v in result.details["violations"])
