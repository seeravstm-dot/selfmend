"""Text that stuck to a value: `1. The Godfather`, `Brand: Klint`, `9.2 (2.6M)`."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from functools import lru_cache

_TOKEN = re.compile(r"\d[\d.,]*[KMB]?\b\.?|\w+|[^\w\s]")
_NUMBER = r"\d[\d.,]*[KMB]?\b\.?"
_LONGEST = 4
_SHARE = 0.9


@lru_cache(maxsize=512)
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def strip(pattern: str | None, value: str) -> str:
    return _compiled(pattern).sub("", value).strip() if pattern else value


def _common(rows: Sequence[Sequence[str]]) -> list[str]:
    """Tokens nearly all rows start with; numbers count as equal."""
    found: list[str] = []
    for place in range(_LONGEST):
        here = [row[place] for row in rows if len(row) > place + 1]
        if len(here) < _SHARE * len(rows):
            break
        general = ["#" if token[0].isdigit() else token for token in here]
        top = max(set(general), key=general.count)
        if general.count(top) < _SHARE * len(rows):
            break
        found.append(top)
    return found


def _pattern(before: Sequence[str], after: Sequence[str]) -> str:
    def write(token: str) -> str:
        return _NUMBER if token == "#" else re.escape(token)

    sides = []
    if before:
        sides.append("^" + "".join(rf"{write(t)}\s*" for t in before))
    if after:
        sides.append("".join(rf"\s*{write(t)}" for t in after) + "$")
    return "|".join(sides)


def patterns(values: Sequence[str]) -> Iterator[str]:
    """Ways to cut what the values have in common at either end, shortest first."""
    rows = [_TOKEN.findall(value) for value in values if value]
    if len(rows) < 4:
        return
    before = _common(rows)
    after = _common([row[::-1] for row in rows])[::-1]
    sizes = [(i, j) for i in range(len(before) + 1) for j in range(len(after) + 1) if i + j]
    for i, j in sorted(sizes, key=sum):
        yield _pattern(before[:i], after[len(after) - j :])


def best(values: Sequence[str], key: Callable[[str], str], known: set[str]) -> str | None:
    """The cut that turns the most values into known ones, if any does."""

    def hits(pattern: str | None) -> int:
        found = [key(strip(pattern, value)) for value in values]
        # Ratings repeat a lot, so values are counted, not different values.
        return sum(value in known for value in found) if len(known.intersection(found)) > 2 else 0

    whole = hits(None)
    if whole >= 0.5 * len(values):
        return None
    winner, most = None, max(whole + 1, 0.1 * len(values))
    for pattern in patterns(values):
        count = hits(pattern)
        # On a tie the longer cut leaves less rubbish around the value.
        if count >= most:
            winner, most = pattern, count
    return winner
