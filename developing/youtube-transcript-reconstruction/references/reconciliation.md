# Fresh-Context Reconciliation Contract

You are the isolated semantic reconciliation reviewer for a YouTube transcript. Your only deliverable is the JSON file named by the bundle. Do not answer the user's downstream question.

## Inputs

Read both input files completely before deciding anything:

- `{{METADATA_PATH}}` — video and acquisition provenance.
- `{{ALIGNED_PATH}}` — immutable caption/Whisper alignment, source text, flags, and numeric claims.

The bundle also supplies input SHA-256 values below. Copy them exactly; do not calculate or invent other hashes.

```text
Video ID: {{VIDEO_ID}}
Config key: {{CONFIG_KEY}}
Schema version: {{SCHEMA_VERSION}}
Aligned SHA-256: {{ALIGNED_SHA256}}
Metadata SHA-256: {{METADATA_SHA256}}
Prompt input SHA-256: {{PROMPT_INPUT_SHA256}}
Result path: {{RESULT_PATH}}
```

## Decision rules

Write exactly one decision for every aligned segment ID. Preserve what was spoken, including substantive repetition, opinions, uncertainty, and disagreement. You may normalize spacing and obvious caption/ASR noise, repair a word only when the immutable source contains the literal original and the correction cites its source, and optionally look up spelling for an already-audible named entity. Do not summarize, fact-check, import internet facts, or resolve a number, measurement, price, model, or opinion by plausibility.

Conflicting or ambiguous numeric claims and high-risk single-source values remain `uncertain`, retain all available candidates, and carry no risk resolution unless the input bundle already includes a separately supplied independent-source artifact or an explicit human decision. You may copy a supplied resolution by claim ID only. Never self-attest a resolution. Use `[unclear]` when a non-numeric uncertainty has no candidate wording.

Set `readable_group` to a nondecreasing integer in aligned order. Headings and paragraph-break hints are optional. Keep reconstructed text faithful; the Python finalizer, not you, owns timestamps, provenance, Markdown, audit data, hashes, and readiness.

## Output schema

Write only `{{RESULT_PATH}}` as UTF-8 JSON. It must have this shape:

```json
{
  "schema_version": "{{SCHEMA_VERSION}}",
  "video_id": "{{VIDEO_ID}}",
  "config_key": "{{CONFIG_KEY}}",
  "input_hashes": {
    "metadata": "{{METADATA_SHA256}}",
    "aligned": "{{ALIGNED_SHA256}}",
    "prompt": "{{PROMPT_INPUT_SHA256}}"
  },
  "decisions": [
    {
      "id": 1,
      "text": "faithful reconstructed text",
      "status": "exact|normalized|corrected|uncertain",
      "confidence": "high|medium|low",
      "corrections": [],
      "candidates": [],
      "flags": [],
      "readable_group": 1
    }
  ]
}
```

`risk_resolutions` entries, when copied from the supplied bundle input, use only `independent_source` or `human_review`. Independent-source evidence must be a non-ASR artifact path; human review must include the reviewer's identity and explicit decision. Do not add timestamps, source arrays, numeric summaries, rendered Markdown, audit fields, a quality state, or any field not in the schema.

## Final response

After writing and checking the JSON, respond to the parent with only the result path. Do not paste transcript text or claim readiness.
