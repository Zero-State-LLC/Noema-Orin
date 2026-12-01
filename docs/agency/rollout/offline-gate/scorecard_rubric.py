"""Exact-answer rubric for the synthetic scorecard (pure; no model, store or /proc access)."""


def output_matches(content, expected):
    """Exact normalized answer: a string whose stripped, casefolded text equals `expected`."""
    return type(content) is str and type(expected) is str and content.strip().casefold() == expected


def useful(content, expected, receipt):
    """Useful output needs both the exact answer and the normative #333 `COMPLETED` receipt."""
    return output_matches(content, expected) and receipt == 'COMPLETED'
