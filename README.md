# selfmend

**A scraper that repairs its own selectors when a site is redesigned, and refuses when it is not sure.**

[![CI](https://github.com/seeravstm-dot/selfmend/actions/workflows/ci.yml/badge.svg)](https://github.com/seeravstm-dot/selfmend/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)](pyproject.toml)
[![Ruff](https://img.shields.io/badge/lint-ruff-d7ff64)](https://github.com/astral-sh/ruff)
[![Typed: mypy strict](https://img.shields.io/badge/typed-mypy%20strict-2a6db2)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![The same shop before and after a redesign, each field outlined in its own colour](docs/report.png)

## Why this exists

A scraper dies in one of two ways. The loud one: the site is redesigned, every selector
matches nothing, and somebody rewrites them on a Sunday. The quiet one is worse: `.price`
still matches, but it is the member price now, and the numbers are wrong for a month.

selfmend remembers what it collected. The shop may look different, but it still sells the
same mugs, so yesterday's values point at the element that holds them today. From there it
finds the items, checks that every field fits, writes new selectors and goes on.

It would rather give you no data than wrong data. If the evidence is thin, the field is
refused, the exit code is not zero, and the message says why.

## Tried on real redesigns

Selectors were written for the old page only. The result was compared, row by row, with
selectors written by hand for the new page. Both pages come from the Internet Archive.

| Site | From | To | Values right |
|---|---|---|---|
| IMDb Top 250 | June 2022, a table | September 2023, generated class names | **1000 of 1000** |
| IMDb Top 250 | June 2022, in English | October 2023, **in Finnish** | **1000 of 1000** |
| Hacker News | June 2012 | June 2024, no story in common | **89 of 90** |

On IMDb it also noticed that a rank now sticks to every title and a vote count to every
rating (`1. The Godfather`, `9.2 (2.0M)`) and wrote the patterns that cut them off. The one
miss on Hacker News is a job ad, which has no author.

And the opposite test, 60 consecutive pages of two sites that did not change: 1,100
records, no false alarm.

## Quick start

```bash
uv tool install git+https://github.com/seeravstm-dot/selfmend
selfmend demo --output shop.html
selfmend run examples/quotes.toml --format jsonl
```

A spec is a few selectors in TOML:

```toml
name = "shop"
urls = ["https://shop.example/mugs?page={1..5}"]
item = ".card"

[fields]
title = "h3"
price = { select = ".price", type = "number" }
rating = { select = ".stars", type = "number", required = false }
url = "h3 a@href"
```

For pages with one record each, such as product pages, write `item = "body"`. They are
judged together: one page says little about where its price is, ten say a lot.

## Demo

![Four days of one shop: two redesigns and a field that disappears](docs/demo.svg)

`selfmend demo` needs no network. With `--output` it writes the page from the top of this
README, where both designs stand side by side.

## Commands

| Command | What it does |
|---|---|
| `selfmend run SPEC` | Collects records as a table, JSON, JSONL or CSV. Repairs go to stderr |
| `selfmend check SPEC` | Exits with 1 if the site has changed. Made for cron, remembers nothing |
| `selfmend accept SPEC` | Writes the repaired selectors into the spec file and keeps your comments |
| `selfmend bench` | Measures repairs on random redesigns |

Add `--report changes.html` to `run` or `check` to see what moved where. Saved pages work
too: `--file page.html`. Exit code 1 means that a required field is lost, 2 a mistake in the
call.

From Python:

```python
from selfmend import Scraper, Spec

shop = Scraper(Spec(name="shop", item=".card", fields={"title": "h3", "price": ".price"}))
result = shop.parse(html, url)
result.records, result.repairs
```

## How it works

```mermaid
flowchart LR
    P[page] --> R["scraper.py<br/>read with every plan<br/>that ever worked"]
    M[(memory<br/>values, shapes, names)] --> R
    R -->|looks like itself| O[records]
    R -->|a field is ill| E["mend.py<br/>score groups of elements,<br/>cut the page into items"]
    M --> E
    E -->|sure| S["selectors.py<br/>write a selector,<br/>prove it on every item"] --> O
    E -->|not sure| X[refused]
    O --> M
```

**Noticing.** A field is ill when it is empty, when its values have another shape, when all
of them are the same, or when the titles are known but not one maker is.

**Finding.** Three kinds of evidence, strongest first:

- *content*: values seen before. `EUR 1,299.00` and `1.299,00 kr` are the same number,
  `/p/60541` and `/product/60541-blue-mug` are the same link. Small numbers match by
  accident, so the score is corrected by how often the other numbers of the page match;
- *shape*: a price looks like a price, and `54 comments` is not `4 hours ago`;
- *names*: `price` survives in `card__price--now`, and labels such as "Brand:" survive too.

Elements are judged in groups. One heading that says "Blue Mug" may be a coincidence, forty
in equal places are not.

**Writing.** Lasting attributes come before readable classes, readable classes before tags,
and names made up by a build tool (`css-1x9kq2`) come last. A selector is accepted only if it
gives the right element in every item, and nothing in the items that lack the field.

**Refusing.** If two different answers are almost equally good, neither is taken.

## Benchmark

`selfmend bench` renders one catalogue in two random designs out of a generator: four
layouts, five ways of naming classes, five currency formats, plus decoys such as a member
price, a struck out price and a number of reviews. In the second half of the table the
redesign also removes a field, and the right answer is to say so.

`selfmend bench --count 200 --seed 30000`, designs that were not used while tuning, 1,000
fields per line:

| Products still on sale | Field removed | Right | Refused | Wrong | Old selectors right |
|---:|:---:|---:|---:|---:|---:|
| 80% | no | **98.3%** | 1.7% | 0.0% | 1.3% |
| 30% | no | **98.7%** | 1.2% | 0.1% | 1.3% |
| 0% | no | **93.6%** | 6.2% | 0.2% | 1.3% |
| 80% | yes | **95.4%** | 4.6% | 0.0% | 0.9% |
| 30% | yes | **95.7%** | 4.2% | 0.1% | 0.9% |
| 0% | yes | **88.7%** | 8.5% | 2.8% | 0.9% |

False alarms on 200 shops where only the products changed: 0.

The last line is the honest limit. If every product is new *and* the price was replaced by a
member price, nothing on the page tells them apart. Raise `SELFMEND_MIN_CONFIDENCE` if that
matters more to you than repairs.

## Settings

Environment variables or a `.env` file, see [.env.example](.env.example): where the memory
lives, the confidence below which a repair is refused, and the pace of downloads. Requests
are spaced by half a second, `Retry-After` is respected.

## Limits

- It reads HTML. If the page is an empty shell filled by scripts, find the request behind it
  first: [apiscout](https://github.com/seeravstm-dot/apiscout) does that.
- The first run has to work. There is nothing to compare with before that.
- After a redesign that also changes language, currency rates and stock all at once, expect
  refusals.

## Roadmap

- [x] Lists, tables and pages with one record
- [x] Prefixes and suffixes learned from known values
- [x] Report with both designs side by side
- [x] Several designs of one site at the same time (A/B tests)
- [ ] Values that moved into JSON inside the page
- [ ] Webhook when a repair or a refusal happens

## Development

```bash
uv sync
uv run pytest -n auto
uv run ruff check . && uv run mypy
docker build -t selfmend . && docker run --rm selfmend demo
```

## License

[MIT](LICENSE)
