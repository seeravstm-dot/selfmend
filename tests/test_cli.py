from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from selfmend.cli import main

SPEC = """\
# My shop
name = "shop"
item = ".card"   # one product

[fields]
title = "h3"     # the name
price = { select = ".price", type = "number" }
"""
NAMES = ["Blue Mug", "Red Bowl", "Matte Vase", "Tall Jug", "Oak Tray", "Clay Plate"]
OLD = "".join(
    f"<li class=card><h3>{n}</h3><b class=price>${i}9.50</b></li>" for i, n in enumerate(NAMES, 1)
)
NEW = "".join(
    f"<div class=tile><p>{i}. {n}</p><i>{i}9,50 EUR</i><script>x()</script></div>"
    for i, n in enumerate(NAMES, 1)
)


@pytest.fixture(autouse=True)
def files(tmp_path: Path) -> None:
    for name, text in {"shop.toml": SPEC, "old.html": OLD, "new.html": NEW}.items():
        (tmp_path / name).write_text(text, encoding="utf-8")


def call(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    monkeypatch.setattr(sys, "argv", ["selfmend", *arguments])
    try:
        main()
    except SystemExit as stop:
        return int(stop.code or 0)
    return 0


def test_the_whole_story(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert call(monkeypatch, "run", "shop.toml", "-f", "old.html", "--format", "json") == 0
    first = json.loads(capsys.readouterr().out)
    assert first[0] == {"title": "Blue Mug", "price": "19.50"}

    assert call(monkeypatch, "check", "shop.toml", "-f", "old.html") == 0
    assert "shop is fine, 6 records" in capsys.readouterr().out
    assert call(monkeypatch, "check", "shop.toml", "-f", "new.html") == 1

    capsys.readouterr()
    assert (
        call(
            monkeypatch,
            "run",
            "shop.toml",
            "-f",
            "new.html",
            "--format",
            "json",
            "--report",
            "r.html",
        )
        == 0
    )
    printed = capsys.readouterr()
    assert json.loads(printed.out) == first
    assert "shop has changed" in printed.err

    report = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert report.count('sandbox=""') == 2
    assert "x()" not in report
    assert "2px solid" in report

    assert call(monkeypatch, "accept", "shop.toml") == 0
    text = (tmp_path / "shop.toml").read_text(encoding="utf-8")
    assert "# My shop" in text
    assert "# one product" in text
    assert "strip" in text
    assert call(monkeypatch, "accept", "shop.toml") == 0
    assert "up to date" in capsys.readouterr().out

    # The new spec works on its own, without any memory.
    monkeypatch.setenv("SELFMEND_MEMORY", "fresh")
    assert call(monkeypatch, "run", "shop.toml", "-f", "new.html", "--format", "json") == 0
    printed = capsys.readouterr()
    assert json.loads(printed.out) == first
    assert printed.err == ""


def test_an_unrepairable_page_exits_with_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "wall.html").write_text("<p>Please log in</p>", encoding="utf-8")
    call(monkeypatch, "run", "shop.toml", "-f", "old.html")
    capsys.readouterr()
    assert call(monkeypatch, "run", "shop.toml", "-f", "wall.html") == 1
    printed = capsys.readouterr()
    assert printed.out == ""
    assert "could not be repaired" in printed.err


@pytest.mark.parametrize(("kind", "first"), [("csv", "title,price"), ("jsonl", '{"title": "Bl')])
def test_records_go_to_a_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, kind: str, first: str
) -> None:
    call(monkeypatch, "run", "shop.toml", "-f", "old.html", "--format", kind, "-o", "out")
    assert (tmp_path / "out").read_text(encoding="utf-8").startswith(first)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["run", "none.toml"], "cannot read none.toml"),
        (["run", "shop.toml"], "no urls"),
        (["check", "shop.toml", "-f", "old.html"], "use run first"),
        (["accept", "shop.toml"], "use run first"),
        (["run", "shop.toml", "-f", "none.html"], "cannot read a page"),
        (["run", "old.html"], "old.html"),
    ],
)
def test_mistakes_exit_with_2(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    message: str,
) -> None:
    assert call(monkeypatch, *arguments) == 2
    assert message in capsys.readouterr().err


def test_a_bad_setting_is_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SELFMEND_MIN_CONFIDENCE", "2")
    assert call(monkeypatch, "accept", "shop.toml") == 2
    assert "SELFMEND_MIN_CONFIDENCE" in capsys.readouterr().err


def test_demo(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert call(monkeypatch, "demo", "-o", "shop.html") == 0
    text = capsys.readouterr().out
    assert text.count("old selectors: 0 complete records, selfmend: 24") == 2
    assert "refused" in text
    assert Path("shop.html").stat().st_size > 10_000


def test_bench(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert call(monkeypatch, "bench", "--count", "2") == 0
    printed = capsys.readouterr()
    assert "False alarms on 2 shops" in printed.out
    assert printed.err == ""
