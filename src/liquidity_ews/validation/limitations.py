"""Model limitations and open assumptions, pulled from ``docs/decisions.md``.

Every decision entry (``- **D-nn Title.** text``) is read; an entry is listed as a
limitation / open assumption when its text contains one of :data:`KEYWORDS`
(approximations, items not implemented or not testable from FR 2052a, judgments,
illustrative or uncalibrated parameters, proxies, scope exclusions). The full entry text
stays in decisions.md; the report carries id, title and the first sentence.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DECISIONS = ROOT / "docs" / "decisions.md"

KEYWORDS = {
    "approximation": "approximation", "approximat": "approximation", "not implemented": "not implemented", "cannot be tested": "not testable",
    "not modelled": "not modelled", "not unwound": "not modelled", "illustrative": "illustrative / uncalibrated", "calibrat": "illustrative / uncalibrated",
    "judgment": "judgment", "proxy": "proxy", "out of scope": "scope", "unverified": "regulatory uncertainty", "uncertain": "regulatory uncertainty",
    "pending": "open (pending approval)", "design choice": "judgment", "limitation": "limitation", "not separate": "data limitation",
}

ENTRY = re.compile(r"^- \*\*(D-\d+)\s+(.+?)\*\*\s*(.*)$")


def load(path: Path | str = DECISIONS) -> pd.DataFrame:
    text = Path(path).read_text(encoding="utf-8").splitlines()
    entries: list[list[str]] = []
    section = ""
    for line in text:
        if line.startswith("## "):
            section = line[3:].strip()
        m = ENTRY.match(line)
        if m:
            entries.append([m.group(1), m.group(2).rstrip("."), section, m.group(3)])
        elif entries and line.startswith(("  ", "\t")) and not line.startswith("## "):
            entries[-1][3] += " " + line.strip()
    rows = []
    for did, title, sec, body in entries:
        low = (title + " " + body).lower()
        tags = sorted({v for k, v in KEYWORDS.items() if k in low})
        if not tags:
            continue
        first = re.split(r"(?<=[.;])\s", body.strip(), maxsplit=1)[0] if body.strip() else ""
        rows.append({"decision_id": did, "title": title, "section": sec, "tags": "; ".join(tags), "summary": first[:300]})
    return pd.DataFrame(rows, columns=["decision_id", "title", "section", "tags", "summary"])
