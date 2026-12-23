"""How often is a repair right, wrong or refused? Measured on random redesigns."""

from __future__ import annotations

import tempfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from selfmend.designs import Designer, Product, catalogue, restock
from selfmend.errors import SelfmendError
from selfmend.scraper import Result, Scraper, Spec, Value, read_plain

URL = "https://shop.example/"
FIELDS = ("title", "maker", "price", "rating", "url")


@dataclass(slots=True)
class Score:
    counts: Counter[str] = field(default_factory=Counter)
    """right, refused, wrong: one count per field and redesign."""
    plain: Counter[str] = field(default_factory=Counter)
    """What the old selectors alone give on the same pages: right, empty, wrong."""
    wrong: list[tuple[int, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.counts.total()

    def share(self, kind: str) -> float:
        return self.counts[kind] / self.total if self.total else 0.0


def truth(design: Designer, product: Product) -> dict[str, Value]:
    return {
        "title": product.title,
        "maker": product.maker,
        "price": product.price,
        "rating": product.rating,
        "url": URL.rstrip("/") + design.href(product),
    }


def readable(design: Designer, products: list[Product]) -> bool:
    """Are the hand-written selectors of this design right to begin with?"""
    try:
        records = read_plain(design.spec("check"), design.render(products), URL)
    except SelfmendError:
        return False
    return records == [truth(design, product) for product in products]


def redesigns(
    count: int, *, drop: bool = False, start: int = 0
) -> Iterator[tuple[int, Designer, Designer, str]]:
    """Pairs of unrelated designs. With `drop` the second one lost a field."""
    seed, made = start, 0
    while made < count:
        seed += 1
        gone = FIELDS[seed % 4] if drop else ""
        before, after = Designer(seed), Designer(100_000 + seed, drop=gone or None)
        if readable(before, catalogue(seed)):
            made += 1
            yield seed, before, after, gone


def visit(spec: Spec, first: str, second: str, *, min_confidence: float = 0.6) -> Result:
    """Scrape a page, then the page it turned into, with a fresh memory."""
    with tempfile.TemporaryDirectory(prefix="selfmend-") as folder:
        scraper = Scraper(spec, memory=Path(folder), min_confidence=min_confidence)
        scraper.parse(first, URL)
        return scraper.parse(second, URL, partial=True)


def measure(
    count: int,
    share_kept: float,
    min_confidence: float = 0.6,
    *,
    drop: bool = False,
    start: int = 0,
) -> Score:
    """Redesign `count` shops while `share_kept` of their products stay on sale."""
    score = Score()
    for seed, before, after, gone in redesigns(count, drop=drop, start=start):
        products = catalogue(seed)
        later = restock(products, share_kept, seed)
        wanted = [truth(after, product) for product in later]
        html = after.render(later)
        spec = before.spec("shop")
        result = visit(spec, before.render(products), html, min_confidence=min_confidence)
        plain = read_plain(spec, html, URL)
        for name in FIELDS:
            right = [row[name] for row in wanted]
            old = [row[name] for row in plain]
            score.plain["empty" if not any(old) else "right" if old == right else "wrong"] += 1
            if name in result.refused:
                # For a field that is gone, saying so is the right answer. Finding it
                # elsewhere, such as the title under the picture, is right as well.
                score.counts["right" if name == gone else "refused"] += 1
                continue
            good = [record[name] for record in result.records] == right
            score.counts["right" if good else "wrong"] += 1
            if not good:
                score.wrong.append((seed, name))
    return score


def false_alarms(count: int, start: int = 0) -> int:
    """Shops whose design stayed while every product was replaced: nothing to repair."""
    alarms = 0
    for seed, design, _, _ in redesigns(count, start=start):
        result = visit(
            design.spec("shop"), design.render(catalogue(seed)), design.render(catalogue(-seed))
        )
        alarms += bool(result.repairs or result.refused)
    return alarms
