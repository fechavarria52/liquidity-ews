"""AI explanation layer (step 4, spec 04 B.3.3 / control C3).

For each flagged indicator a *minimised* payload is built (:mod:`.payload`), a pluggable drafter writes a
plain-language explanation (:mod:`.drafters`: deterministic template drafter by default; the Anthropic API
drafter only when the optional ``anthropic`` SDK and ``ANTHROPIC_API_KEY`` are both present), automated
checks C3 are applied (:mod:`.checks`) and the result is logged (:mod:`.run`).

Governance: generative AI is outside the scope of SR 26-2 (footnote 3), so this layer is governed under the
firm's internal AI / end-user-computing (EUC) controls (docs/model_inventory.md, MI-13). Structurally, the
drafter receives a JSON *string* and returns a *string*; the only object this package produces is
:class:`.run.ExplanationRecord`, whose fields are text and references. There is no code path from a draft to
any number, status, threshold or assumption."""
