"""One HTML file with the page before and after, fields marked in the same colours."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape

import lxml.html
from lxml.html import HtmlElement

from selfmend.memory import Snapshot
from selfmend.mend import Repair
from selfmend.page import Page
from selfmend.scraper import read

_COLOURS = ("#e5484d", "#0090ff", "#30a46c", "#f5a524", "#8e4ec6", "#00a2c7", "#d6409f", "#978365")

_STYLE = """
:root{color-scheme:light dark;--back:#fff;--text:#1b1f27;--soft:#667085;--line:#e3e6ec}
:root{--card:#f7f8fa}
@media(prefers-color-scheme:dark){
:root{--back:#12151b;--text:#e8ebf1;--soft:#98a2b3;--line:#2a303b;--card:#1a1f28}}
*{box-sizing:border-box}
body{margin:0;padding:28px;background:var(--back);color:var(--text)}
body{font:15px/1.5 system-ui,sans-serif}
h1{font-size:22px;margin:0 0 2px}h2{font-size:14px;margin:0 0 8px;color:var(--soft);font-weight:600}
p{margin:0 0 18px;color:var(--soft)}
.pages{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:22px}
iframe{width:100%;height:560px;border:1px solid var(--line);border-radius:10px;background:#fff}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}
th{text-align:left;font-size:12px;color:var(--soft);font-weight:600}
th,td{padding:9px 14px 9px 0;border-bottom:1px solid var(--line);vertical-align:top}
code{background:var(--card);padding:2px 6px;border-radius:5px;font-size:13px;overflow-wrap:anywhere}
i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:8px}
meter{width:90px;vertical-align:middle}.no{color:#e5484d}
@media(max-width:900px){.pages{grid-template-columns:1fr}body{padding:16px}}
"""


def _mark(element: HtmlElement, style: str) -> None:
    element.set("style", f"{element.get('style') or ''};{style}")


def _marked(snapshot: Snapshot, colours: Mapping[str, str]) -> str:
    page = Page(snapshot.html, snapshot.url)
    reading = read(page, snapshot.plan)
    for item in reading.items:
        _mark(item, "outline:1px dashed #8a94a6;outline-offset:1px")
    marked: set[HtmlElement] = set()
    for name, elements in reading.elements.items():
        for element in elements:
            # One element may hold two fields, such as a title and its link.
            ring = (
                "box-shadow:0 0 0 6px"
                if element in marked
                else "outline-offset:1px;outline:2px solid"
            )
            _mark(element, f"{ring} {colours[name]}")
            marked.add(element)
    for script in list(page.root.iter("script")):
        script.drop_tree()
    head = page.root.find("head")
    if head is not None and snapshot.url:
        head.insert(0, lxml.html.fragment_fromstring(f'<base href="{escape(snapshot.url)}">'))
    return str(lxml.html.tostring(page.root, encoding="unicode"))


def _pane(title: str, snapshot: Snapshot, colours: Mapping[str, str]) -> str:
    # An empty sandbox: the page is only looked at, nothing in it may run.
    page = escape(_marked(snapshot, colours))
    return f'<section><h2>{title}</h2><iframe sandbox="" srcdoc="{page}"></iframe></section>'


def render(
    name: str,
    before: Snapshot,
    after: Snapshot,
    repairs: Sequence[Repair],
    refused: Mapping[str, str],
) -> str:
    fields = list(after.plan.fields)
    colours = {field: _COLOURS[i % len(_COLOURS)] for i, field in enumerate(fields)}
    rows = []
    for repair in repairs:
        colour = colours.get(repair.field, "#8a94a6")
        rows.append(
            f'<tr><td><i style="background:{colour}"></i>{escape(repair.field)}</td>'
            f"<td><code>{escape(repair.old)}</code></td><td><code>{escape(repair.new)}</code></td>"
            f'<td><meter max="1" value="{repair.confidence:.2f}"></meter> '
            f"{repair.confidence:.2f}</td><td>{escape(repair.evidence)}</td></tr>"
        )
    for field, reason in refused.items():
        rows.append(
            f'<tr><td><i style="background:{colours[field]}"></i>{escape(field)}</td>'
            f"<td><code>{escape(str(before.plan.fields[field]))}</code></td>"
            f'<td class="no">refused</td><td></td><td>{escape(reason)}</td></tr>'
        )
    head = "".join(f"<th>{h}</th>" for h in ("Field", "Before", "Now", "Confidence", "Evidence"))
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(name)}: what changed</title><style>{_STYLE}</style></head><body>"
        f"<h1>{escape(name)}</h1><p>{len(repairs)} selectors repaired, {len(refused)} refused. "
        "The same colour marks the same field on both pages.</p>"
        f'<div class="pages">{_pane("Last good page", before, colours)}'
        f"{_pane('Now', after, colours)}</div>"
        f'<div class="scroll"><table><tr>{head}</tr>{"".join(rows)}</table></div></body></html>\n'
    )
