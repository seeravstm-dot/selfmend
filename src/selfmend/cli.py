"""Command line."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from enum import StrEnum
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.text import Text

from selfmend import __version__, logs, report
from selfmend import demo as demonstration
from selfmend.accept import accept as write_back
from selfmend.bench import Score, false_alarms, measure
from selfmend.errors import CannotMendError, SelfmendError
from selfmend.fetch import expand, fetch
from selfmend.memory import Memory
from selfmend.scraper import Result, Scraper, Spec
from selfmend.settings import Settings
from selfmend.show import records_table, repairs_table

app = typer.Typer(
    name="selfmend",
    help="A scraper that repairs its own selectors when a site is redesigned.",
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)

SpecFile = Annotated[Path, typer.Argument(metavar="SPEC", help="TOML file with the selectors")]
Files = Annotated[
    list[Path] | None,
    typer.Option("--file", "-f", help="Read saved pages instead of downloading (repeatable)"),
]
ReportFile = Annotated[
    Path | None, typer.Option(help="Write an HTML page that shows both designs side by side")
]


class Format(StrEnum):
    table = "table"
    json = "json"
    jsonl = "jsonl"
    csv = "csv"


def _console(*, stderr: bool = False) -> Console:
    return Console(stderr=stderr, highlight=False)


def _pages(spec: Spec, files: list[Path] | None, settings: Settings) -> list[tuple[str, str]]:
    if files:
        try:
            url = spec.urls[0] if spec.urls else ""
            return [(path.read_text(encoding="utf-8"), url) for path in files]
        except (OSError, UnicodeDecodeError) as error:
            raise SelfmendError(f"cannot read a page: {error}") from error
    urls = [whole for url in spec.urls for whole in expand(url)]
    if not urls:
        raise SelfmendError("the spec has no urls; add some or pass --file")
    return asyncio.run(fetch(urls, settings))


def _written(result: Result, kind: Format) -> str:
    if kind is Format.json:
        return json.dumps(result.records, ensure_ascii=False, indent=2, default=str) + "\n"
    if kind is Format.jsonl:
        lines = (json.dumps(record, ensure_ascii=False, default=str) for record in result.records)
        return "".join(f"{line}\n" for line in lines)
    stream = io.StringIO()
    if result.records:
        writer = csv.DictWriter(stream, list(result.records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result.records)
    return stream.getvalue()


def _explain(spec: Spec, result: Result, report_file: Path | None) -> None:
    """Everything about repairs goes to stderr, so that stdout stays data."""
    console = _console(stderr=True)
    if result.repairs or result.refused:
        console.print(f"[yellow]{spec.name} has changed[/]")
        console.print(repairs_table(result))
    if report_file is None:
        return
    if result.before is None:
        console.print("nothing changed, so there is no report")
        return
    page = report.render(spec.name, result.before, result.after, result.repairs, result.refused)
    report_file.write_text(page, encoding="utf-8", newline="\n")


@app.command()
def run(
    spec_file: SpecFile,
    file: Files = None,
    format: Annotated[Format, typer.Option(help="How to print the records")] = Format.table,
    output: Annotated[Path | None, typer.Option("--output", "-o", help="Write to a file")] = None,
    report: ReportFile = None,
    partial: Annotated[
        bool, typer.Option(help="Leave a lost field empty instead of stopping")
    ] = False,
) -> None:
    """Collect records, repairing the selectors on the way if the site changed."""
    settings, spec = Settings(), Spec.load(spec_file)
    scraper = Scraper(spec, memory=settings.memory, min_confidence=settings.min_confidence)
    result = scraper.parse_pages(_pages(spec, file, settings), partial=partial)
    _explain(spec, result, report)
    if output is not None:
        kind = Format.csv if format is Format.table else format
        output.write_text(_written(result, kind), encoding="utf-8", newline="\n")
    elif format is Format.table:
        _console().print(records_table(result.records))
    else:
        sys.stdout.write(_written(result, format))


@app.command()
def check(spec_file: SpecFile, file: Files = None, report: ReportFile = None) -> None:
    """Say whether the known selectors still work. Exits with 1 if not. Remembers nothing."""
    settings, spec = Settings(), Spec.load(spec_file)
    scraper = Scraper(spec, memory=settings.memory, min_confidence=settings.min_confidence)
    if not scraper.memory.runs:
        raise SelfmendError(f"nothing is known about {spec.name} yet; use run first")
    result = scraper.parse_pages(_pages(spec, file, settings), partial=True, learn=False)
    _explain(spec, result, report)
    if result.repairs or result.refused:
        raise typer.Exit(1)
    _console().print(f"{spec.name} is fine, {len(result.records)} records")


@app.command()
def accept(spec_file: SpecFile) -> None:
    """Write the repaired selectors into the spec file. Comments stay."""
    settings, spec = Settings(), Spec.load(spec_file)
    memory = Memory.load(settings.memory / f"{spec.name}.json")
    if not memory.plans or memory.plans[0].fields.keys() != spec.fields.keys():
        raise SelfmendError(f"nothing is known about {spec.name} yet; use run first")
    changed = write_back(spec_file, memory.plans[0])
    text = f"updated: {', '.join(changed)}" if changed else "the spec is up to date"
    _console().print(text)


@app.command()
def demo(
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Also write the HTML report")
    ] = None,
) -> None:
    """Four days in the life of one shop: two redesigns and a field that disappears."""
    logs.configure("error")
    demonstration.run(_console(), output)


@app.command()
def bench(
    count: Annotated[int, typer.Option(min=1, help="Redesigns per line")] = 100,
    seed: Annotated[int, typer.Option(min=0, help="Where to start in the list of designs")] = 0,
    confidence: Annotated[float, typer.Option(min=0, max=1)] = 0.6,
) -> None:
    """Measure repairs on random redesigns with a known truth."""
    logs.configure("error")
    console = _console()
    console.print(f"{count} redesigns per line, 5 fields each, confidence {confidence}\n")
    console.print("products kept   field removed   right   refused   wrong   old selectors right")
    cases = [(kept, drop) for drop in (False, True) for kept in (0.8, 0.3, 0.0)]
    workers = min(len(cases) + 1, os.cpu_count() or 1)
    # A worker is a new process and has to be told to be quiet as well.
    with ProcessPoolExecutor(workers, initializer=logs.configure, initargs=("error",)) as pool:
        alarms = pool.submit(false_alarms, count, seed)
        scores = [pool.submit(measure, count, k, confidence, drop=d, start=seed) for k, d in cases]
        for (kept, drop), future in zip(cases, scores, strict=True):
            console.print(_line(kept, drop, future.result()))
        console.print(f"\nFalse alarms on {count} shops that only changed products: ", end="")
        console.print(alarms.result())


def _line(kept: float, drop: bool, score: Score) -> str:
    return (
        f"{kept:>13.0%}   {'yes' if drop else 'no':>13}   {score.share('right'):>5.1%}"
        f"   {score.share('refused'):>7.1%}   {score.share('wrong'):>5.1%}"
        f"   {score.plain['right'] / score.total:>19.1%}"
    )


def _version(value: bool) -> None:
    if value:
        typer.echo(f"selfmend {__version__}")
        raise typer.Exit


@app.callback()
def _options(
    _: Annotated[bool, typer.Option("--version", callback=_version, is_eager=True)] = False,
) -> None:
    settings = Settings()
    logs.configure(settings.log_level, json_logs=settings.json_logs)


def _fail(message: str, code: int) -> NoReturn:
    text = Text(f"error: {message}", "red")
    Console(stderr=True).print(text, highlight=False, soft_wrap=True)
    sys.exit(code)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        # A Windows console may still default to a legacy code page.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        app()
    except CannotMendError as error:
        _fail(str(error), 1)
    except SelfmendError as error:
        _fail(str(error), 2)
    except ValidationError as error:
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        _fail(f"SELFMEND_{field.upper()}: {first['msg']}", 2)
    except KeyboardInterrupt:
        sys.exit(130)
