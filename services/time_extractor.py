import re

# Matches common time expressions and maps them to days
_PATTERNS = [
    (re.compile(r"\b(?:in\s+the\s+)?last\s+(\d+)\s+days?\b", re.I), lambda m: int(m.group(1))),
    (re.compile(r"\b(?:in\s+the\s+)?last\s+(\d+)\s+weeks?\b", re.I), lambda m: int(m.group(1)) * 7),
    (re.compile(r"\b(?:in\s+the\s+)?last\s+(\d+)\s+months?\b", re.I), lambda m: int(m.group(1)) * 30),
    (re.compile(r"\bpast\s+(\d+)\s+days?\b", re.I), lambda m: int(m.group(1))),
    (re.compile(r"\bpast\s+(\d+)\s+weeks?\b", re.I), lambda m: int(m.group(1)) * 7),
    (re.compile(r"\bpast\s+(\d+)\s+months?\b", re.I), lambda m: int(m.group(1)) * 30),
    (re.compile(r"\byesterday\b", re.I), lambda m: 1),
    (re.compile(r"\btoday\b", re.I), lambda m: 1),
    (re.compile(r"\bthis\s+week\b", re.I), lambda m: 7),
    (re.compile(r"\blast\s+week\b", re.I), lambda m: 7),
    (re.compile(r"\bthis\s+month\b", re.I), lambda m: 30),
    (re.compile(r"\blast\s+month\b", re.I), lambda m: 30),
    (re.compile(r"\brecently\b", re.I), lambda m: 7),
]

# Phrases to strip from the query after extracting time
_STRIP = re.compile(
    r"\b(?:in\s+the\s+|past\s+|last\s+|this\s+|over\s+the\s+)?"
    r"(?:\d+\s+(?:days?|weeks?|months?)|yesterday|today|last\s+week|"
    r"last\s+month|this\s+week|this\s+month|recently)\b",
    re.I,
)


def extract(query: str) -> tuple[str, int | None]:
    """Returns (cleaned_query, days_ago_or_None)."""
    days = None
    for pattern, fn in _PATTERNS:
        m = pattern.search(query)
        if m:
            days = fn(m)
            break

    cleaned = _STRIP.sub("", query).strip(" ,.-")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return (cleaned if cleaned else query), days
