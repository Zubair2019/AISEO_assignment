"""
V1 — H-tag Hierarchy Checker

No known shortcuts here — BeautifulSoup parse is straightforward.
Validates: single H1, no skipped levels, nothing before H1.
"""

from bs4 import BeautifulSoup
from app.services.aeo_checks.base import BaseCheck
from app.models.schemas import CheckResult


class HtagHierarchyCheck(BaseCheck):
    def run(self, content: str) -> CheckResult:
        soup = BeautifulSoup(content, "html.parser")
        h_tags = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        tag_names = [t.name for t in h_tags]

        violations = []

        # Rule 1: exactly one H1
        h1_count = tag_names.count("h1")
        if h1_count == 0:
            violations.append("No <h1> found in document.")
        elif h1_count > 1:
            violations.append(f"Multiple <h1> tags found ({h1_count}).")

        # Rule 2: nothing before the H1
        if h1_count >= 1:
            first_h1_idx = tag_names.index("h1")
            if first_h1_idx > 0:
                before = tag_names[:first_h1_idx]
                violations.append(
                    f"Heading(s) {before} appear before the <h1>."
                )

        # Rule 3: no skipped levels
        level_seq = [int(t[1]) for t in tag_names]
        for i in range(1, len(level_seq)):
            if level_seq[i] > level_seq[i - 1] + 1:
                violations.append(
                    f"Heading level skipped: <h{level_seq[i-1]}> "
                    f"followed by <h{level_seq[i]}>."
                )

        n = len(violations)
        if n == 0:
            score = 20
        elif n <= 2:
            score = 12
        else:
            score = 0

        # also 0 if H1 is missing
        if h1_count == 0:
            score = 0

        passed = score == 20

        return CheckResult(
            check_id="htag_hierarchy",
            name="H-tag Hierarchy",
            passed=passed,
            score=score,
            max_score=20,
            details={
                "violations": violations,
                "h_tags_found": tag_names,
            },
            recommendation=None if passed else (
                "Fix heading structure: ensure a single H1, "
                "no skipped levels, and no headings before the H1."
            ),
        )
