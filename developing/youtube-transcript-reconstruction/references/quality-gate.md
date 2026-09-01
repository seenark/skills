# Transcript Quality Gate

Raw VTT, `whisper.json`, `aligned.json`, and an unfinalized reconciliation result are debugging evidence only. An integration adopting this policy MUST NOT answer downstream questions from those files. Consume only `canonical.json` or `readable.md` after `validate` prints a ready state.

## States

- `TRANSCRIPT_READY`: both caption and local Whisper evidence are present; every source/aligned/decision/canonical/readable mapping is complete; no unresolved uncertainty or high-risk numeric claim remains; provenance is intact; all hard validation rules pass.
- `TRANSCRIPT_READY_WITH_WARNINGS`: hard rules pass, but the result has only allowed warnings such as missing captions without unresolved high-risk claims, low-risk uncertain text, low agreement without high-risk claims, low-risk single-source numbers, or benign residual overlap.
- `TRANSCRIPT_NOT_READY`: any required artifact is missing or empty, provenance/coverage is broken, a timeline is invalid or seriously inverted, a correction is unsupported, numeric risk is unresolved, traceability is unreadable, or any other hard rule fails.

## High-risk numeric values

Size, measurement, shoe/foot length, weight, stack/drop, price, model/version, pace, elapsed/race time, distance, and configured high-risk kinds require inspection. A `conflict`, `ambiguous`, or `single_source` high-risk claim blocks automatic readiness until a separately supplied independent-source artifact or explicit human review is cited by `risk_resolutions`. The evidence must exist in bundle inputs, must not be raw ASR, and human review must name the reviewer. A reconciliation agent cannot create its own resolution.

## Coverage and provenance

Every parsed source segment ID belongs to exactly one aligned component. Every aligned ID appears exactly once in the reconciliation result, canonical transcript, and readable markers. Canonical sources retain the original source IDs, text, and timestamps. Small overlaps are allowed; serious backward inversion and duplicate source coverage are not. Readable markers use the deterministic form:

```text
<!-- segments: 42-57 | 00:02:05.100-00:02:31.800 -->
```

Their union must equal the canonical ID set exactly once.

## Lifecycle

```text
prepare → bundle → fresh isolated reconciliation → finalize → validate → status
```

`prepare`, `bundle`, and a failed deterministic stage are rerunnable. `finalize` never calls an LLM. `validate` writes the authoritative `quality-gate.json` and only the validation section of `audit.json`; it never upgrades a failed run because a model reports high confidence.
