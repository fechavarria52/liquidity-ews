"""AI explanation layer (step 4, spec 04 B.3.3 / control C3).

Plain-English summary:
    This package (a folder of related Python modules) writes short plain-language
    explanations of flagged early-warning indicators for a human reviewer. It
    never computes or changes a number, status, threshold or assumption: it only
    reads already-final results and produces text, which a person must review.
    By default the text comes from a fixed template; an AI model is used only if
    the optional Anthropic SDK (software development kit, the client library) and
    an API key are both installed.

How it fits:
    Runs after :mod:`liquidity_ews.ews.run` (statuses frozen first); its records go
    to the review queue (:mod:`liquidity_ews.review`). Decision D-106 in
    docs/decisions.md records the design.

Run it:
    ``PYTHONPATH=src python -m liquidity_ews explain --date 2026-12-10``

Details:

For each flagged indicator a *minimised* payload is built (:mod:`.payload`), a pluggable drafter writes a
plain-language explanation (:mod:`.drafters`: deterministic template drafter by default; the Anthropic API
drafter only when the optional ``anthropic`` SDK and ``ANTHROPIC_API_KEY`` are both present), automated
checks C3 are applied (:mod:`.checks`) and the result is logged (:mod:`.run`).

Governance: generative AI is outside the scope of SR 26-2 (footnote 3), so this layer is governed under the
firm's internal AI / end-user-computing (EUC) controls (docs/model_inventory.md, MI-13). Structurally, the
drafter receives a JSON *string* and returns a *string*; the only object this package produces is
:class:`.run.ExplanationRecord`, whose fields are text and references. There is no code path from a draft to
any number, status, threshold or assumption."""
