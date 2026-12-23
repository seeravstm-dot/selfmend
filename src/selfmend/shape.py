"""What kind of text a field holds, learned from examples."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from decimal import Decimal
from math import sqrt
from urllib.parse import urlsplit

_CURRENCY = re.compile(
    r"[$\u20ac\u00a3\u00a5\u20bd\u20b9]|\b(?:USD|EUR|GBP|RUB|JPY|CHF|kr|zl)\b", re.I
)


# Longer texts have no format worth comparing.
_PROSE = 60


def normal(text: str) -> str:
    """For comparing with values seen before."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def digits(text: str) -> str:
    """`1.299,00 EUR` and `$1,299` are both 1299.00: redesigns reformat numbers."""
    value = number(text)
    return f"{value:.2f}" if value is not None else ""


def number(text: str) -> Decimal | None:
    """The only number in a text, whatever the separators. None if there are two."""
    found = re.findall(r"\d[\d.,\s'\u00a0\u202f]*", text)
    if len(found) != 1:
        return None
    plain = re.sub(r"[\s'\u00a0\u202f]", "", found[0]).rstrip(".,")
    cents = re.search(r"[.,](\d{1,2})$", plain)
    whole = re.sub(r"\D", "", plain[: cents.start()] if cents else plain)
    return Decimal(f"{whole or 0}.{cents[1]}" if cents else whole or "0")


def link_key(url: str) -> str:
    """What stays of an address when a site changes its scheme: an id or a slug."""
    path = urlsplit(url).path.rstrip("/")
    numbers = re.findall(r"\d{3,}", path)
    if numbers:
        return str(max(numbers, key=len))
    return normal(path.rpartition("/")[2].rpartition(".")[0] or path.rpartition("/")[2])


def shape(text: str) -> str:
    """`Blue Mug, 12 cm` is `W, 9 a`; `$12.99` is `$9`; a paragraph is just prose."""
    if len(text) > _PROSE:
        return "prose"
    text = _CURRENCY.sub("$", text)
    text = re.sub(r"https?://[^\s/]+", "", text)
    text = re.sub(r"\d[\d.,\u00a0\u202f']*\d|\d", "9", text)
    text = re.sub(r"[^\W\d_]+", lambda m: "A" if m[0][:1].isupper() else "a", text)
    text = re.sub(r"\$\s*9|9\s*\$", "$9", text)
    short: str = re.sub(r"((?:A|a)(?: |$))(?:(?:A|a)(?: |$))+", "W ", text)
    return short.strip()[:40]


def histogram(values: Iterable[str]) -> dict[str, float]:
    counts = Counter(shape(value) for value in values if value)
    total = sum(counts.values()) or 1
    return {key: round(count / total, 4) for key, count in counts.most_common(12)}


def units(values: Sequence[str]) -> set[str]:
    """Words around most of the numbers: `comments` in `54 comments`. Currencies do not count."""
    counts = Counter(
        word for v in values for word in set(re.findall(r"[^\W\d_]{2,}", _CURRENCY.sub(" ", v)))
    )
    return {word.casefold() for word, count in counts.items() if count >= 0.5 * len(values)}


def alike(left: dict[str, float], right: dict[str, float]) -> float:
    """Cosine of two histograms."""
    shared = sum(left[key] * right[key] for key in left.keys() & right.keys())
    size = sqrt(sum(v * v for v in left.values())) * sqrt(sum(v * v for v in right.values()))
    return shared / size if size else 0.0


def length_alike(left: float, values: Sequence[str]) -> float:
    right = sum(map(len, values)) / len(values) if values else 0
    return min(left, right) / max(left, right) if left and right else 0.0
