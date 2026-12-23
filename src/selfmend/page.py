"""An HTML page prepared for comparison: text, words and groups of alike elements."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from copy import deepcopy
from functools import cached_property
from urllib.parse import urljoin

import lxml.html
from cssselect import SelectorError
from lxml import etree
from lxml.html import HtmlElement

from selfmend.errors import SelfmendError
from selfmend.shape import digits

_SKIP = {"script", "style", "noscript", "template", "head", "svg", "path"}
_WORD = re.compile(r"[a-z]{2,}")
# Attributes whose value names a thing rather than holding data.
_NAMING = ("id", "class", "itemprop", "name", "role", "rel", "data-testid", "data-test", "data-qa")
LINKS = ("href", "src", "data-src")
Signature = tuple[str, ...]


def squash(text: str) -> str:
    return " ".join(text.split())


def looks_generated(name: str, among: Collection[str] = ()) -> bool:
    """`css-1x9kq2`, `sc-bdVaJa`, `Card_title__3kP9z`: names a build tool made up.

    `among` are the other classes of the element: styled-components puts a
    random word like `hgjcbi` next to its `sc-` marker.
    """
    if re.fullmatch(r"[a-zA-Z]{5,7}", name) and any(re.match(r"sc-\w{6,}", c) for c in among):
        return True
    if re.match(r"(?:sc|css)-\w{6,}", name):
        return True
    tail = re.split(r"[-_]+", name)[-1]
    if re.search(r"\d", tail) and re.search(r"[a-zA-Z]", tail) and len(tail) >= 4:
        return True
    # Vowels are rare in random letters, and humans do not switch case at random.
    mixed = (
        re.search(r"[a-z][A-Z]", tail)
        and len(tail) in (5, 6, 7)
        and name.count("-") + name.count("_") > 0
    )
    return bool(mixed) or (len(tail) >= 5 and not re.search(r"[aeiouyAEIOUY]", tail))


def words(name: str) -> set[str]:
    """`product-cardTitle` is about product, card and title."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower()
    return set(_WORD.findall(spaced))


class Page:
    @classmethod
    def join(cls, pages: Sequence[Page]) -> Page:
        """One document with a body per page.

        One product page proves little. Ten of them, side by side, are a list
        like any other, whose items are the bodies.
        """
        joined = cls("<html></html>", pages[0].url if pages else "")
        joined.html = pages[0].html if pages else ""
        for body in list(joined.root):
            joined.root.remove(body)
        for page in pages:
            copy = deepcopy(page.root)
            if page.url:
                copy.make_links_absolute(page.url, handle_failures="ignore")
            for body in copy.findall("body"):
                body.set("data-page", page.url)
                joined.root.append(body)
        return joined

    def __init__(self, html: str, url: str = "") -> None:
        self.url = url
        self.html = html
        # An encoding declaration in a str is an error for lxml; the text is decoded already.
        text = re.sub(r"^\s*<\?xml[^>]*\?>", "", html)
        try:
            self.root: HtmlElement = lxml.html.document_fromstring(text)
        except (etree.ParserError, ValueError) as error:
            raise SelfmendError("the page is empty or not HTML") from error

    def select(self, selector: str, scope: HtmlElement | None = None) -> list[HtmlElement]:
        try:
            return list((self.root if scope is None else scope).cssselect(selector))
        except SelectorError as error:
            raise SelfmendError(f"bad CSS selector {selector!r}: {error}") from error

    @cached_property
    def elements(self) -> list[HtmlElement]:
        def walk(node: HtmlElement) -> Iterator[HtmlElement]:
            for child in node:
                if isinstance(child.tag, str) and child.tag not in _SKIP:
                    yield child
                    yield from walk(child)

        return [element for body in self.root.iter("body") for element in walk(body)]

    def value(self, element: HtmlElement, attribute: str | None) -> str:
        if attribute == "page":
            body = next(element.iterancestors("body"), element)
            return body.get("data-page") or self.url
        if attribute is None:
            return squash(str(element.text_content()))
        raw = squash(element.get(attribute) or "")
        return urljoin(self.url, raw) if raw and attribute in LINKS else raw

    @cached_property
    def numbers(self) -> frozenset[str]:
        """Every number that stands alone in an element, to tell how common a match is."""
        texts = (squash(e.text or "") for e in self.elements if len(e) == 0)
        return frozenset(digits(text) for text in texts if 0 < len(text) <= 24) - {""}

    @cached_property
    def groups(self) -> list[list[HtmlElement]]:
        """Elements that may play the same part, in several readings.

        By the full way down with class names, by tags alone, by the element and
        its parent only (one featured card with an extra class would otherwise
        split every field in two), and by place among siblings, for markup
        without any class names.
        """
        readings: list[dict[Signature, list[HtmlElement]]] = [defaultdict(list) for _ in range(5)]
        ways: dict[HtmlElement, tuple[Signature, Signature]] = {}
        for element in self.elements:
            above = element.getparent()
            named, plain = ways.get(above, ((), ())) if above is not None else ((), ())
            step = self._step(element)
            ways[element] = ((*named, step), (*plain, str(element.tag)))
            full, tags = ways[element]
            placed = (*full, str(1 + sum(1 for _ in element.itersiblings(preceding=True))))
            for reading, signature in zip(
                readings, (full, tags, full[-2:], (step,), placed), strict=True
            ):
                reading[signature].append(element)
        found: dict[tuple[int, ...], list[HtmlElement]] = {}
        for reading in readings:
            for group in reading.values():
                found.setdefault(tuple(map(id, group)), group)
        return list(found.values())

    def _step(self, element: HtmlElement) -> str:
        # State classes (`active`, `is-new`) differ between equal items.
        classes = sorted(
            c
            for c in element.classes
            if not re.match(r"(?:is|has|js)-|active|selected|first|last|odd|even", c)
        )
        return ".".join((str(element.tag), *classes[:3]))


def tokens(element: HtmlElement) -> set[str]:
    """Words that hint at what an element holds: names, and the label before it."""
    found = {f"<{element.tag!s}>"}
    node: HtmlElement | None = element
    for depth in range(2):
        if node is None:
            break
        for attribute in _NAMING:
            for name in (node.get(attribute) or "").split():
                if not looks_generated(name, node.classes):
                    found |= {w if depth == 0 else f"^{w}" for w in words(name)}
        node = node.getparent()
    before = element.getprevious()
    label = (
        squash(before.text_content()) if before is not None and isinstance(before.tag, str) else ""
    )
    if 0 < len(label) <= 24:
        found |= {f"label:{w}" for w in words(label)}
    return found
