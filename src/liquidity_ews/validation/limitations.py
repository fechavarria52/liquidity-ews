"""Model limitations and open assumptions, pulled from ``docs/decisions.md``.

Plain-English summary:
    Reads the decision log and lists the entries that describe a limitation or open
    assumption, so the validation report always matches the current log without
    anyone copying text by hand. Input: docs/decisions.md. Output: a table with
    decision id, title, section, tags and the first sentence. It does not judge
    whether a limitation matters; the validator does.

How it fits:
    Called by :func:`liquidity_ews.validation.report.run_validation` (section 7 of
    the Model Validation Summary Report).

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

# Words that mark an entry as a limitation, each mapped to the tag shown in the
# report. Partial words such as "approximat" match "approximation" and
# "approximately". Reading tip: ``{key: value, ...}`` is a dict, a lookup table.
KEYWORDS = {
    "approximation": "approximation", "approximat": "approximation", "not implemented": "not implemented", "cannot be tested": "not testable",
    "not modelled": "not modelled", "not unwound": "not modelled", "illustrative": "illustrative / uncalibrated", "calibrat": "illustrative / uncalibrated",
    "judgment": "judgment", "proxy": "proxy", "out of scope": "scope", "unverified": "regulatory uncertainty", "uncertain": "regulatory uncertainty",
    "pending": "open (pending approval)", "design choice": "judgment", "limitation": "limitation", "not separate": "data limitation",
}

# Regex (a text pattern) for one decision line, such as
# "- **D-80 Illustrative parameters.** Every shock ...": it captures the id
# ("D-80"), the title and the rest of the line.
ENTRY = re.compile(r"^- \*\*(D-\d+)\s+(.+?)\*\*\s*(.*)$")


def load(path: Path | str = DECISIONS) -> pd.DataFrame:
    """Read the decision log and return the entries tagged as limitations.

    Inputs: the path to decisions.md (default: the repository copy). Output: a
    DataFrame (a table of rows and columns) with columns decision_id, title,
    section, tags, summary (first sentence, at most 300 characters).
    Example: D-80 contains "illustrative" and "calibrat", so it is listed with tag
    "illustrative / uncalibrated".
    """
    # Step 1: walk the file line by line, starting a new entry at each "- **D-nn"
    # line and appending indented continuation lines to the current entry.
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
    # Step 2: keep the entries whose title or text contains a keyword, with their tags.
    rows = []
    for did, title, sec, body in entries:
        low = (title + " " + body).lower()
        tags = sorted({v for k, v in KEYWORDS.items() if k in low})
        if not tags:
            continue
        first = re.split(r"(?<=[.;])\s", body.strip(), maxsplit=1)[0] if body.strip() else ""
        rows.append({"decision_id": did, "title": title, "section": sec, "tags": "; ".join(tags), "summary": first[:300]})
    return pd.DataFrame(rows, columns=["decision_id", "title", "section", "tags", "summary"])
