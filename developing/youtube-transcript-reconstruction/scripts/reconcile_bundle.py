"""Render the isolated semantic reconciliation bundle.

This module deliberately has no model/agent invocation.  It validates the two
immutable deterministic inputs, computes the hashes that the reviewer is
allowed to copy, and writes a portable prompt atomically.  A host can hand the
prompt to any fresh-context reviewer; the only artifact that reviewer may
create is ``reconciliation-result.json``.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Mapping

try:  # package import
    from .models import (
        ReconciliationResult,
        SCHEMA_VERSION,
        canonical_json_bytes,
        sha256_bytes,
        sha256_file,
    )
except ImportError:  # pragma: no cover - useful when run from the skill dir
    from models import (  # type: ignore
        ReconciliationResult,
        SCHEMA_VERSION,
        canonical_json_bytes,
        sha256_bytes,
        sha256_file,
    )


_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CONFIG_KEY_RE = re.compile(r"^[0-9a-f]{16}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class BundleError(RuntimeError):
    """Raised when deterministic bundle inputs are missing or malformed."""


def _atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text through a sibling temporary file and replace it."""

    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        # O_EXCL avoids accidentally sharing a temporary file with another
        # bundle process.  The final replace is atomic on the same filesystem.
        fd, name = __import__("tempfile").mkstemp(
            prefix=f".{path.name}.", suffix=".partial", dir=os.fspath(path.parent)
        )
        temporary = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
        try:
            directory_fd = os.open(os.fspath(path.parent), os.O_RDONLY)
        except OSError:
            directory_fd = None
        if directory_fd is not None:
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise BundleError(f"missing {label} input: {path}")
    if path.name.endswith(".partial"):
        raise BundleError(f"partial {label} input is not valid: {path}")
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BundleError(f"invalid {label} JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise BundleError(f"{label} input must be a JSON object: {path}")
    return value


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise BundleError(f"{label} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise BundleError(f"{label} must be a finite number") from exc
    if not math.isfinite(result) or result < 0:
        raise BundleError(f"{label} must be finite and non-negative")
    return result


def _integer(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise BundleError(f"{label} must be an integer")
    if isinstance(value, int):
        return value
    # IDs are deliberately not accepted as arbitrary strings: result and
    # canonical models require stable integer IDs.
    raise BundleError(f"{label} must be an integer")


def _video_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _VIDEO_ID_RE.fullmatch(value):
        raise BundleError(f"{label} must be an 11-character YouTube video ID")
    return value


def _extract_segments(aligned: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = aligned.get("segments", aligned.get("aligned_segments"))
    if not isinstance(raw, list) or not raw:
        raise BundleError("aligned input must contain a non-empty segments array")
    result: list[Mapping[str, Any]] = []
    seen: set[int] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise BundleError(f"aligned segment {index} must be an object")
        segment_id = _integer(item.get("id"), f"aligned segment {index} id")
        if segment_id in seen:
            raise BundleError(f"aligned segment IDs are duplicated: {segment_id}")
        seen.add(segment_id)
        start = _finite_number(item.get("start"), f"aligned segment {segment_id} start")
        end = _finite_number(item.get("end"), f"aligned segment {segment_id} end")
        if end <= start:
            raise BundleError(f"aligned segment {segment_id} end must be greater than start")
        for side in ("youtube", "whisper"):
            ids = item.get(f"{side}_segment_ids", item.get(f"{side}_ids", []))
            if ids is None:
                ids = []
            if not isinstance(ids, list):
                raise BundleError(f"aligned segment {segment_id} {side} IDs must be an array")
            side_seen: set[int] = set()
            for source_index, source_id in enumerate(ids):
                numeric_id = _integer(source_id, f"aligned segment {segment_id} {side} ID {source_index}")
                if numeric_id in side_seen:
                    raise BundleError(
                        f"aligned segment {segment_id} has duplicate {side} source ID {numeric_id}"
                    )
                side_seen.add(numeric_id)
            texts = item.get(f"{side}_texts", [])
            if texts is None:
                texts = []
            if not isinstance(texts, list) or any(not isinstance(text, str) for text in texts):
                raise BundleError(f"aligned segment {segment_id} {side}_texts must be strings")
    return result


def _validate_metadata(metadata: Mapping[str, Any], requested_video_id: str | None) -> str:
    value = metadata.get("video_id", metadata.get("id"))
    if value is None:
        if requested_video_id is None:
            raise BundleError("metadata input has no video_id")
        return _video_id(requested_video_id, "video_id")
    found = _video_id(value, "metadata video_id")
    if requested_video_id is not None and found != requested_video_id:
        raise BundleError(f"metadata video_id {found!r} does not match {requested_video_id!r}")
    return found


def _validate_aligned_identity(
    aligned: Mapping[str, Any],
    video_id: str,
    config_key: str,
) -> None:
    if "video_id" in aligned and aligned.get("video_id") not in (None, video_id):
        raise BundleError("aligned video_id does not match metadata")
    if "config_key" in aligned and aligned.get("config_key") not in (None, config_key):
        raise BundleError("aligned config_key does not match bundle config key")
    schema = aligned.get("schema_version")
    if schema is not None and str(schema) not in {SCHEMA_VERSION, "1"}:
        raise BundleError(f"unsupported aligned schema_version: {schema!r}")


def _resolve_prompt_path(value: os.PathLike[str] | str | None, aligned_path: Path) -> Path:
    if value is None:
        return (aligned_path.parent / "reconciliation-prompt.md").resolve()
    candidate = Path(value).expanduser()
    # ``output_dir`` is a convenient host API spelling.  A path ending in
    # .md is unambiguously a prompt file; an existing directory (or a path
    # without a suffix) is treated as the config directory.
    if candidate.exists() and candidate.is_dir():
        candidate = candidate / "reconciliation-prompt.md"
    elif candidate.suffix.lower() not in {".md", ".markdown"} and not candidate.exists():
        candidate = candidate / "reconciliation-prompt.md"
    return candidate.resolve()


def _derive_config_key(
    aligned: Mapping[str, Any],
    prompt_path: Path,
    explicit: str | None,
) -> str:
    candidates = [explicit, aligned.get("config_key"), prompt_path.parent.name]
    for candidate in candidates:
        if isinstance(candidate, str) and _CONFIG_KEY_RE.fullmatch(candidate):
            return candidate
    raise BundleError("bundle requires a valid 16-hex config_key")


def _result_schema() -> dict[str, Any]:
    try:
        schema = ReconciliationResult.model_json_schema(by_alias=True)
    except AttributeError:  # pragma: no cover - Pydantic v1 compatibility
        schema = ReconciliationResult.schema(by_alias=True)  # type: ignore[attr-defined]
    if not isinstance(schema, dict):
        raise BundleError("could not render ReconciliationResult schema")
    return schema


def _prompt_text(
    *,
    metadata_path: Path,
    aligned_path: Path,
    result_path: Path,
    video_id: str,
    config_key: str,
    metadata_sha256: str,
    aligned_sha256: str,
    prompt_input_sha256: str,
    schema_version: str,
) -> str:
    schema_json = json.dumps(
        _result_schema(), ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
    )
    # Keep this text intentionally self-contained.  It has no downstream user
    # question and gives a fresh reviewer exactly one file to write.
    return f"""# Fresh-Context Reconciliation Contract

You are the isolated semantic reconciliation reviewer for a YouTube transcript. Your only deliverable is the JSON file named by this bundle. Do not answer any downstream question.

## Inputs

Read both input files completely before deciding anything:

- `{metadata_path}` — video and acquisition provenance.
- `{aligned_path}` — immutable caption/Whisper alignment, source text, flags, and numeric claims.

The bundle supplies the input SHA-256 values below. Copy them exactly; do not calculate or invent other hashes.

```text
Video ID: {video_id}
Config key: {config_key}
Schema version: {schema_version}
Aligned SHA-256: {aligned_sha256}
Metadata SHA-256: {metadata_sha256}
Prompt input SHA-256: {prompt_input_sha256}
Result path: {result_path}
```

Any pre-approved risk resolutions, if present, are contained in the metadata or aligned input. Copy them by claim ID only. An isolated reviewer MUST NOT create a new `risk_resolutions` entry.

## Decision rules

Write exactly one decision for every aligned segment ID. Preserve what was spoken, including substantive repetition, opinions, uncertainty, and disagreement. You may normalize spacing and obvious caption/ASR noise, repair a word only when the immutable source contains the literal original and the correction cites its source, and optionally look up spelling for an already-audible named entity. Do not summarize, fact-check, import internet facts, or resolve a number, measurement, price, model, or opinion by plausibility.

Conflicting or ambiguous numeric claims and high-risk single-source values remain `uncertain`, retain all available candidates, and carry no risk resolution unless the input bundle already includes a separately supplied independent-source artifact or an explicit human decision. You may copy a supplied resolution by claim ID only. Never self-attest a resolution. Use `[unclear]` when a non-numeric uncertainty has no candidate wording.

Set `readable_group` to a nondecreasing integer in aligned order. Headings and paragraph-break hints are optional. Keep reconstructed text faithful; the Python finalizer, not you, owns timestamps, provenance, Markdown, audit data, hashes, and readiness.

## Output schema

Write only `{result_path}` as UTF-8 JSON. It must have this shape:

```json
{{
  "schema_version": "{schema_version}",
  "video_id": "{video_id}",
  "config_key": "{config_key}",
  "input_hashes": {{
    "metadata": "{metadata_sha256}",
    "aligned": "{aligned_sha256}",
    "prompt": "{prompt_input_sha256}"
  }},
  "decisions": [
    {{
      "id": 1,
      "text": "faithful reconstructed text",
      "status": "exact|normalized|corrected|uncertain",
      "confidence": "high|medium|low",
      "corrections": [],
      "candidates": [],
      "flags": [],
      "readable_group": 1
    }}
  ]
}}
```

`risk_resolutions` entries, when copied from the supplied bundle input, use only `independent_source` or `human_review`. Independent-source evidence must be a non-ASR artifact path; human review must include the reviewer's identity and explicit decision. Do not add timestamps, source arrays, numeric summaries, rendered Markdown, audit fields, a quality state, or any field not in the schema.

## ReconciliationResult JSON Schema

```json
{schema_json}
```

## Final response

After writing and checking the JSON, respond to the parent with only the result path. Do not paste transcript text or claim readiness.
"""


def create_bundle(
    metadata_path: os.PathLike[str] | str,
    aligned_path: os.PathLike[str] | str,
    prompt_path: os.PathLike[str] | str | None = None,
    *,
    result_path: os.PathLike[str] | str | None = None,
    output_dir: os.PathLike[str] | str | None = None,
    video_id: str | None = None,
    config_key: str | None = None,
    schema_version: str = SCHEMA_VERSION,
    downstream_question: str | None = None,
    user_question: str | None = None,
    **_: Any,
) -> dict[str, Any]:
    """Validate deterministic inputs and atomically write a reviewer prompt.

    ``downstream_question`` and ``user_question`` are accepted only for host
    compatibility and are deliberately ignored; no user question belongs in a
    reconciliation bundle.
    """

    del downstream_question, user_question
    if schema_version != SCHEMA_VERSION:
        raise BundleError(f"unsupported schema_version: {schema_version!r}")
    metadata = Path(metadata_path).expanduser().resolve()
    aligned = Path(aligned_path).expanduser().resolve()
    if output_dir is not None and prompt_path is None:
        prompt_path = Path(output_dir).expanduser().resolve()
    prompt = _resolve_prompt_path(prompt_path, aligned)
    metadata_object = _read_json_object(metadata, "metadata")
    aligned_object = _read_json_object(aligned, "aligned")
    _extract_segments(aligned_object)
    found_video_id = _validate_metadata(metadata_object, video_id)
    found_config_key = _derive_config_key(aligned_object, prompt, config_key)
    _validate_aligned_identity(aligned_object, found_video_id, found_config_key)

    metadata_sha256 = sha256_file(metadata)
    aligned_sha256 = sha256_file(aligned)
    if not _HEX64_RE.fullmatch(metadata_sha256) or not _HEX64_RE.fullmatch(aligned_sha256):
        raise BundleError("could not compute deterministic input hashes")
    prompt_input_sha256 = sha256_bytes(
        canonical_json_bytes(
            {
                "aligned": aligned_sha256,
                "config_key": found_config_key,
                "metadata": metadata_sha256,
                "schema_version": SCHEMA_VERSION,
                "video_id": found_video_id,
            }
        )
    )
    destination_result = (
        Path(result_path).expanduser().resolve()
        if result_path is not None
        else prompt.parent / "reconciliation-result.json"
    )
    # Resolve the destination before rendering so the exact absolute path is
    # in the prompt and no stale relative path can be copied by a reviewer.
    destination_result.parent.mkdir(parents=True, exist_ok=True)
    rendered = _prompt_text(
        metadata_path=metadata,
        aligned_path=aligned,
        result_path=destination_result,
        video_id=found_video_id,
        config_key=found_config_key,
        metadata_sha256=metadata_sha256,
        aligned_sha256=aligned_sha256,
        prompt_input_sha256=prompt_input_sha256,
        schema_version=SCHEMA_VERSION,
    )
    _atomic_write_text(prompt, rendered)
    return {
        "prompt_path": prompt,
        "reconciliation_prompt_path": prompt,
        "result_path": destination_result,
        "reconciliation_result_path": destination_result,
        "video_id": found_video_id,
        "config_key": found_config_key,
        "input_hashes": {
            "metadata": metadata_sha256,
            "aligned": aligned_sha256,
            "prompt": prompt_input_sha256,
        },
    }


# Public aliases used by hosts and the stage dispatcher.
bundle = create_bundle
render_reconciliation_bundle = create_bundle


__all__ = ["BundleError", "bundle", "create_bundle", "render_reconciliation_bundle"]
