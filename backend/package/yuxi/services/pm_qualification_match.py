"""Match certificate image files to content employees by name and branch."""

from __future__ import annotations

import re
from pathlib import Path


def parse_certificate_file(path: Path) -> tuple[str, str]:
    """Return (person_name, branch_hint) from a certificate filename."""
    stem = path.stem
    folder = path.parent.name
    if stem.startswith(f"{folder}-"):
        rest = stem[len(folder) + 1 :]
        parts = [p for p in rest.split("-") if p]
        person = parts[-1] if parts else rest
        branch = folder
    else:
        parts = stem.split("-")
        person = parts[-1] if parts else stem
        branch = "-".join(parts[:-1]) if len(parts) > 1 else folder
    return person.strip(), branch.strip()


def _norm_branch(text: str) -> str:
    return re.sub(r"[\s/\\店鸿扬\-—_]+", "", text or "")


def _branch_hints(file_branch: str) -> list[str]:
    branch = (file_branch or "").strip()
    hints = [branch] if branch else []
    if "帜境" in branch:
        hints.append(branch.replace("帜境", "鸿扬"))
    return hints


def branch_matches(file_branch: str, employee_branch: str) -> bool:
    employee_branch = (employee_branch or "").strip()
    hints = _branch_hints(file_branch)
    if not hints:
        return True
    if not employee_branch:
        return False
    for file_branch in hints:
        if file_branch in employee_branch or employee_branch in file_branch:
            return True
        short = file_branch.replace("鸿扬", "")
        if short and short in employee_branch:
            return True
        nf, ne = _norm_branch(file_branch), _norm_branch(employee_branch)
        if nf and ne and (nf in ne or ne in nf):
            return True
    return False


def pick_employee(
    employees: list[dict],
    *,
    name: str,
    file_branch: str,
) -> dict | None:
    """employees items need keys: id, name, current_branch."""
    hits = [row for row in employees if (row.get("name") or "").strip() == name.strip()]
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    for row in hits:
        if branch_matches(file_branch, row.get("current_branch") or ""):
            return row
    return None