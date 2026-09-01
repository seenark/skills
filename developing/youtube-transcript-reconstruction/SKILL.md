---
name: youtube-transcript-reconstruction
description: Use when a YouTube URL needs a provenance-preserving Thai or multilingual transcript reconstructed from captions and independent local Whisper evidence, including caption/ASR alignment, timestamp drift, numeric or named-entity risk review, deterministic canonical/readable/audit artifacts, reconciliation bundles, or a fail-closed transcript quality gate.
version: 0.1.0
license: MIT
platforms: [macos, linux]
---

# YouTube Transcript Reconstruction

Turn a YouTube URL into a reviewable transcript without treating either captions or ASR as ground truth. The pipeline preserves raw caption bytes, native audio provenance, local Whisper evidence, alignment decisions, semantic reconciliation, and a deterministic readiness result.

## Scope and Stage 0 adoption

This is a portable Agent Skills package. It does not globally intercept hosts or browser traffic. When this skill is enabled and YouTube is used as an information source, the host agent SHOULD route the URL through Stage 0 below. An integration that adopts the quality gate MUST forbid downstream reasoning from raw VTT, `whisper.json`, `aligned.json`, or an unfinalized reconciliation result; consume only `canonical.json` or `readable.md` after `validate` reports a ready state.

V1 is a transcript gate only. It does not answer the user's downstream question, summarize, fact-check, scrape YouTube, add a proxy/SaaS or paid API, store a database/vector index, or expose an MCP server. Python owns all final artifacts; a reconciliation agent supplies semantic decisions only.

## Prerequisites

- `uv` and Python 3.11 or newer.
- System `ffmpeg` and `ffprobe` on `PATH`.
- CPU memory and disk for the selected Whisper model. `large-v3` is the accuracy-first default and may be slow on CPU. `device=auto` uses CUDA only when CTranslate2 reports usable CUDA; otherwise CPU. `compute-type=auto` resolves to `float16` on CUDA and `int8` on CPU.
- Network access for yt-dlp acquisition. The package uses the locked `yt-dlp` dependency and never embeds credentials. If current YouTube extraction requires cookies or a PO-token/provider, keep acquisition failed and follow official yt-dlp configuration guidance rather than adding a scraper.

Recommended cache/workspace: `${XDG_CACHE_HOME:-$HOME/.cache}/youtube-transcript-reconstruction`. The workspace is safe to reuse across configurations because each video/configuration pair has its own directory.

## Exact lifecycle

Resolve the skill directory as `SKILL_DIR`, then invoke the module from that project:

```bash
SKILL_DIR=/path/to/skills/youtube-transcript-reconstruction
uv sync --project "$SKILL_DIR" --group dev
uv run --project "$SKILL_DIR" python -m scripts.run prepare \
  'https://www.youtube.com/watch?v=dBHOEIqqijU&t=163s' \
  --workspace "$HOME/.cache/youtube-transcript-reconstruction" \
  --language th --model large-v3 --device auto --compute-type auto
```

`prepare` ignores `t=163s`, normalizes the video ID, ingests metadata/captions/native audio, runs local Whisper, aligns both evidence streams, and prints JSON with `video_id`, `config_key`, artifact paths, and `state: RECONCILIATION_REQUIRED`. It never silently starts semantic reconciliation.

```bash
uv run --project "$SKILL_DIR" python -m scripts.run bundle \
  --workspace "$WORKSPACE" --video-id dBHOEIqqijU --config-key KEY
```

`bundle` verifies deterministic inputs and writes `reconciliation-prompt.md`. Give that prompt to a fresh isolated agent or human reviewer. The fresh context reads `metadata.json` and `aligned.json`, writes only the named `reconciliation-result.json`, and returns only its path. It must preserve ambiguity and cannot author timestamps, provenance, rendered Markdown, audit fields, readiness, or self-attested numeric resolution.

```bash
uv run --project "$SKILL_DIR" python -m scripts.run finalize \
  --workspace "$WORKSPACE" --video-id dBHOEIqqijU --config-key KEY
uv run --project "$SKILL_DIR" python -m scripts.run validate \
  --workspace "$WORKSPACE" --video-id dBHOEIqqijU --config-key KEY
uv run --project "$SKILL_DIR" python -m scripts.run status \
  --workspace "$WORKSPACE" --video-id dBHOEIqqijU --config-key KEY
```

`finalize` schema-checks and cross-checks the result, then atomically renders `canonical.json`, `readable.md`, and `audit.json`; it never invokes an LLM. `validate` independently checks coverage, provenance, ranges, traceability, numeric risk, and uncertainty, writes `quality-gate.json`, and prints one of:

- `TRANSCRIPT_READY`: both evidence sources, complete mappings, no unresolved uncertainty/high-risk values, and all hard rules pass.
- `TRANSCRIPT_READY_WITH_WARNINGS`: hard rules pass with only allowed warnings such as missing captions without unresolved high-risk claims, low-risk uncertainty, low agreement without high-risk claims, low-risk single-source numbers, or benign overlap.
- `TRANSCRIPT_NOT_READY`: fail closed on missing data, unsupported corrections, unresolved high-risk claims, broken provenance/coverage, unreadable traceability, invalid ranges, or serious timeline inversion.

Exit status is `0` for a successful requested stage, `2` when reconciliation is required, and `1` for dependency, stage, finalization, or validation failure. There is no implicit `all` command.

## Host adapters

The Python package has no Hermes dependency. Hermes hosts can call `delegate_task(goal=..., context=...)` with the absolute prompt path and require a fresh child context whose only file output is `reconciliation-result.json`. Pi, OMP, Claude Code, Codex, OpenCode, Cursor, and other hosts can use their own isolated subagent/session primitive with the same contract. A host without fresh-context delegation can hand the prompt to a separate session/person and must stop at `RECONCILIATION_REQUIRED` until a valid result exists.

Stage 0 is a routing contract adopted by the host, not a global browser/network hook. The host must pass the canonical URL into `prepare`, preserve the printed `config-key`, and never expose raw ASR as downstream evidence while the gate is not ready.

## Recovery and cache behavior

Successful metadata, raw VTT, and native audio are reused by video ID. Whisper is reused only when decoded-audio content and transcription settings match; alignment is reused only when caption/Whisper hashes and algorithm version match. A changed aligned/schema/prompt hash invalidates reconciliation, finalization, and validation. A changed reconciliation result invalidates finalization and validation only.

Force one deterministic stage and its dependents with:

```bash
uv run --project "$SKILL_DIR" python -m scripts.run prepare URL \
  --workspace "$WORKSPACE" --force-stage ingest
# force-stage accepts ingest, transcribe, or align
```

Reconciliation and finalization are resumed through their explicit commands, not `--force-stage`. A failed stage can be rerun without deleting successful predecessors. If a lock is active, wait for the owning process; a stale lock reports PID/time and requires explicit recovery rather than silent deletion. Preserve extractor stderr and rerun the printed command after fixing the environment. Never downgrade `large-v3` silently when memory/model loading fails.

See `references/transcript-schema.md`, `references/reconciliation.md`, and `references/quality-gate.md` for the machine contract and review rules.
