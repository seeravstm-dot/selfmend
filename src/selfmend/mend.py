"""Find the fields again after a redesign.

Three kinds of evidence, strongest first:

* content: the shop looks different, but it still sells the same mugs. Values
  seen on earlier runs point at the element that holds them now;
* shape: a price still looks like a price;
* structure: names and labels often survive (`price` in `card__price--now`).

Elements are judged in groups, not one by one. A single heading that says
"Blue Mug" may be a coincidence, forty of them in equal places are not.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from lxml.html import HtmlElement

from selfmend import affix
from selfmend.memory import FieldMemory, Memory, Plan, Target
from selfmend.page import LINKS, Page, tokens
from selfmend.selectors import field_selector, item_selector
from selfmend.shape import alike, digits, histogram, length_alike, link_key, normal, units


@dataclass(slots=True)
class Candidate:
    """A group of elements that may hold a field."""

    elements: list[HtmlElement]
    attribute: str | None
    strip: str | None
    values: list[str]
    content: float
    shape: float
    structure: float
    score: float


@dataclass(slots=True)
class Repair:
    field: str
    old: str
    new: str
    confidence: float
    evidence: str


@dataclass(slots=True)
class Mended:
    plan: Plan
    repairs: list[Repair] = field(default_factory=list)
    refused: dict[str, str] = field(default_factory=dict)


def comparison(remembered: FieldMemory) -> Callable[[str], str]:
    """How two values of this field are compared."""
    if remembered.attribute in LINKS:
        return link_key
    numeric = [v for v in remembered.values if len(v) <= 24 and digits(v)]
    if remembered.values and len(numeric) >= 0.8 * len(remembered.values):
        return digits
    return normal


def _attributes(remembered: FieldMemory, elements: Sequence[HtmlElement]) -> list[str | None]:
    """Where the value may have moved. A link never becomes a picture."""
    kin: tuple[str | None, ...] = (None, "content", "title", "datetime", "alt", "value")
    if remembered.attribute == "href":
        kin = ("href",)
    elif remembered.attribute in ("src", "data-src"):
        kin = ("src", "data-src")
    return [name for name in kin if name is None or any(e.get(name) for e in elements[:5])]


def _structure(remembered: FieldMemory, elements: Sequence[HtmlElement]) -> float:
    sample = elements[:: max(1, len(elements) // 8)][:8]
    counts: Counter[str] = Counter(token for e in sample for token in tokens(e))
    now = {token: count / len(sample) for token, count in counts.items()}
    before = remembered.tokens
    # A tag says less than a name somebody chose.
    weight = {
        t: 0.3 if t.startswith("<") else 0.5 if t.startswith("^") else 1.0 for t in {*now, *before}
    }
    both = sum(w * min(now.get(t, 0), before.get(t, 0)) for t, w in weight.items())
    either = sum(w * max(now.get(t, 0), before.get(t, 0)) for t, w in weight.items())
    return both / either if either else 0.0


def _judge(
    remembered: FieldMemory, known: set[str], key: Callable[[str], str],
    elements: list[HtmlElement], attribute: str | None, cut: str | None, values: list[str],
    expected: float, numbers: frozenset[str],
) -> Candidate | None:  # fmt: skip
    filled = [value for value in values if value]
    if not filled:
        return None
    # A value that cannot be compared, such as two prices in one cell, counts as a miss.
    distinct = {key(value) or normal(value) for value in filled}
    hits = len(distinct & known)
    content = hits / min(len(distinct), len(known)) if distinct and known else 0.0
    same_unit = foreign = False
    if key is digits:
        # Small numbers match by accident. How often do the others on this page?
        others = numbers - distinct
        luck = len(others & known) / len(others) if others else 0.0
        content = max(0.0, (content - luck) / (1 - luck)) if luck < 1 else 0.0
        said = units(filled)
        if said and remembered.units:
            # `4 hours ago` is no number of comments, `54 comments` most likely is.
            same_unit, foreign = bool(said & remembered.units), not said & remembered.units
    # Two lucky hits out of two prove little when forty were expected.
    content *= min(1.0, len(distinct) / max(1.0, min(len(known), 0.5 * expected)))
    unique = len(set(filled)) / len(filled)
    if attribute in LINKS:
        # The format of an address says little. That each item has its own does.
        shape = unique if len(filled) > 1 else alike(remembered.shapes, histogram(filled))
    else:
        shape = alike(remembered.shapes, histogram(filled))
    length = length_alike(remembered.length, filled)
    structure = _structure(remembered, elements)

    by_content = 0.65 * min(1.0, content / 0.4) + 0.2 * shape + 0.15 * structure
    by_looks = 0.85 * (0.45 * shape + 0.15 * length + 0.4 * structure) + 0.2 * same_unit
    score = min(1.0, max(by_content if hits else 0.0, by_looks))
    if attribute != remembered.attribute:
        score *= 0.9
    if foreign:
        score *= 0.5
    if len(filled) >= 4 and remembered.unique > 0.8 and unique < 0.4:
        score *= 0.5  # forty times "Add to cart" is not a product name
    return Candidate(elements, attribute, cut, values, content, shape, structure, score)


def candidates(page: Page, memory: Memory, name: str, limit: int = 12) -> list[Candidate]:
    remembered = memory.fields[name]
    key = comparison(remembered)
    known = {key(value) for value in remembered.values} - {""}
    longest = max((len(v) for v in remembered.values), default=100) * 4 + 80
    found: list[Candidate] = []
    for elements in page.groups:
        for attribute in _attributes(remembered, elements):
            values = [page.value(e, attribute) for e in elements]
            if sum(map(len, values)) / len(values) > longest:
                continue
            cut = affix.best(values, key, known) if known and attribute not in LINKS else None
            values = [affix.strip(cut, value) for value in values]
            candidate = _judge(
                remembered,
                known,
                key,
                elements,
                attribute,
                cut,
                values,
                max(memory.items, 1),
                page.numbers,
            )
            if candidate is not None and candidate.score > 0.15:
                found.append(candidate)
    found.sort(key=lambda c: -c.score)
    return found[:limit]


def containers(page: Page, anchors: Sequence[HtmlElement]) -> list[HtmlElement]:
    """The largest element around each anchor that holds no other anchor."""
    if len(anchors) == 1:
        body = page.root.find("body")
        return [body if body is not None else page.root]
    inside: Counter[HtmlElement] = Counter()
    chains = []
    for anchor in anchors:
        chain = [anchor, *anchor.iterancestors()]
        chains.append(chain)
        inside.update(chain)
    own = [[node for node in chain if inside[node] == 1] for chain in chains]
    if not all(own):
        return []
    # In a grid of rows, the only card of the last row would claim the row.
    kinds = Counter((len(chain), chain[-1].tag) for chain in own)
    (depth, tag), _ = kinds.most_common(1)[0]
    return [
        chain[min(depth, len(chain)) - 1]
        if chain[-1].tag != tag or len(chain) > depth
        else chain[-1]
        for chain in own
    ]


@dataclass(slots=True)
class _Fit:
    candidate: Candidate
    pairs: dict[HtmlElement, tuple[HtmlElement, str]]
    score: float


def _fit(candidate: Candidate, items: Mapping[HtmlElement, int], fill: float) -> _Fit | None:
    """How well a candidate spreads over the items: one each, none outside."""
    per_item: dict[HtmlElement, list[tuple[HtmlElement, str]]] = defaultdict(list)
    outside = 0
    for element, value in zip(candidate.elements, candidate.values, strict=True):
        node: HtmlElement | None = element
        while node is not None and node not in items:
            node = node.getparent()
        if node is None:
            outside += 1
        elif value:
            per_item[node].append((element, value))
    if not per_item:
        return None
    single = sum(len(found) == 1 for found in per_item.values()) / len(per_item)
    cover = min(1.0, len(per_item) / len(items) / max(fill, 0.05))
    within = 1 - outside / len(candidate.elements)
    score = candidate.score * (0.4 + 0.6 * single) * cover**0.7 * (0.7 + 0.3 * within)
    return _Fit(candidate, {item: found[0] for item, found in per_item.items()}, score)


def _best(
    found: Sequence[Candidate], items: Mapping[HtmlElement, int], remembered: FieldMemory
) -> tuple[_Fit, float] | None:
    """The best candidate, and how far the best different answer is behind."""
    fits = [fit for c in found if (fit := _fit(c, items, remembered.fill)) is not None]
    if not fits:
        return None
    # Among equals: visible text, then the innermost element.
    fits.sort(
        key=lambda f: (round(f.score, 2), f.candidate.attribute is None, _depth(f.candidate)),
        reverse=True,
    )
    best = fits[0]
    # Two links to one product with different tracking are the same answer.
    key = link_key if remembered.attribute == "href" else normal

    def agreement(rival: _Fit) -> float:
        shared = best.pairs.keys() & rival.pairs.keys()
        same = sum(key(best.pairs[item][1]) == key(rival.pairs[item][1]) for item in shared)
        return same / len(shared) if shared else 0.0

    # The same answer for more items is a better answer.
    for rival in fits[1:]:
        wider = len(rival.pairs) > len(best.pairs)
        if wider and rival.score >= 0.8 * fits[0].score and agreement(rival) == 1:
            best = rival
    gap = 1.0
    for rival in fits:
        if agreement(rival) < 0.9:
            gap = (best.score - rival.score) / best.score
            break
    return best, max(gap, 0.0)


def _depth(candidate: Candidate) -> int:
    return sum(1 for _ in candidate.elements[0].iterancestors())


def _evidence(candidate: Candidate) -> str:
    parts = []
    if candidate.content:
        parts.append(f"{candidate.content:.0%} known values")
    parts.append(f"{candidate.shape:.0%} same shape")
    parts.append(f"{candidate.structure:.0%} same names")
    return ", ".join(parts)


def mend(
    page: Page,
    memory: Memory,
    old: Plan,
    *,
    broken: set[str],
    items: Sequence[HtmlElement] | None,
    min_confidence: float,
) -> Mended:
    """Repair `broken` fields; with `items` None the items are found anew too."""
    names = [name for name in old.fields if name in memory.fields and name in broken]
    options = {name: candidates(page, memory, name) for name in names}
    result = Mended(plan=old.model_copy(deep=True))
    splits = [items] if items is not None else _splits(page, memory, options)
    if not splits:
        result.refused = dict.fromkeys(names, "nothing on the page resembles the old items")
        return result
    items = splits[0]
    if set(page.select(old.item)) != set(items):
        described = ((s, split) for split in splits if (s := item_selector(page, split)))
        selector, items = next(described, (None, items))
        if selector is None:
            result.refused = dict.fromkeys(names, "the items have no selector in common")
            return result
        result.repairs.append(Repair("(item)", old.item, selector, 1.0, f"{len(items)} items"))
        result.plan.item = selector

    index = {item: number for number, item in enumerate(items)}
    choices = {name: _best(options[name], index, memory.fields[name]) for name in names}
    # If the titles are the ones we know, the makers should be too.
    # Fields with few different values, such as makers, are known in any shop.
    telling = [c for n, c in choices.items() if c and memory.fields[n].unique > 0.8]
    continuity = max((c[0].candidate.content for c in telling), default=0.0)
    for name in names:
        choice = choices[name]
        if choice is None:
            result.refused[name] = "no candidate inside the items"
            continue
        fit, gap = choice
        # A close second answer means the evidence does not decide. No second
        # answer at all is evidence of its own.
        confidence = (
            min(0.99, fit.score + 0.2 * min(1.0, gap / 0.4))
            if gap >= 0.1
            else fit.score * (0.5 + 5 * gap)
        )
        link = fit.candidate.attribute in LINKS
        if not link and continuity >= 0.15 and fit.candidate.content < 0.25 * continuity:
            confidence *= 0.6
        if confidence < min_confidence:
            result.refused[name] = (
                f"best guess has confidence {confidence:.2f} ({_evidence(fit.candidate)})"
            )
            continue
        pairs = [(item, element) for item, (element, _) in fit.pairs.items()]
        selector = field_selector(page, pairs, items)
        if selector is None:
            result.refused[name] = "found, but no selector describes it"
            continue
        target = Target(
            selector=selector, attribute=fit.candidate.attribute, strip=fit.candidate.strip
        )
        result.plan.fields[name] = target
        if target == old.fields[name]:
            continue  # only the items had moved
        result.repairs.append(
            Repair(name, str(old.fields[name]), str(target), confidence, _evidence(fit.candidate))
        )
    if result.repairs and result.repairs[0].field == "(item)":
        known = [r.confidence for r in result.repairs[1:]]
        result.repairs[0].confidence = max(known, default=0.0)
    return result


def _splits(
    page: Page, memory: Memory, options: Mapping[str, Sequence[Candidate]]
) -> list[Sequence[HtmlElement]]:
    """Ways to cut the page into items, best first.

    The strongest candidates serve as anchors. A cut is good when every field
    has one value in every item.
    """
    found: dict[frozenset[HtmlElement], tuple[float, list[HtmlElement]]] = {}
    anchors = sorted((c for group in options.values() for c in group[:4]), key=lambda c: -c.score)
    for anchor in anchors[:12]:
        elements = [e for e, v in zip(anchor.elements, anchor.values, strict=True) if v]
        split = containers(page, elements)
        if not split or frozenset(split) in found:
            continue
        index = {item: number for number, item in enumerate(split)}
        if len(index) != len(split):
            continue
        total = 0.0
        for name, group in options.items():
            fits = [fit for c in group if (fit := _fit(c, index, memory.fields[name].fill))]
            total += max((fit.score for fit in fits), default=0.0)
        size = min(len(split), memory.items) / max(len(split), memory.items, 1)
        found[frozenset(split)] = (total / max(len(options), 1) * size**0.25, split)
    ranked = sorted(found.values(), key=lambda pair: -pair[0])
    return [split for score, split in ranked if score > 0.5 * ranked[0][0]]
