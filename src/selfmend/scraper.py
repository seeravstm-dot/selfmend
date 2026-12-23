"""Read pages with a plan, notice when it stops working, and repair it."""

from __future__ import annotations

import tomllib
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, Self

import structlog
from lxml.html import HtmlElement
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from selfmend import affix
from selfmend.errors import CannotMendError, SelfmendError
from selfmend.memory import FieldMemory, Memory, Plan, Snapshot, Target
from selfmend.mend import Mended, Repair, comparison, mend
from selfmend.page import Page
from selfmend.shape import alike, histogram, normal, number

log = structlog.get_logger()
Value = str | Decimal | None


class FieldSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    select: str
    strip: str | None = Field(default=None, description="Pattern to cut out of the text")
    type: Literal["text", "number"] = "text"
    required: bool = True


class Spec(BaseModel):
    """What to collect. This is the file a person writes."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[\w.-]+$")
    item: str
    fields: dict[str, FieldSpec] = Field(min_length=1)
    urls: list[str] = []

    @field_validator("fields", mode="before")
    @classmethod
    def _short_form(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        return {k: {"select": v} if isinstance(v, str) else v for k, v in value.items()}

    @classmethod
    def load(cls, path: Path) -> Self:
        try:
            return cls.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))
        except OSError as error:
            raise SelfmendError(f"cannot read {path}: {error.strerror}") from error
        except tomllib.TOMLDecodeError as error:
            raise SelfmendError(f"{path}: {error}") from error
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            raise SelfmendError(f"{path}: {where}: {first['msg']}") from error

    @property
    def plan(self) -> Plan:
        fields = {
            name: Target.parse(field.select).model_copy(update={"strip": field.strip})
            for name, field in self.fields.items()
        }
        return Plan(item=self.item, fields=fields)


@dataclass(slots=True)
class Reading:
    plan: Plan
    items: list[HtmlElement]
    rows: list[dict[str, str]]
    elements: dict[str, list[HtmlElement]]


@dataclass(slots=True)
class Result:
    records: list[dict[str, Value]]
    repairs: list[Repair]
    refused: dict[str, str]
    plan: Plan
    page: Page
    before: Snapshot | None
    """The last page that was read before the repair."""

    @property
    def after(self) -> Snapshot:
        return Snapshot(html=self.page.html, url=self.page.url, plan=self.plan)


def read(page: Page, plan: Plan) -> Reading:
    items = page.select(plan.item)
    rows: list[dict[str, str]] = []
    elements: dict[str, list[HtmlElement]] = {name: [] for name in plan.fields}
    for item in items:
        row = {}
        for name, target in plan.fields.items():
            found = (
                [e for e in page.select(target.selector, item) if e is not item]
                if target.selector
                else [item]
            )
            text = page.value(found[0], target.attribute) if found else ""
            row[name] = affix.strip(target.strip, text)
            if row[name]:
                elements[name].append(found[0])
        rows.append(row)
    return Reading(plan, items, rows, elements)


def ailments(reading: Reading, memory: Memory) -> dict[str, str]:
    """Fields that no longer look like themselves, with the reason.

    A selector that matches nothing is the easy case. The expensive one matches
    something else: the old price, or a button.
    """
    if not reading.rows:
        return dict.fromkeys(reading.plan.fields, "no items")
    found: dict[str, str] = {}
    for name in reading.plan.fields:
        values = [row[name] for row in reading.rows if row[name]]
        remembered = memory.fields.get(name)
        if remembered is None:
            continue
        fill = len(values) / len(reading.rows)
        if fill < 0.5 * remembered.fill:
            found[name] = f"filled in {fill:.0%} of items, was {remembered.fill:.0%}"
            continue
        if _familiar(remembered, values) >= 0.2:
            continue
        if alike(remembered.shapes, histogram(values)) < 0.15 * remembered.steady:
            found[name] = f"values look different, for example {values[0][:40]!r}"
        elif len(values) >= 4 and len(set(values)) / len(values) < 0.2 * remembered.unique:
            found[name] = f"the same value everywhere: {values[0][:40]!r}"
    return found | _strangers(reading, memory, found)


def _strangers(reading: Reading, memory: Memory, ill: Collection[str]) -> dict[str, str]:
    """Known titles next to makers nobody has heard of: the maker column is another one now.

    Only for text that repeats, such as makers or categories. New titles are normal, and
    in a sale all prices change at once.
    """
    familiar: dict[str, float] = {}
    for name in reading.plan.fields.keys() & memory.fields.keys() - set(ill):
        values = [row[name] for row in reading.rows if row[name]]
        if len(values) >= 4:
            familiar[name] = _familiar(memory.fields[name], values)
    telling = {n: share for n, share in familiar.items() if memory.fields[n].unique > 0.8}
    if not telling:
        return {}
    witness = max(telling, key=lambda name: telling[name])
    if telling[witness] < 0.3:
        return {}
    return {
        name: f"no known values, while {witness} has {telling[witness]:.0%}"
        for name, share in familiar.items()
        if share == 0
        and memory.fields[name].unique <= 0.8
        and comparison(memory.fields[name]) is normal
    }


def _familiar(remembered: FieldMemory, values: Sequence[str]) -> float:
    """Share of the values that were seen before."""
    key = comparison(remembered)
    # What the key cannot read, such as three numbers in one text, was not seen before.
    now = {key(value) or normal(value) for value in values}
    return len(now & {key(v) for v in remembered.values}) / len(now) if now else 0.0


def _convert(row: Mapping[str, str], spec: Spec) -> dict[str, Value]:
    found: dict[str, Value] = {}
    for name, field in spec.fields.items():
        text = row.get(name, "")
        if field.type == "number":
            found[name] = number(text)
        else:
            found[name] = text or None
    return found


def read_plain(spec: Spec, html: str, url: str = "") -> list[dict[str, Value]]:
    """The records the selectors of the spec give, with no memory and no repair."""
    return [_convert(row, spec) for row in read(Page(html, url), spec.plan).rows]


class Scraper:
    """
    shop = Scraper(Spec(name="shop", item="article", fields={"title": "h2", "price": ".price"}))
    result = shop.parse(html, url)
    result.records, result.repairs
    """

    def __init__(
        self, spec: Spec, *, memory: Path = Path(".selfmend"), min_confidence: float = 0.6
    ) -> None:
        self.spec = spec
        self.path = memory / f"{spec.name}.json"
        self.snapshot = memory / f"{spec.name}.html.gz"
        self.memory = Memory.load(self.path)
        self.min_confidence = min_confidence

    def parse(
        self, html: str, url: str = "", *, partial: bool = False, learn: bool = True
    ) -> Result:
        """Records of a page.

        Raises CannotMendError when a required field is lost and no repair is
        convincing. With `partial` the field stays empty instead. Without
        `learn` nothing is remembered.
        """
        return self._parse(Page(html, url), partial=partial, learn=learn)

    def parse_pages(
        self, pages: Sequence[tuple[str, str]], *, partial: bool = False, learn: bool = True
    ) -> Result:
        """Records of several (html, url) pages of the same kind.

        Pages with one record each (`item = "body"`) are judged together: a
        single product says little about where its price is, ten say a lot.
        """
        if self.spec.item == "body":
            joined = Page.join([Page(html, url) for html, url in pages])
            return self._parse(joined, partial=partial, learn=learn)
        results = [self.parse(html, url, partial=partial, learn=learn) for html, url in pages]
        whole = results[0]
        for result in results[1:]:
            whole.records += result.records
            known = {(repair.field, repair.new) for repair in whole.repairs}
            whole.repairs += [r for r in result.repairs if (r.field, r.new) not in known]
            whole.refused |= result.refused
        return whole

    def _parse(self, page: Page, *, partial: bool, learn: bool) -> Result:
        plans = [self.spec.plan]
        plans += [
            p
            for p in self.memory.plans
            if p != plans[0] and p.fields.keys() == plans[0].fields.keys()
        ]
        # A site may switch between designs, so every plan that ever worked is tried.
        readings = [read(page, plan) for plan in plans]
        problems = [ailments(reading, self.memory) for reading in readings]
        best = min(range(len(plans)), key=lambda i: (len(problems[i]), i))
        reading, broken = readings[best], problems[best]
        repairs: list[Repair] = []
        refused: dict[str, str] = {}
        before: Snapshot | None = None

        if not self.memory.runs:
            self._first_run(reading)
        elif broken:
            log.info("the page changed", site=self.spec.name, fields=broken)
            before = Snapshot.load(self.snapshot)
            healthy = len(broken) < len(reading.plan.fields)
            items = reading.items if healthy or self.spec.item == "body" else None

            def repair(fields: set[str]) -> Mended:
                return mend(
                    page, self.memory, reading.plan, broken=fields, items=items,
                    min_confidence=self.min_confidence,
                )  # fmt: skip

            fixed = repair(set(broken))
            # With the titles back, a field that only looked healthy may be exposed.
            exposed = ailments(read(page, fixed.plan), self.memory).keys() - broken.keys()
            if exposed:
                fixed = repair(broken.keys() | exposed)
            repairs, refused = fixed.repairs, fixed.refused
            lost = [n for n in refused if self.spec.fields[n].required]
            if lost and not partial:
                reasons = "; ".join(f"{name}: {refused[name]}" for name in lost)
                raise CannotMendError(
                    f"{self.spec.name} changed and could not be repaired. {reasons}"
                )
            reading = read(page, fixed.plan)
            for row in reading.rows:
                row.update(dict.fromkeys(refused, ""))

        if learn and not refused:
            self.memory.learn(reading.plan, reading.rows, reading.elements)
            self.memory.save(self.path)
            Snapshot(html=page.html, url=page.url, plan=reading.plan).save(self.snapshot)
        return Result(
            records=[_convert(row, self.spec) for row in reading.rows],
            repairs=repairs,
            refused=refused,
            plan=reading.plan,
            page=page,
            before=before,
        )

    def _first_run(self, reading: Reading) -> None:
        """Nothing is known yet, so the selectors have to be right."""
        if not reading.rows:
            raise SelfmendError(
                f"item selector {reading.plan.item!r} matches nothing on the first page"
            )
        for name, field in self.spec.fields.items():
            if field.required and not reading.elements[name]:
                raise SelfmendError(
                    f"selector {field.select!r} for {name} matches nothing on the first page"
                )
