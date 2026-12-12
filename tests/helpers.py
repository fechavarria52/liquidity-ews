"""Helpers for hand-built FR 2052a records.

Plain-English summary:
    Small functions that build FR 2052a records and tables by hand, so each test
    can set up exactly the balance sheet it needs with a few lines.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from liquidity_ews import schema

ENTITY = "LAKESHORE EXAMPLE BANCORP CONSOLIDATED"


def frame(table: str, rows: list[dict[str, Any]], entity: str = ENTITY) -> pd.DataFrame:
    """Build a typed table frame; record ids are <table>-T<n>; reporting entity and Converted defaulted."""
    recs = []
    for i, r in enumerate(rows, 1):
        rec = {"record_id": f"{table}-T{i:03d}", "reporting_entity": entity}
        if "converted" in schema.table_columns(table):
            rec["converted"] = "False"
        if "business_line" in schema.table_columns(table):
            rec["business_line"] = "Treasury"
        rec.update(r)
        recs.append(rec)
    df = pd.DataFrame(recs).reindex(columns=list(schema.table_columns(table)))
    return schema.coerce_types(table, df)
