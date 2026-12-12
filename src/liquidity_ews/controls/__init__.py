"""Hard controls: reconciliation (publication gate), immutable audit log, overrides and data lineage.

Plain-English summary:
    This package (a folder of related modules) holds the controls around the
    engines, not the calculations. Reading order: reconciliation.py (the
    independent re-performance), audit.py (the hash-chained log), governance.py,
    lineage.py, registers.py.
"""
