# Transcript Reconstruction Artifact Schema

This skill preserves two independent evidence streams and separates deterministic artifacts from semantic review. JSON files are UTF-8, use `ensure_ascii=false`, and reject unknown fields.

## Workspace

```text
<workspace>/<video-id>/metadata.json
<workspace>/<video-id>/source/source.<language>.<manual|auto>.vtt
<workspace>/<video-id>/source/audio.<native-extension>
<workspace>/<video-id>/<config-key>/manifest.json
<workspace>/<video-id>/<config-key>/whisper.json
<workspace>/<video-id>/<config-key>/aligned.json
<workspace>/<video-id>/<config-key>/reconciliation-prompt.md
<workspace>/<video-id>/<config-key>/reconciliation-result.json
<workspace>/<video-id>/<config-key>/canonical.json
<workspace>/<video-id>/<config-key>/readable.md
<workspace>/<video-id>/<config-key>/audit.json
<workspace>/<video-id>/<config-key>/quality-gate.json
```

`metadata.json` is keyed by video ID and records the canonical URL, extractor metadata, available caption tracks, selected track/rationale, native audio provenance, and any acquisition warning. `config-key` is the first 16 hexadecimal characters of SHA-256 over canonical JSON containing schema version, requested language, model/device/compute settings, VAD and word-timestamp settings, and alignment algorithm version.

## Evidence

`SourceSegment` represents a parsed caption cue with an integer `id`, finite `start`/`end` seconds, normalized `text`, and optional word timestamps. The raw VTT remains unchanged in `source/`; normalization never rewrites it. Whisper segments use the same timing invariants and retain segment/word probabilities, model settings, and decoded-audio hash. Whisper is independent evidence, never ground truth.

`AlignedSegment` is one connected component of the caption/Whisper bipartite graph. It retains the union bounds, every source ID, every source text, joined source text, an agreement score, flags, and deterministic `NumericClaim` records. An orphan has an empty ID/text side rather than being dropped. Source IDs appear in exactly one aligned component.

`NumericClaim` retains source excerpts and candidate parses from each source. Candidates preserve their raw spelling, decimal value, normalized unit, kind, source, and display unit. Status is `agree`, `single_source`, `conflict`, or `ambiguous`; deterministic code never selects a winner. Dimensionally equivalent values may compare after conversion while display units remain unchanged. Bare or unclassified numbers remain low-risk claims.

## Semantic review

`ReconciliationResult` contains the schema/video/config identifiers, input hashes supplied by `bundle`, and exactly one `ReconciliationDecision` per aligned ID. A decision contains only reconstructed text and semantic judgment: status (`exact`, `normalized`, `corrected`, `uncertain`), confidence, literal source-backed corrections, optional candidates, flags, readable grouping hints, and optional risk resolutions. It contains no timestamps, copied source payloads, audit metrics, rendered Markdown, readiness state, or newly invented hashes.

Every correction's `from` value must occur literally in the immutable source text and its `source` must identify the evidence. An uncertain decision retains non-empty candidates or includes `[unclear]`. A risk resolution uses exactly `independent_source` or `human_review`; evidence names a non-ASR artifact or the human's explicit decision, and human review requires `reviewer`.

## Final artifacts

`canonical.json` is generated one-to-one from `aligned.json` plus validated decisions. It retains all original source timestamps and IDs under `sources`; canonical display bounds are derived from the source-time union and only safe adjacent-overlap normalization is applied. `readable.md` is grouped by adjacent readable group and includes deterministic markers:

```text
<!-- segments: 42-57 | 00:02:05.100-00:02:31.800 -->
```

The marker union must cover every canonical ID exactly once. `audit.json` records immutable input hashes, settings, decisions, corrections, numeric inspection, uncertainty, coverage, and validation. `quality-gate.json` is the authoritative machine-readable readiness result.
