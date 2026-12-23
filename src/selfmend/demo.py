"""One shop over four days. Everything happens in memory, no network needed."""

from __future__ import annotations

import tempfile
from pathlib import Path

from rich.console import Console

from selfmend import report
from selfmend.bench import URL
from selfmend.designs import Designer, catalogue, restock
from selfmend.scraper import Result, Scraper, read_plain
from selfmend.show import records_table, repairs_table

# Seeds that show three clearly different designs.
FIRST, SECOND, THIRD = 56, 100_024, 100_041


def run(console: Console, output: Path | None) -> None:
    monday, wednesday, friday = Designer(FIRST), Designer(SECOND), Designer(THIRD, drop="rating")
    stock = catalogue(1)
    later = restock(stock, 0.6, 2)
    spec = monday.spec("shop")
    spec.fields["rating"].required = False
    pages = (
        ("Monday", "the selectors were written for this page", monday.render(stock)),
        ("Tuesday", "same design, 10 of 24 products are new", monday.render(later)),
        ("Wednesday", "the site was redesigned", wednesday.render(later)),
        ("Friday", "redesigned again, and ratings are gone", friday.render(restock(later, 0.6, 3))),
    )
    shown: Result | None = None
    with tempfile.TemporaryDirectory(prefix="selfmend-") as folder:
        for day, story, html in pages:
            # A new scraper every day, as a cron job would do. Only the memory stays.
            result = Scraper(spec, memory=Path(folder)).parse(html, URL)
            plain = read_plain(spec, html, URL)
            good = sum(all(row[name] for name in ("title", "price", "url")) for row in plain)
            console.print(f"\n[bold]{day}[/]: {story}")
            console.print(
                f"  old selectors: {good} complete records, selfmend: {len(result.records)}"
            )
            if result.repairs or result.refused:
                console.print(repairs_table(result))
            if day == "Wednesday":
                shown = result
                console.print(records_table(result.records[:3]))
    if output is not None and shown is not None and shown.before is not None:
        page = report.render("shop", shown.before, shown.after, shown.repairs, shown.refused)
        output.write_text(page, encoding="utf-8", newline="\n")
        console.print(f"\nBoth pages side by side: {output.name}")
