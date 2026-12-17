# Walkthrough pages

Pages that explain one source file at a time for a reader who knows the regulation and is
learning Python. Open a page in a web browser. Each page is a single file and needs no server.
The fonts load from Google Fonts when online; offline the page uses the browser's default fonts.

## synth_walkthrough.html

Explains `src/liquidity_ews/synth.py`, the synthetic data generator, section by section, with a
chart of real generator output at stress severities 0, 0.5, 1, 1.5 and 2 (run in memory, nothing
written to `data/`). All data is synthetic.

**Version described.** The page was written against the version of `synth.py` on `main` at commit
`b6626aa` (12 December 2026, 1,229 lines). The file has since grown to 1,313 lines. Read the page
with these known gaps in mind:

- **Source rows are not covered.** Decisions D-116 and D-122 added the source rows that let the
  workbook rebuild each FR 2052a record from the positions behind it. The page does not explain
  `mat_src` and `srcs` inside `snapshot`, `self.last_sources`, `_row_key`, `BELOW_FLOOR` or
  `_source_frame`.
- **Line numbers have moved.** References up to about line 980 are within three lines of the
  current file. After that they are up to 84 lines too low. For example, the page gives
  `_finalize` near line 1169; it is now near line 1236.
- **Small helpers are not named.** `_usd`, `_mat`, `_longest_bucket` and `RETAIL_TYPES`.

The figures on the page were checked against the current code and the stored data for
2026-12-10 on 17 December 2026: the run-off and non-renewal rates, the reserve target and floor,
the pledge pool sizes, the stress funding split, the 11 built-in checks and the record count
(1,898 records plus 9 comments) all agree.
