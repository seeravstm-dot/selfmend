"""Write a selector for elements that were found some other way."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from itertools import combinations

from lxml.html import HtmlElement

from selfmend.page import Page, looks_generated

_STABLE = ("itemprop", "data-testid", "data-test", "data-qa", "rel", "role", "name")


def _quote(name: str) -> str:
    return re.sub(r"([^\w-])", r"\\\1", re.sub(r"^(\d)", lambda m: f"\\3{m[1]} ", name))


def _common(elements: Sequence[HtmlElement]) -> list[str]:
    """Simple selectors all elements share, the ones likely to last first."""
    first = elements[0]
    found: list[str] = []
    for attribute in _STABLE:
        value = first.get(attribute)
        if value and '"' not in value and all(e.get(attribute) == value for e in elements):
            found.append(f'[{attribute}="{value}"]')
    shared = set(first.classes).intersection(*(set(e.classes) for e in elements))
    made_up = {c for c in shared if looks_generated(c, shared)}
    found += [f".{_quote(c)}" for c in sorted(shared - made_up, key=lambda c: (len(c), c))]
    tags = {str(e.tag) for e in elements}
    if len(tags) == 1:
        found.append(tags.pop())
    # Generated names work today, so they are better than nothing.
    found += [f".{_quote(c)}" for c in sorted(made_up)]
    return found


def _simple(elements: Sequence[HtmlElement]) -> Iterator[str]:
    parts = _common(elements)
    yield from parts
    tag = next((p for p in parts if re.match(r"[a-z]", p)), "")
    others = [p for p in parts if p != tag]
    yield from (f"{tag}{p}" for p in others if tag)
    yield from (f"{a}{b}" for a, b in combinations(others[:4], 2))
    if tag:
        places = {_place(e) for e in elements}
        if len(places) == 1:
            yield f"{tag}:nth-of-type({places.pop()})"


def _place(element: HtmlElement) -> int:
    return 1 + sum(e.tag == element.tag for e in element.itersiblings(preceding=True))


def item_selector(page: Page, items: Sequence[HtmlElement]) -> str | None:
    """A selector that matches exactly these elements in the page."""
    wanted = set(items)

    def exact(selector: str) -> bool:
        return set(page.select(selector)) == wanted

    options = list(_simple(items))
    for option in options:
        if exact(option):
            return option
    above = [e.getparent() for e in items]
    for _ in range(3):
        parents = [p for p in above if p is not None]
        if len(parents) != len(items):
            break
        for outer in _simple(list(dict.fromkeys(parents))):
            for option in options:
                for join in (" > ", " "):
                    if exact(f"{outer}{join}{option}"):
                        return f"{outer}{join}{option}"
        above = [p.getparent() for p in parents]
    return None


def field_selector(
    page: Page, pairs: Sequence[tuple[HtmlElement, HtmlElement]], items: Sequence[HtmlElement]
) -> str | None:
    """A selector whose first match inside each item is the wanted element.

    `pairs` are (item, element). Items without the field must stay without it.
    """
    wanted = dict(pairs)
    if all(item is element for item, element in pairs):
        return ""

    def right(selector: str) -> bool:
        for item in items:
            found = [e for e in page.select(selector, item) if e is not item]
            if (found[0] if found else None) is not wanted.get(item):
                return False
        return True

    elements = [element for _, element in pairs]
    options = list(_simple(elements))
    for option in options:
        if right(option):
            return option
    parents = [e.getparent() for e in elements]
    if all(p is not None and p is not i for p, (i, _) in zip(parents, pairs, strict=True)):
        outers = list(_simple([p for p in parents if p is not None]))
        for outer in outers:
            for option in options:
                if right(f"{outer} > {option}"):
                    return f"{outer} > {option}"
    # The exact way down from the item.
    ways = {_way(item, element) for item, element in pairs}
    for way in sorted(ways, key=len):
        if right(way):
            return way
    return None


def _way(item: HtmlElement, element: HtmlElement) -> str:
    steps = []
    node: HtmlElement | None = element
    while node is not None and node is not item:
        steps.append(f"{node.tag!s}:nth-of-type({_place(node)})")
        node = node.getparent()
    return " > ".join(reversed(steps))
