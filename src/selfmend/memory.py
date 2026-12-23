"""What is remembered about a site between runs."""

from __future__ import annotations

import gzip
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

from lxml.html import HtmlElement
from pydantic import BaseModel, Field, ValidationError

from selfmend.errors import SelfmendError
from selfmend.page import tokens
from selfmend.shape import alike, histogram, normal, units

_KEEP = 400


class Target(BaseModel):
    """`h3.title`, or `a.cover@href` for an attribute. An empty selector is the item."""

    selector: str
    attribute: str | None = None
    strip: str | None = Field(default=None, description="Pattern cut out of the text")

    @classmethod
    def parse(cls, text: str) -> Target:
        selector, _, attribute = text.partition("@")
        return cls(selector=selector.strip(), attribute=attribute.strip() or None)

    def __str__(self) -> str:
        place = f"{self.selector}@{self.attribute}" if self.attribute else self.selector
        return f"{place} without /{self.strip}/" if self.strip else place


class Plan(BaseModel):
    """One way of reading the site: where the items are, where the fields are."""

    item: str
    fields: dict[str, Target]


class FieldMemory(BaseModel):
    values: list[str] = []
    shapes: dict[str, float] = {}
    tokens: dict[str, float] = {}
    attribute: str | None = None
    fill: float = 0
    unique: float = 0
    length: float = 0
    units: set[str] = set()
    steady: float = Field(default=1, description="How alike two halves of one page are")


class Snapshot(BaseModel):
    """A page and the plan that read it, to show what changed."""

    html: str
    url: str
    plan: Plan

    @classmethod
    def load(cls, path: Path) -> Snapshot | None:
        try:
            return cls.model_validate_json(gzip.decompress(path.read_bytes()))
        except (FileNotFoundError, gzip.BadGzipFile, EOFError, ValidationError):
            return None  # only the report needs it

    def save(self, path: Path) -> None:
        path.write_bytes(gzip.compress(self.model_dump_json().encode(), mtime=0))


class Memory(BaseModel):
    version: Literal[1] = 1
    plans: list[Plan] = Field(default=[], description="Every plan that ever worked, newest first")
    fields: dict[str, FieldMemory] = {}
    items: float = 0
    runs: int = 0

    @classmethod
    def load(cls, path: Path) -> Memory:
        try:
            return cls.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            return cls()
        except ValidationError as error:
            raise SelfmendError(f"{path} is damaged; delete it to start over") from error

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Never leave half a file behind.
        draft = path.with_suffix(".tmp")
        draft.write_text(self.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")
        draft.replace(path)

    def learn(
        self,
        plan: Plan,
        rows: Sequence[Mapping[str, str]],
        elements: Mapping[str, Sequence[HtmlElement]],
    ) -> None:
        """Remember a page that was read well."""
        self.plans = [plan, *(p for p in self.plans if p != plan)][:6]
        self.runs += 1
        self.items = len(rows) if self.items == 0 else 0.7 * self.items + 0.3 * len(rows)
        for name, target in plan.fields.items():
            values = [row[name] for row in rows if row[name]]
            if not values:
                continue
            old = self.fields.get(name, FieldMemory())
            fresh = [normal(value)[:300] for value in values]
            counts: dict[str, float] = {}
            for element in elements[name]:
                for token in tokens(element):
                    counts[token] = counts.get(token, 0) + 1 / len(elements[name])
            self.fields[name] = FieldMemory(
                values=list(dict.fromkeys([*fresh, *old.values]))[:_KEEP],
                shapes=histogram(values),
                tokens={key: round(share, 3) for key, share in counts.items() if share >= 0.3},
                attribute=target.attribute,
                fill=len(values) / len(rows),
                unique=len(set(values)) / len(values),
                length=sum(map(len, values)) / len(values),
                units=units(values),
                steady=alike(histogram(values[::2]), histogram(values[1::2]))
                if len(values) >= 6
                else 1,
            )
