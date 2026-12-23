"""Write repaired selectors back into the spec file, keeping its comments."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import tomlkit

from selfmend.memory import Plan
from selfmend.scraper import Spec


def accept(path: Path, plan: Plan) -> list[str]:
    """Names of what was changed in the file."""
    spec = Spec.load(path)
    if plan == spec.plan:
        return []
    document: Any = tomlkit.parse(path.read_text(encoding="utf-8"))
    changed = []
    if document["item"] != plan.item:
        document["item"] = plan.item
        changed.append("item")
    for name, target in plan.fields.items():
        if target == spec.plan.fields[name]:
            continue
        select = f"{target.selector}@{target.attribute}" if target.attribute else target.selector
        entry = document["fields"][name]
        if isinstance(entry, str) and target.strip is None:
            document["fields"][name] = select
        else:
            if isinstance(entry, str):
                entry = tomlkit.inline_table()
                document["fields"][name] = entry
            entry["select"] = select
            if target.strip is not None:
                entry["strip"] = target.strip
            else:
                entry.pop("strip", None)
        changed.append(name)
    path.write_text(tomlkit.dumps(document), encoding="utf-8", newline="\n")
    return changed
