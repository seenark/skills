"""Validate semantic decisions and render deterministic transcript artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from html import escape as html_escape
from pathlib import Path
from typing import Any
import hashlib
import json
import math
import re

from .models import (
    ArtifactError,
    CanonicalSegment,
    CanonicalSources,
    CanonicalTranscript,
    NumericClaim,
    NumericCandidate,
    ReconciliationDecision,
    ReconciliationResult,
    SCHEMA_VERSION,
    SourceSegment,
    WhisperSegment,
    write_json_atomic,
    write_text_atomic,
)


class FinalizationError(RuntimeError):
    """Raised when semantic output cannot be safely joined to provenance."""


def _read_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise FinalizationError(f"missing {label}: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise FinalizationError(f"invalid {label} JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise FinalizationError(f"{label} must be a JSON object: {path}")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise FinalizationError(f"could not hash {path}: {exc}") from exc
    return digest.hexdigest()


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool):
        raise FinalizationError(f"{label} must be a finite non-negative number")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise FinalizationError(f"{label} must be a finite non-negative number") from exc
    if not math.isfinite(number) or number < 0:
        raise FinalizationError(f"{label} must be a finite non-negative number")
    return number


def _integer(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise FinalizationError(f"{label} must be a non-negative integer")
    return value


def _segments(aligned: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = aligned.get("segments", aligned.get("aligned_segments"))
    if not isinstance(raw, list) or not raw:
        raise FinalizationError("aligned artifact has no segments")
    result: list[dict[str, Any]] = []
    ids: set[int] = set()
    for index, value in enumerate(raw):
        if not isinstance(value, Mapping):
            raise FinalizationError(f"aligned segment {index} is not an object")
        item = dict(value)
        segment_id = _integer(item.get("id"), f"aligned segment {index} id")
        if segment_id in ids:
            raise FinalizationError(f"duplicate aligned segment id {segment_id}")
        ids.add(segment_id)
        start = _finite(item.get("start"), f"aligned segment {segment_id} start")
        end = _finite(item.get("end"), f"aligned segment {segment_id} end")
        if end <= start:
            raise FinalizationError(f"aligned segment {segment_id} end must be greater than start")
        item["id"] = segment_id
        item["start"] = start
        item["end"] = end
        result.append(item)
    return result


def _source_ids(item: Mapping[str, Any], side: str, segment_id: int) -> list[int]:
    value = item.get(f"{side}_segment_ids", item.get(f"{side}_ids", []))
    if value is None:
        value = []
    if not isinstance(value, list):
        raise FinalizationError(f"aligned segment {segment_id} {side} IDs must be an array")
    ids = [_integer(raw, f"aligned segment {segment_id} {side} source id") for raw in value]
    if len(ids) != len(set(ids)):
        raise FinalizationError(f"aligned segment {segment_id} has duplicate {side} source ids")
    return ids


def _payloads(item: Mapping[str, Any], side: str, ids: Sequence[int], segment_id: int) -> list[dict[str, Any]]:
    raw = item.get(f"{side}_segments")
    if raw is None:
        raw = item.get(f"{side}_source_segments")
    if not isinstance(raw, list):
        raise FinalizationError(
            f"aligned segment {segment_id} is missing immutable {side}_segments provenance"
        )
    payloads: list[dict[str, Any]] = []
    by_id: dict[int, dict[str, Any]] = {}
    for index, value in enumerate(raw):
        if not isinstance(value, Mapping):
            raise FinalizationError(f"aligned segment {segment_id} {side} payload {index} is not an object")
        payload = dict(value)
        source_id = _integer(payload.get("id"), f"aligned segment {segment_id} {side} payload id")
        if source_id in by_id:
            raise FinalizationError(f"aligned segment {segment_id} duplicates {side} payload {source_id}")
        if source_id not in ids:
            raise FinalizationError(
                f"aligned segment {segment_id} has unlisted {side} payload id {source_id}"
            )
        _finite(payload.get("start"), f"{side} source {source_id} start")
        _finite(payload.get("end"), f"{side} source {source_id} end")
        if float(payload["end"]) <= float(payload["start"]):
            raise FinalizationError(f"{side} source {source_id} end must be greater than start")
        if not isinstance(payload.get("text"), str):
            raise FinalizationError(f"{side} source {source_id} text must be a string")
        by_id[source_id] = payload
    if set(by_id) != set(ids):
        raise FinalizationError(
            f"aligned segment {segment_id} {side} provenance IDs do not match its source IDs"
        )
    for source_id in ids:
        payloads.append(by_id[source_id])
    return payloads


def _source_texts(item: Mapping[str, Any], side: str, payloads: Sequence[Mapping[str, Any]], segment_id: int) -> list[str]:
    value = item.get(f"{side}_texts")
    if value is None:
        value = [payload.get("text", "") for payload in payloads]
    if not isinstance(value, list) or any(not isinstance(text, str) for text in value):
        raise FinalizationError(f"aligned segment {segment_id} {side}_texts must be strings")
    payload_texts = [str(payload.get("text", "")) for payload in payloads]
    if value != payload_texts:
        raise FinalizationError(f"aligned segment {segment_id} {side} source text was changed")
    return list(value)


def _sanitize_word(value: Mapping[str, Any], *, whisper: bool) -> dict[str, Any]:
    output: dict[str, Any] = {"word": str(value.get("word", ""))}
    if "start" in value:
        output["start"] = value.get("start")
    if "end" in value:
        output["end"] = value.get("end")
    if "probability" in value:
        output["probability"] = value.get("probability")
    if whisper and "confidence" in value and "probability" not in output:
        output["probability"] = value.get("confidence")
    if not whisper and (output.get("start") is None or output.get("end") is None):
        output.pop("start", None)
        output.pop("end", None)
    return output


def _sanitize_source(value: Mapping[str, Any], *, whisper: bool) -> dict[str, Any]:
    allowed = {"id", "start", "end", "text", "words"}
    if whisper:
        allowed.update({"avg_logprob", "no_speech_prob", "temperature", "compression_ratio", "probability"})
    else:
        allowed.update({"raw_text", "start_timestamp", "end_timestamp", "identifier", "normalized_text", "deduplicated"})
    output = {key: value[key] for key in allowed if key in value}
    raw_words = value.get("words", [])
    if raw_words is None:
        raw_words = []
    if not isinstance(raw_words, list):
        raise FinalizationError(f"source {value.get('id')} words must be an array")
    words: list[dict[str, Any]] = []
    for word in raw_words:
        if not isinstance(word, Mapping):
            raise FinalizationError(f"source {value.get('id')} word must be an object")
        words.append(_sanitize_word(word, whisper=whisper))
    output["words"] = words
    return output


def _numeric_claims(item: Mapping[str, Any], segment_id: int) -> list[dict[str, Any]]:
    raw = item.get("numeric_claims", [])
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise FinalizationError(f"aligned segment {segment_id} numeric_claims must be an array")
    claims: list[dict[str, Any]] = []
    for claim in raw:
        if not isinstance(claim, Mapping):
            raise FinalizationError(f"aligned segment {segment_id} numeric claim is not an object")
        value = dict(claim)
        value.setdefault("aligned_segment_id", segment_id)
        try:
            parsed = NumericClaim.model_validate(value)
        except Exception as exc:
            raise FinalizationError(f"invalid numeric claim in aligned segment {segment_id}: {exc}") from exc
        data = parsed.model_dump(mode="json", by_alias=True, exclude_none=False)
        high_risk = bool(data.get("high_risk"))
        if not high_risk:
            candidates = list(data.get("youtube_candidates", [])) + list(data.get("whisper_candidates", []))
            high_risk = any(candidate.get("risk") == "high" or candidate.get("kind") not in {None, "numeric"} for candidate in candidates)
        data["high_risk"] = high_risk
        data["inspected"] = True
        claims.append(data)
    return claims


def _identity(metadata: Mapping[str, Any], aligned: Mapping[str, Any], result: Mapping[str, Any], config_root: Path) -> tuple[str, str]:
    video_id = metadata.get("video_id", metadata.get("id"))
    if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise FinalizationError("metadata has no valid video_id")
    for label, payload in (("aligned", aligned), ("reconciliation", result)):
        if payload.get("video_id") not in (None, video_id):
            raise FinalizationError(f"{label} video_id does not match metadata")
    config_key = result.get("config_key") or aligned.get("config_key") or config_root.name
    if not isinstance(config_key, str) or not re.fullmatch(r"[0-9a-f]{16}", config_key):
        raise FinalizationError("finalization requires a valid 16-hex config_key")
    if aligned.get("config_key") not in (None, config_key):
        raise FinalizationError("aligned config_key does not match reconciliation")
    if result.get("schema_version") not in (None, SCHEMA_VERSION, "1"):
        raise FinalizationError("unsupported reconciliation schema_version")
    return video_id, config_key


def _expected_prompt_hash(metadata_path: Path, aligned_path: Path, video_id: str, config_key: str) -> str:
    values = {
        "aligned": _sha256_file(aligned_path),
        "config_key": config_key,
        "metadata": _sha256_file(metadata_path),
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
    }
    encoded = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _parse_result(result_payload: Mapping[str, Any], *, video_id: str, config_key: str, metadata_path: Path, aligned_path: Path) -> ReconciliationResult:
    try:
        result = ReconciliationResult.model_validate(result_payload)
    except Exception as exc:
        raise FinalizationError(f"invalid reconciliation-result schema: {exc}") from exc
    if result.video_id != video_id or result.config_key != config_key:
        raise FinalizationError("reconciliation result video/config identity mismatch")
    expected = {
        "metadata": _sha256_file(metadata_path),
        "aligned": _sha256_file(aligned_path),
        "prompt": _expected_prompt_hash(metadata_path, aligned_path, video_id, config_key),
    }
    for key, value in expected.items():
        if result.input_hashes.get(key) != value:
            raise FinalizationError(f"reconciliation input hash mismatch for {key}")
    return result


def _decision_checks(decisions: Sequence[ReconciliationDecision], aligned: Sequence[Mapping[str, Any]]) -> dict[int, ReconciliationDecision]:
    aligned_ids = [_integer(item.get("id"), "aligned id") for item in aligned]
    by_id: dict[int, ReconciliationDecision] = {}
    for decision in decisions:
        if decision.id in by_id:
            raise FinalizationError(f"duplicate reconciliation decision id {decision.id}")
        by_id[decision.id] = decision
    if set(by_id) != set(aligned_ids):
        missing = sorted(set(aligned_ids) - set(by_id))
        extra = sorted(set(by_id) - set(aligned_ids))
        raise FinalizationError(f"reconciliation decision coverage mismatch; missing={missing}, extra={extra}")
    previous_group = -1
    seen_groups: set[int] = set()
    for item in aligned:
        decision = by_id[item["id"]]
        if decision.readable_group < previous_group:
            raise FinalizationError("readable_group values must be nondecreasing")
        if decision.readable_group != previous_group:
            if decision.readable_group in seen_groups:
                raise FinalizationError("readable_group values must remain adjacent")
            seen_groups.add(decision.readable_group)
            previous_group = decision.readable_group
    return by_id


def _resolution_key(value: Mapping[str, Any]) -> tuple[str, str, str, str | None]:
    return (
        str(value.get("numeric_claim_id", "")),
        str(value.get("method", "")),
        str(value.get("evidence", "")),
        value.get("reviewer") if isinstance(value.get("reviewer"), str) else None,
    )


def _approved_human_resolutions(
    metadata: Mapping[str, Any],
    aligned: Mapping[str, Any],
    config_root: Path,
) -> set[tuple[str, str, str, str | None]]:
    records: list[Any] = []
    for payload in (metadata, aligned):
        for key in ("approved_risk_resolutions", "risk_resolutions", "human_review_resolutions"):
            value = payload.get(key)
            if isinstance(value, list):
                records.extend(value)
    for path in (config_root / "human-review.json", config_root / "risk-resolutions.json"):
        if path.is_file():
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(value, list):
                records.extend(value)
            elif isinstance(value, Mapping):
                records.extend(value.get("risk_resolutions", []))
    return {
        _resolution_key(record)
        for record in records
        if isinstance(record, Mapping)
        and record.get("method") == "human_review"
    }


def _validate_decision_semantics(
    decision: ReconciliationDecision,
    youtube_text: str,
    whisper_text: str,
    claim_ids: set[str],
    config_root: Path,
    approved_human_resolutions: set[tuple[str, str, str, str | None]],
) -> None:
    source_text = f"{youtube_text} {whisper_text}"
    for correction in decision.corrections:
        original = correction.from_
        if original not in source_text:
            raise FinalizationError(f"decision {decision.id} correction cites text absent from immutable sources")
        if correction.to not in decision.text:
            raise FinalizationError(f"decision {decision.id} correction target is absent from reconstructed text")
        if not correction.source.strip():
            raise FinalizationError(f"decision {decision.id} correction has no source")
    if decision.status == "uncertain" and not decision.candidates and "[unclear]" not in decision.text:
        raise FinalizationError(f"uncertain decision {decision.id} drops candidates")
    for resolution in decision.risk_resolutions:
        if resolution.numeric_claim_id not in claim_ids:
            raise FinalizationError(
                f"decision {decision.id} risk resolution references unknown numeric claim {resolution.numeric_claim_id}"
            )
        if resolution.method == "human_review" and _resolution_key(
            resolution.model_dump(mode="json", by_alias=True)
        ) not in approved_human_resolutions:
            raise FinalizationError(
                f"decision {decision.id} contains an unapproved human risk resolution"
            )
        if resolution.method == "independent_source":
            evidence = Path(resolution.evidence).expanduser()
            if not evidence.is_absolute():
                evidence = (config_root / evidence).resolve()
            if not evidence.is_file():
                raise FinalizationError(
                    f"decision {decision.id} independent evidence does not exist: {resolution.evidence}"
                )
            lowered = evidence.name.casefold()
            if any(token in lowered for token in ("whisper", "asr", "aligned")):
                raise FinalizationError("risk resolution evidence must not be raw ASR/alignment output")


def _source_union(youtube: Sequence[Mapping[str, Any]], whisper: Sequence[Mapping[str, Any]], segment_id: int) -> tuple[float, float]:
    payloads = list(youtube) + list(whisper)
    if not payloads:
        raise FinalizationError(f"aligned segment {segment_id} has no source provenance")
    starts = [_finite(item.get("start"), "source start") for item in payloads]
    ends = [_finite(item.get("end"), "source end") for item in payloads]
    start, end = min(starts), max(ends)
    if end <= start:
        raise FinalizationError(f"aligned segment {segment_id} source union is invalid")
    return start, end


def _compact_ids(ids: Sequence[int]) -> str:
    if not ids:
        return ""
    ordered = sorted(ids)
    ranges: list[str] = []
    start = previous = ordered[0]
    for value in ordered[1:]:
        if value == previous + 1:
            previous = value
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = value
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(ranges)


def _timecode(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def _escape_markdown(value: str) -> str:
    escaped = html_escape(value, quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|>])", r"\\\1", escaped)


def _render_readable(
    canonical_segments: Sequence[CanonicalSegment],
    decisions: Mapping[int, ReconciliationDecision],
) -> tuple[str, list[dict[str, Any]]]:
    lines: list[str] = ["# Reconstructed Transcript", ""]
    mappings: list[dict[str, Any]] = []
    index = 0
    while index < len(canonical_segments):
        first = canonical_segments[index]
        group = first.readable_group
        group_segments: list[CanonicalSegment] = []
        while index < len(canonical_segments) and canonical_segments[index].readable_group == group:
            group_segments.append(canonical_segments[index])
            index += 1
        decision = decisions[group_segments[0].id]
        if decision.paragraph_break_before and lines[-1] != "":
            lines.append("")
        heading = decision.heading
        if heading:
            lines.append(f"## {_escape_markdown(heading)}")
            lines.append("")
        ids = [segment.id for segment in group_segments]
        start = min(segment.start for segment in group_segments)
        end = max(segment.end for segment in group_segments)
        lines.append(f"<!-- segments: {_compact_ids(ids)} | {_timecode(start)}-{_timecode(end)} -->")
        for segment in group_segments:
            lines.append(_escape_markdown(segment.text))
        lines.append("")
        mappings.append(
            {
                "readable_group": group,
                "canonical_ids": ids,
                "start": start,
                "end": end,
            }
        )
    return "\n".join(lines).rstrip() + "\n", mappings


def _audit_payload(
    *,
    video_id: str,
    config_key: str,
    metadata: Mapping[str, Any],
    metadata_path: Path,
    aligned_path: Path,
    result_path: Path,
    prompt_hash: str,
    decisions: Mapping[int, ReconciliationDecision],
    canonical_segments: Sequence[CanonicalSegment],
    readable_mappings: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    decision_rows = [
        decisions[segment.id].model_dump(mode="json", by_alias=True, exclude_none=False)
        for segment in canonical_segments
    ]
    corrections = [
        {"decision_id": decision.id, **correction.model_dump(mode="json", by_alias=True)}
        for decision in decisions.values()
        for correction in decision.corrections
    ]
    numeric_claims = [
        claim.model_dump(mode="json", by_alias=True, exclude_none=False)
        for segment in canonical_segments
        for claim in segment.numeric_claims
    ]
    uncertainties = [
        {
            "decision_id": decision.id,
            "text": decision.text,
            "candidates": [
                candidate if isinstance(candidate, str) else candidate.model_dump(mode="json", exclude_none=False)
                for candidate in decision.candidates
            ],
        }
        for decision in decisions.values()
        if decision.status == "uncertain"
    ]
    youtube_ids = [source.id for segment in canonical_segments for source in segment.sources.youtube]
    whisper_ids = [source.id for segment in canonical_segments for source in segment.sources.whisper]
    return {
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
        "config_key": config_key,
        "input_hashes": {
            "metadata": _sha256_file(metadata_path),
            "aligned": _sha256_file(aligned_path),
            "reconciliation": _sha256_file(result_path),
            "prompt": prompt_hash,
        },
        "source_settings": {
            "requested_language": metadata.get("requested_language"),
            "selected_caption_track": metadata.get("selected_caption_track", metadata.get("selected_caption")),
            "warnings": metadata.get("warnings", []),
        },
        "decisions": decision_rows,
        "corrections": corrections,
        "numeric_claims": numeric_claims,
        "uncertainties": uncertainties,
        "coverage": {
            "aligned_ids": [segment.id for segment in canonical_segments],
            "canonical_ids": [segment.id for segment in canonical_segments],
            "readable_ids": [item for mapping in readable_mappings for item in mapping["canonical_ids"]],
            "youtube_source_ids": youtube_ids,
            "whisper_source_ids": whisper_ids,
            "readable_mappings": list(readable_mappings),
        },
        "validation": None,
    }


def _source_map(values: Any) -> dict[int, dict[str, Any]]:
    if not isinstance(values, list):
        return {}
    output: dict[int, dict[str, Any]] = {}
    for value in values:
        if isinstance(value, Mapping) and isinstance(value.get("id"), int):
            output[value["id"]] = dict(value)
    return output


def _attach_available_provenance(
    aligned: Mapping[str, Any],
    aligned_rows: list[dict[str, Any]],
    metadata_path: Path,
    aligned_path: Path,
) -> None:
    """Fill compact alignment rows from immutable top-level/source artifacts."""

    maps = {
        "youtube": _source_map(aligned.get("youtube_segments", aligned.get("caption_segments"))),
        "whisper": _source_map(aligned.get("whisper_segments")),
    }
    whisper_path = aligned_path.parent / "whisper.json"
    if not maps["whisper"] and whisper_path.is_file():
        try:
            payload = json.loads(whisper_path.read_text(encoding="utf-8"))
            maps["whisper"] = _source_map(payload.get("segments") if isinstance(payload, Mapping) else payload)
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass
    caption_candidates: list[Path] = []
    metadata_value: Any = None
    try:
        metadata_value = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        metadata_value = None
    if isinstance(metadata_value, Mapping):
        for key in ("caption_path", "selected_caption_path"):
            value = metadata_value.get(key)
            if isinstance(value, str) and value:
                caption_candidates.append(Path(value).expanduser())
        selected = metadata_value.get("caption")
        if isinstance(selected, Mapping) and isinstance(selected.get("path"), str):
            caption_candidates.append(Path(selected["path"]).expanduser())
    caption_candidates.extend(sorted(metadata_path.parent.glob("source/*.vtt")))
    if not maps["youtube"]:
        try:
            from .captions import parse_caption_file

            for candidate in caption_candidates:
                if candidate.is_file():
                    parsed = parse_caption_file(candidate)
                    maps["youtube"] = _source_map([segment.as_dict() for segment in parsed.segments])
                    if maps["youtube"]:
                        break
        except Exception:
            pass
    for row in aligned_rows:
        for side in ("youtube", "whisper"):
            key = f"{side}_segments"
            if key not in row:
                ids = _source_ids(row, side, row["id"])
                row[key] = [maps[side][source_id] for source_id in ids if source_id in maps[side]]


def finalize(
    metadata_path: str | Path,
    aligned_path: str | Path,
    reconciliation_result_path: str | Path,
    output_dir: str | Path | None = None,
    *,
    config_root: str | Path | None = None,
    canonical_path: str | Path | None = None,
    readable_path: str | Path | None = None,
    audit_path: str | Path | None = None,
    **_: Any,
) -> dict[str, Path]:
    """Validate semantic decisions and atomically render final artifacts."""

    metadata_file = Path(metadata_path).expanduser().resolve()
    aligned_file = Path(aligned_path).expanduser().resolve()
    result_file = Path(reconciliation_result_path).expanduser().resolve()
    root = Path(config_root or output_dir or result_file.parent).expanduser().resolve()
    metadata = _read_object(metadata_file, "metadata")
    aligned = _read_object(aligned_file, "aligned")
    result_payload = _read_object(result_file, "reconciliation result")
    video_id, config_key = _identity(metadata, aligned, result_payload, root)
    aligned_rows = _segments(aligned)
    _attach_available_provenance(aligned, aligned_rows, metadata_file, aligned_file)
    approved_human_resolutions = _approved_human_resolutions(metadata, aligned, root)
    result = _parse_result(result_payload, video_id=video_id, config_key=config_key, metadata_path=metadata_file, aligned_path=aligned_file)
    decisions = _decision_checks(result.decisions, aligned_rows)

    prepared: list[dict[str, Any]] = []
    all_claim_ids: set[str] = set()
    for item in aligned_rows:
        segment_id = item["id"]
        youtube_ids = _source_ids(item, "youtube", segment_id)
        whisper_ids = _source_ids(item, "whisper", segment_id)
        youtube_payloads = _payloads(item, "youtube", youtube_ids, segment_id)
        whisper_payloads = _payloads(item, "whisper", whisper_ids, segment_id)
        youtube_texts = _source_texts(item, "youtube", youtube_payloads, segment_id)
        whisper_texts = _source_texts(item, "whisper", whisper_payloads, segment_id)
        claims = _numeric_claims(item, segment_id)
        all_claim_ids.update(str(claim["id"]) for claim in claims)
        prepared.append(
            {
                "item": item,
                "youtube_ids": youtube_ids,
                "whisper_ids": whisper_ids,
                "youtube_payloads": youtube_payloads,
                "whisper_payloads": whisper_payloads,
                "youtube_text": " ".join(youtube_texts),
                "whisper_text": " ".join(whisper_texts),
                "claims": claims,
                "start": _source_union(youtube_payloads, whisper_payloads, segment_id)[0],
                "end": _source_union(youtube_payloads, whisper_payloads, segment_id)[1],
            }
        )
    for row in prepared:
        _validate_decision_semantics(
            decisions[row["item"]["id"]],
            row["youtube_text"],
            row["whisper_text"],
            {str(claim["id"]) for claim in row["claims"]},
            root,
            approved_human_resolutions,
        )

    # Build canonical records only after every semantic and provenance check has passed.
    canonical_rows: list[CanonicalSegment] = []
    for row in prepared:
        decision = decisions[row["item"]["id"]]
        source_mode = "both"
        youtube_sources = [SourceSegment.model_validate(_sanitize_source(payload, whisper=False)) for payload in row["youtube_payloads"]]
        whisper_sources = [WhisperSegment.model_validate(_sanitize_source(payload, whisper=True)) for payload in row["whisper_payloads"]]
        flags = list(dict.fromkeys([*row["item"].get("flags", []), *decision.flags]))
        canonical_rows.append(
            CanonicalSegment(
                id=row["item"]["id"],
                start=row["start"],
                end=row["end"],
                text=decision.text,
                sources=CanonicalSources(youtube=youtube_sources, whisper=whisper_sources),
                flags=flags,
                numeric_claims=[NumericClaim.model_validate(claim) for claim in row["claims"]],
                readable_group=decision.readable_group,
            )
        )
    source_mode = "both" if any(segment.sources.youtube for segment in canonical_rows) and any(segment.sources.whisper for segment in canonical_rows) else "whisper_only"

    for index in range(1, len(canonical_rows)):
        previous = canonical_rows[index - 1]
        current = canonical_rows[index]
        if previous.end > current.start:
            midpoint = (previous.end + current.start) / 2.0
            if previous.start < midpoint < current.end:
                previous.end = midpoint
                current.start = midpoint
                previous.flags = list(dict.fromkeys([*previous.flags, "canonical_boundary_normalized"]))
                current.flags = list(dict.fromkeys([*current.flags, "canonical_boundary_normalized"]))
            else:
                previous.flags = list(dict.fromkeys([*previous.flags, "timestamp_overlap"]))
                current.flags = list(dict.fromkeys([*current.flags, "timestamp_overlap"]))

    canonical = CanonicalTranscript(
        schema_version=SCHEMA_VERSION,
        video_id=video_id,
        config_key=config_key,
        source_mode=source_mode,
        segments=canonical_rows,
    )
    readable_text, readable_mappings = _render_readable(canonical_rows, decisions)
    prompt_hash = result.input_hashes.get("prompt", _expected_prompt_hash(metadata_file, aligned_file, video_id, config_key))
    audit = _audit_payload(
        video_id=video_id,
        config_key=config_key,
        metadata=metadata,
        metadata_path=metadata_file,
        aligned_path=aligned_file,
        result_path=result_file,
        prompt_hash=prompt_hash,
        decisions=decisions,
        canonical_segments=canonical_rows,
        readable_mappings=readable_mappings,
    )

    root.mkdir(parents=True, exist_ok=True)
    canonical_destination = Path(canonical_path).expanduser().resolve() if canonical_path else root / "canonical.json"
    readable_destination = Path(readable_path).expanduser().resolve() if readable_path else root / "readable.md"
    audit_destination = Path(audit_path).expanduser().resolve() if audit_path else root / "audit.json"
    write_json_atomic(canonical_destination, canonical)
    write_text_atomic(readable_destination, readable_text)
    write_json_atomic(audit_destination, audit)
    return {
        "canonical_path": canonical_destination,
        "readable_path": readable_destination,
        "audit_path": audit_destination,
    }


finalize_workspace = finalize
render_final_artifacts = finalize
run_finalization = finalize

__all__ = [
    "FinalizationError",
    "finalize",
    "finalize_workspace",
    "render_final_artifacts",
    "run_finalization",
]
