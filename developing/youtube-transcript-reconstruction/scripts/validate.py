"""Independent validation and readiness quality gate for final artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
import hashlib
import json
import math
import re

from .models import (
    CanonicalTranscript,
    ReconciliationResult,
    SCHEMA_VERSION,
    write_json_atomic,
)

READY = "TRANSCRIPT_READY"
READY_WITH_WARNINGS = "TRANSCRIPT_READY_WITH_WARNINGS"
NOT_READY = "TRANSCRIPT_NOT_READY"
_STATES = {READY, READY_WITH_WARNINGS, NOT_READY}
_MARKER_RE = re.compile(
    r"^\s*<!--\s*segments:\s*(?P<ids>[0-9][0-9,\- ]*)\s*\|\s*"
    r"(?P<start>[0-9]{2,}:?[0-9]{2}:[0-9]{2}\.\d{3})-"
    r"(?P<end>[0-9]{2,}:?[0-9]{2}:[0-9]{2}\.\d{3})\s*-->\s*$"
)
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_KEY_RE = re.compile(r"^[0-9a-f]{16}$")


class ValidationError(RuntimeError):
    """Raised only for invalid validator invocation, not quality failures."""


def _hash(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _read(path: Path) -> tuple[Any | None, str | None]:
    if not path.is_file():
        return None, f"missing artifact: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON artifact {path}: {exc}"


def _object(value: Any, label: str) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(value, dict):
        return None, f"{label} must be a JSON object"
    return value, None


def _finite(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    try:
        return math.isfinite(float(value)) and float(value) >= 0
    except (TypeError, ValueError):
        return False


def _ids(value: Any) -> list[int] | None:
    if not isinstance(value, list):
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) or item < 0 for item in value):
        return None
    return list(value)


def _rule(rules: list[dict[str, Any]], name: str, passed: bool, severity: str, detail: str) -> None:
    rules.append({"name": name, "passed": bool(passed), "severity": severity, "detail": detail})


def _add_hard(rules: list[dict[str, Any]], errors: list[str], name: str, passed: bool, detail: str) -> None:
    _rule(rules, name, passed, "hard", detail)
    if not passed:
        errors.append(f"{name}: {detail}")


def _add_warning(rules: list[dict[str, Any]], warnings: list[str], name: str, present: bool, detail: str) -> None:
    _rule(rules, name, not present, "warning", detail)
    if present:
        warnings.append(f"{name}: {detail}")


def _parse_marker_ids(value: str) -> list[int]:
    ids: list[int] = []
    for token in value.split(","):
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            parts = token.split("-")
            if len(parts) != 2 or not all(part.strip().isdigit() for part in parts):
                raise ValueError("malformed segment range")
            start, end = (int(part.strip()) for part in parts)
            if end < start:
                raise ValueError("reversed segment range")
            ids.extend(range(start, end + 1))
        elif token.isdigit():
            ids.append(int(token))
        else:
            raise ValueError("malformed segment id")
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("marker IDs must be non-empty and unique")
    return ids


def parse_readable_markers(text: str) -> list[dict[str, Any]]:
    """Parse deterministic readable provenance markers without trusting prose."""

    markers: list[dict[str, Any]] = []
    for line in text.splitlines():
        if "segments:" not in line:
            continue
        match = _MARKER_RE.match(line)
        if match is None:
            raise ValueError(f"malformed readable marker: {line}")
        markers.append(
            {
                "ids": _parse_marker_ids(match.group("ids")),
                "start": match.group("start"),
                "end": match.group("end"),
            }
        )
    return markers


def _resolve_paths(
    metadata_path: str | Path,
    aligned_path: str | Path | None,
    reconciliation_result_path: str | Path | None,
    *,
    output_dir: str | Path | None,
    config_root: str | Path | None,
    canonical_path: str | Path | None,
    readable_path: str | Path | None,
    audit_path: str | Path | None,
    quality_gate_path: str | Path | None,
) -> tuple[Path, Path, Path, Path, Path, Path, Path, str | None, str | None]:
    # Convenience form: validate_workspace(WORKSPACE, VIDEO_ID, CONFIG_KEY).
    if (
        aligned_path is not None
        and reconciliation_result_path is not None
        and isinstance(aligned_path, str)
        and isinstance(reconciliation_result_path, str)
        and _ID_RE.fullmatch(aligned_path)
        and _KEY_RE.fullmatch(reconciliation_result_path)
    ):
        base = Path(metadata_path).expanduser().resolve()
        video = aligned_path
        key = reconciliation_result_path
        video_root = base / video
        root = video_root / key
        return (
            video_root / "metadata.json",
            root / "aligned.json",
            root / "reconciliation-result.json",
            root / "canonical.json",
            root / "readable.md",
            root / "audit.json",
            root / "quality-gate.json",
            video,
            key,
        )
    metadata = Path(metadata_path).expanduser().resolve()
    aligned = Path(aligned_path).expanduser().resolve() if aligned_path is not None else metadata.parent / "aligned.json"
    result = Path(reconciliation_result_path).expanduser().resolve() if reconciliation_result_path is not None else aligned.parent / "reconciliation-result.json"
    root = Path(config_root or output_dir or result.parent).expanduser().resolve()
    return (
        metadata,
        aligned,
        result,
        Path(canonical_path).expanduser().resolve() if canonical_path else root / "canonical.json",
        Path(readable_path).expanduser().resolve() if readable_path else root / "readable.md",
        Path(audit_path).expanduser().resolve() if audit_path else root / "audit.json",
        Path(quality_gate_path).expanduser().resolve() if quality_gate_path else root / "quality-gate.json",
        None,
        None,
    )


def _source_ids(row: Mapping[str, Any], side: str) -> list[int]:
    value = row.get(f"{side}_segment_ids", row.get(f"{side}_ids", []))
    return value if isinstance(value, list) and all(isinstance(item, int) and not isinstance(item, bool) for item in value) else []


def _source_payload_ids(row: Mapping[str, Any], side: str) -> list[int]:
    payloads = row.get(f"{side}_segments", [])
    if not isinstance(payloads, list):
        return []
    return [item.get("id") for item in payloads if isinstance(item, Mapping) and isinstance(item.get("id"), int)]


def _same_provenance(aligned_row: Mapping[str, Any], canonical_row: Mapping[str, Any], side: str) -> bool:
    aligned_payloads = aligned_row.get(f"{side}_segments", [])
    canonical_sources = canonical_row.get("sources", {})
    canonical_payloads = canonical_sources.get(side, []) if isinstance(canonical_sources, Mapping) else []
    if not isinstance(aligned_payloads, list) or not isinstance(canonical_payloads, list):
        return False
    def normalized(items: Sequence[Any]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, Mapping):
                return []
            output.append({key: item.get(key) for key in ("id", "start", "end", "text")})
        return output
    return normalized(aligned_payloads) == normalized(canonical_payloads)


def _claim_high_risk(claim: Mapping[str, Any]) -> bool:
    if bool(claim.get("high_risk")):
        return True
    candidates = list(claim.get("youtube_candidates", []) or []) + list(claim.get("whisper_candidates", []) or [])
    return any(
        isinstance(candidate, Mapping)
        and (candidate.get("risk") == "high" or candidate.get("kind") not in {None, "numeric"})
        for candidate in candidates
    )


def _evidence_ok(resolution: Mapping[str, Any], config_root: Path) -> bool:
    method = resolution.get("method")
    evidence = resolution.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        return False
    if method == "human_review":
        return isinstance(resolution.get("reviewer"), str) and bool(resolution["reviewer"].strip())
    if method != "independent_source":
        return False
    path = Path(evidence).expanduser()
    if not path.is_absolute():
        path = (config_root / path).resolve()
    if not path.is_file():
        return False
    return not any(token in path.name.casefold() for token in ("whisper", "asr", "aligned"))


def _resolution_key(value: Mapping[str, Any]) -> tuple[str, str, str, str | None]:
    return (
        str(value.get("numeric_claim_id", "")),
        str(value.get("method", "")),
        str(value.get("evidence", "")),
        value.get("reviewer") if isinstance(value.get("reviewer"), str) else None,
    )


def _approved_human_resolutions(
    metadata: Mapping[str, Any] | None,
    aligned: Mapping[str, Any] | None,
    config_root: Path,
) -> set[tuple[str, str, str, str | None]]:
    records: list[Any] = []
    for payload in (metadata, aligned):
        if not isinstance(payload, Mapping):
            continue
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
            elif isinstance(value, Mapping) and isinstance(value.get("risk_resolutions"), list):
                records.extend(value["risk_resolutions"])
    return {
        _resolution_key(record)
        for record in records
        if isinstance(record, Mapping) and record.get("method") == "human_review"
    }


def _validate_impl(
    metadata_file: Path,
    aligned_file: Path,
    result_file: Path,
    canonical_file: Path,
    readable_file: Path,
    audit_file: Path,
    quality_file: Path,
) -> dict[str, Any]:
    rules: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    metadata_value, metadata_error = _read(metadata_file)
    aligned_value, aligned_error = _read(aligned_file)
    result_value, result_error = _read(result_file)
    canonical_value, canonical_error = _read(canonical_file)
    readable_value, readable_error = (
        (readable_file.read_text(encoding="utf-8"), None)
        if readable_file.is_file()
        else (None, f"missing artifact: {readable_file}")
    )
    audit_value, audit_error = _read(audit_file)

    for label, failure in (
        ("metadata_present", metadata_error),
        ("aligned_present", aligned_error),
        ("reconciliation_present", result_error),
        ("canonical_present", canonical_error),
        ("readable_present", readable_error),
        ("audit_present", audit_error),
    ):
        _add_hard(rules, errors, label, failure is None, failure or "present")
    metadata, object_error = _object(metadata_value, "metadata") if metadata_error is None else (None, metadata_error)
    _add_hard(rules, errors, "metadata_object", object_error is None, object_error or "object")
    aligned, object_error = _object(aligned_value, "aligned") if aligned_error is None else (None, aligned_error)
    _add_hard(rules, errors, "aligned_object", object_error is None, object_error or "object")
    result, object_error = _object(result_value, "reconciliation") if result_error is None else (None, result_error)
    _add_hard(rules, errors, "reconciliation_object", object_error is None, object_error or "object")
    canonical, object_error = _object(canonical_value, "canonical") if canonical_error is None else (None, canonical_error)
    _add_hard(rules, errors, "canonical_object", object_error is None, object_error or "object")
    audit, object_error = _object(audit_value, "audit") if audit_error is None else (None, audit_error)
    _add_hard(rules, errors, "audit_object", object_error is None, object_error or "object")

    video_id = metadata.get("video_id") if metadata else None
    config_key = (result or {}).get("config_key") or (aligned or {}).get("config_key") or canonical_file.parent.name
    identity_ok = isinstance(video_id, str) and _ID_RE.fullmatch(video_id) is not None and isinstance(config_key, str) and _KEY_RE.fullmatch(config_key) is not None
    _add_hard(rules, errors, "artifact_identity", identity_ok, "metadata video_id/config_key must be valid")
    if metadata and aligned and result and canonical:
        identity_ok = all(
            payload.get("video_id") in (None, video_id)
            and payload.get("config_key") in (None, config_key)
            for payload in (aligned, result, canonical)
        )
        _add_hard(rules, errors, "video_config_match", identity_ok, "video_id/config_key mismatch")
    else:
        _add_hard(rules, errors, "video_config_match", False, "identity inputs unavailable")
    hash_checks_ok = True
    if isinstance(result, Mapping):
        input_hashes = result.get("input_hashes")
        if isinstance(input_hashes, Mapping):
            expected_metadata_hash = _hash(metadata_file)
            expected_aligned_hash = _hash(aligned_file)
            hash_checks_ok = (
                input_hashes.get("metadata") == expected_metadata_hash
                and input_hashes.get("aligned") == expected_aligned_hash
            )
        else:
            hash_checks_ok = False
    else:
        hash_checks_ok = False
    _add_hard(rules, errors, "reconciliation_input_hashes", hash_checks_ok, "reconciliation input hashes do not match immutable inputs")

    aligned_rows = aligned.get("segments") if aligned else None
    result_rows = result.get("decisions") if result else None
    canonical_rows = canonical.get("segments") if canonical else None
    aligned_rows = aligned_rows if isinstance(aligned_rows, list) else []
    result_rows = result_rows if isinstance(result_rows, list) else []
    canonical_rows = canonical_rows if isinstance(canonical_rows, list) else []
    aligned_ids = [row.get("id") for row in aligned_rows if isinstance(row, Mapping)]
    result_ids = [row.get("id") for row in result_rows if isinstance(row, Mapping)]
    canonical_ids = [row.get("id") for row in canonical_rows if isinstance(row, Mapping)]
    coverage_ok = (
        aligned_ids
        and len(aligned_ids) == len(set(aligned_ids))
        and set(aligned_ids) == set(result_ids) == set(canonical_ids)
        and len(result_ids) == len(set(result_ids))
        and len(canonical_ids) == len(set(canonical_ids))
    )
    _add_hard(rules, errors, "aligned_decision_canonical_coverage", bool(coverage_ok), "aligned, decision, and canonical IDs must match exactly once")

    canonical_by_id = {row.get("id"): row for row in canonical_rows if isinstance(row, Mapping)}
    previous_start: float | None = None
    previous_envelope_start: float | None = None
    residual_overlap = False
    range_ok = True
    serious_inversion = False
    source_coverage: dict[str, set[int]] = {"youtube": set(), "whisper": set()}
    duplicate_sources: list[str] = []
    provenance_ok = True
    low_agreement = False
    missing_youtube = False
    missing_whisper = False
    for row in aligned_rows:
        if not isinstance(row, Mapping):
            range_ok = False
            continue
        row_id = row.get("id")
        if not isinstance(row_id, int):
            range_ok = False
            continue
        start, end = row.get("start"), row.get("end")
        if not (_finite(start) and _finite(end) and float(end) > float(start)):
            range_ok = False
        if previous_start is not None and _finite(start):
            if float(start) < previous_start:
                residual_overlap = True
            if previous_envelope_start is not None and float(start) < previous_envelope_start - 1e-6:
                serious_inversion = True
        previous_start = float(start) if _finite(start) else previous_start
        source_starts = [
            float(payload.get("start"))
            for side in ("youtube", "whisper")
            for payload in (row.get(f"{side}_segments", []) or [])
            if isinstance(payload, Mapping) and _finite(payload.get("start"))
        ]
        source_ends = [
            float(payload.get("end"))
            for side in ("youtube", "whisper")
            for payload in (row.get(f"{side}_segments", []) or [])
            if isinstance(payload, Mapping) and _finite(payload.get("end"))
        ]
        if source_starts and source_ends:
            previous_envelope_start = min(source_starts)
        for side in ("youtube", "whisper"):
            ids = _source_ids(row, side)
            payload_ids = _source_payload_ids(row, side)
            if ids != payload_ids:
                provenance_ok = False
            for source_id in ids:
                key = f"{side}:{source_id}"
                if source_id in source_coverage[side]:
                    duplicate_sources.append(key)
                source_coverage[side].add(source_id)
            if not ids:
                if side == "youtube":
                    missing_youtube = True
                else:
                    missing_whisper = True
        agreement = row.get("agreement")
        if not _finite(agreement) or float(agreement) > 1:
            range_ok = False
        elif float(agreement) < 0.65:
            low_agreement = True
        canonical_row = canonical_by_id.get(row_id)
        if not isinstance(canonical_row, Mapping):
            provenance_ok = False
        else:
            provenance_ok = provenance_ok and _same_provenance(row, canonical_row, "youtube") and _same_provenance(row, canonical_row, "whisper")
    _add_hard(
        rules,
        errors,
        "whisper_evidence_present",
        bool(source_coverage["whisper"]),
        "local Whisper evidence is required and no Whisper source segment is covered",
    )
    _add_hard(rules, errors, "valid_ranges", range_ok, "all aligned/canonical ranges must be finite, non-negative, and end after start")

    canonical_range_ok = True
    previous_canonical_start: float | None = None
    for row in canonical_rows:
        if not isinstance(row, Mapping) or not (_finite(row.get("start")) and _finite(row.get("end")) and float(row["end"]) > float(row["start"])):
            canonical_range_ok = False
        if isinstance(row, Mapping) and _finite(row.get("start")):
            if previous_canonical_start is not None and float(row["start"]) < previous_canonical_start - 1e-6:
                serious_inversion = True
            previous_canonical_start = float(row["start"])
    canonical_source_seen: dict[str, set[int]] = {"youtube": set(), "whisper": set()}
    canonical_source_duplicates: list[str] = []
    for row in canonical_rows:
        if not isinstance(row, Mapping):
            continue
        sources = row.get("sources", {})
        if not isinstance(sources, Mapping):
            continue
        for side in ("youtube", "whisper"):
            payloads = sources.get(side, [])
            if not isinstance(payloads, list):
                continue
            for payload in payloads:
                if not isinstance(payload, Mapping) or not isinstance(payload.get("id"), int):
                    continue
                source_id = payload["id"]
                key = f"{side}:{source_id}"
                if source_id in canonical_source_seen[side]:
                    canonical_source_duplicates.append(key)
                canonical_source_seen[side].add(source_id)
    _add_hard(
        rules,
        errors,
        "canonical_source_id_coverage",
        not canonical_source_duplicates,
        "canonical source IDs map to multiple segments: " + ", ".join(canonical_source_duplicates),
    )
    _add_hard(rules, errors, "canonical_ranges", canonical_range_ok, "canonical ranges are invalid")
    _add_hard(rules, errors, "timeline_order", not serious_inversion, "segment order moves backward beyond the prior source envelope")
    _add_hard(rules, errors, "source_id_coverage", not duplicate_sources, "source IDs map to multiple aligned components: " + ", ".join(duplicate_sources))
    _add_hard(rules, errors, "immutable_provenance", provenance_ok, "canonical source IDs/text/timestamps differ from aligned provenance")

    try:
        if canonical is not None:
            CanonicalTranscript.model_validate(canonical)
        canonical_schema_ok = canonical is not None
    except Exception as exc:
        canonical_schema_ok = False
        errors.append(f"canonical_schema: {exc}")
    _add_hard(rules, errors, "canonical_schema", canonical_schema_ok, "canonical.json does not satisfy the strict schema")
    try:
        if result is not None:
            ReconciliationResult.model_validate(result)
        reconciliation_schema_ok = result is not None
    except Exception as exc:
        reconciliation_schema_ok = False
        errors.append(f"reconciliation_schema: {exc}")
    _add_hard(rules, errors, "reconciliation_schema", reconciliation_schema_ok, "reconciliation-result.json does not satisfy the strict schema")

    decision_by_id = {row.get("id"): row for row in result_rows if isinstance(row, Mapping)}
    numeric_claims: list[Mapping[str, Any]] = []
    unresolved_high_risk: list[str] = []
    low_risk_single_source = False
    all_numeric_inspected = True
    canonical_numeric_by_id = {
        str(claim.get("id")): claim
        for row in canonical_rows
        if isinstance(row, Mapping)
        for claim in (row.get("numeric_claims", []) or [])
        if isinstance(claim, Mapping) and claim.get("id") is not None
    }
    audit_numeric_by_id = {
        str(claim.get("id")): claim
        for claim in ((audit or {}).get("numeric_claims", []) if isinstance(audit, Mapping) else [])
        if isinstance(claim, Mapping) and claim.get("id") is not None
    }
    approved_human_resolutions = _approved_human_resolutions(metadata, aligned, canonical_file.parent)
    for row in aligned_rows:
        if not isinstance(row, Mapping):
            continue
        decision = decision_by_id.get(row.get("id"), {})
        resolutions = decision.get("risk_resolutions", []) if isinstance(decision, Mapping) else []
        resolution_by_claim = {
            str(item.get("numeric_claim_id")): item
            for item in resolutions
            if isinstance(item, Mapping) and item.get("numeric_claim_id") is not None
        }
        claims = row.get("numeric_claims", [])
        if not isinstance(claims, list):
            all_numeric_inspected = False
            continue
        for claim in claims:
            if not isinstance(claim, Mapping):
                all_numeric_inspected = False
                continue
            claim_id = str(claim.get("id"))
            canonical_claim = canonical_numeric_by_id.get(claim_id) or audit_numeric_by_id.get(claim_id)
            if not bool(claim.get("inspected")) and not (
                isinstance(canonical_claim, Mapping) and bool(canonical_claim.get("inspected"))
            ):
                all_numeric_inspected = False
            status = claim.get("status")
            high_risk = _claim_high_risk(claim)
            resolution = resolution_by_claim.get(claim_id)
            resolution_valid = isinstance(resolution, Mapping) and _evidence_ok(resolution, canonical_file.parent) and (
                resolution.get("method") != "human_review"
                or _resolution_key(resolution) in approved_human_resolutions
            )
            if status in {"conflict", "ambiguous", "single_source"}:
                if high_risk and not resolution_valid:
                    unresolved_high_risk.append(claim_id)
                elif not high_risk and status == "single_source":
                    low_risk_single_source = True
    _add_hard(rules, errors, "numeric_inspection", all_numeric_inspected, "every numeric claim must be explicitly inspected")
    _add_hard(rules, errors, "high_risk_numeric_resolution", not unresolved_high_risk, "unresolved high-risk numeric claims: " + ", ".join(unresolved_high_risk))

    marker_ids: list[int] = []
    marker_error: str | None = None
    if isinstance(readable_value, str):
        try:
            markers = parse_readable_markers(readable_value)
            marker_ids = [item for marker in markers for item in marker["ids"]]
        except ValueError as exc:
            markers = []
            marker_error = str(exc)
    else:
        markers = []
    readable_ok = marker_error is None and bool(markers) and marker_ids == canonical_ids and len(marker_ids) == len(set(marker_ids))
    _add_hard(rules, errors, "readable_traceability", readable_ok, marker_error or "readable markers must cover every canonical ID exactly once")

    audit_required = all(key in (audit or {}) for key in ("decisions", "corrections", "numeric_claims", "uncertainties", "coverage")) if audit is not None else False
    _add_hard(rules, errors, "audit_traceability", audit_required, "audit is missing required decisions/corrections/numeric/uncertainty/coverage sections")
    if audit_required:
        audit_decision_ids = [row.get("id") for row in audit.get("decisions", []) if isinstance(row, Mapping)]
        audit_readable_ids = (audit.get("coverage", {}) or {}).get("readable_ids", []) if isinstance(audit.get("coverage"), Mapping) else []
        _add_hard(rules, errors, "audit_decision_coverage", audit_decision_ids == canonical_ids, "audit decisions do not cover canonical IDs")
        _add_hard(rules, errors, "audit_readable_coverage", audit_readable_ids == marker_ids, "audit readable coverage differs from readable markers")
        audit_hashes = audit.get("input_hashes", {})
        audit_hash_ok = (
            isinstance(audit_hashes, Mapping)
            and audit_hashes.get("metadata") == _hash(metadata_file)
            and audit_hashes.get("aligned") == _hash(aligned_file)
            and audit_hashes.get("reconciliation") == _hash(result_file)
        )
        _add_hard(rules, errors, "audit_input_hashes", audit_hash_ok, "audit input hashes do not match immutable inputs")

    _add_warning(rules, warnings, "missing_captions", missing_youtube, "one or more aligned components have no caption evidence")
    _add_warning(rules, warnings, "missing_whisper", missing_whisper, "one or more aligned components have no Whisper evidence")
    _add_warning(rules, warnings, "low_agreement", low_agreement and not unresolved_high_risk, "agreement below 0.65 without unresolved high-risk numeric evidence")
    low_risk_uncertain = any(
        isinstance(row, Mapping) and row.get("status") == "uncertain" and not any(
            claim.get("high_risk") for claim in numeric_claims if isinstance(claim, Mapping) and claim.get("aligned_segment_id") == row.get("id")
        )
        for row in result_rows
    )
    _add_warning(rules, warnings, "low_risk_uncertainty", low_risk_uncertain, "semantic uncertainty remains without high-risk numeric evidence")
    _add_warning(rules, warnings, "low_risk_single_source", low_risk_single_source, "single-source low-risk numeric evidence remains")
    _add_warning(rules, warnings, "benign_overlap", residual_overlap and not serious_inversion, "adjacent canonical/source ranges overlap")

    if errors:
        state = NOT_READY
    elif warnings:
        state = READY_WITH_WARNINGS
    else:
        state = READY
    return {
        "state": state,
        "rules": rules,
        "warnings": warnings,
        "errors": errors,
        "marker_ids": marker_ids,
        "aligned_ids": aligned_ids,
        "canonical_ids": canonical_ids,
        "numeric_claim_count": len(numeric_claims),
        "hashes": {
            "reconciliation": _hash(result_file),
            "canonical": _hash(canonical_file),
            "readable": _hash(readable_file),
            "audit": _hash(audit_file),
        },
    }


def validate_workspace(
    metadata_path: str | Path,
    aligned_path: str | Path | None = None,
    reconciliation_result_path: str | Path | None = None,
    *,
    output_dir: str | Path | None = None,
    config_root: str | Path | None = None,
    canonical_path: str | Path | None = None,
    readable_path: str | Path | None = None,
    audit_path: str | Path | None = None,
    quality_gate_path: str | Path | None = None,
    **_: Any,
) -> dict[str, Any]:
    """Validate finalized artifacts and atomically publish the quality gate."""

    (
        metadata_file,
        aligned_file,
        result_file,
        canonical_file,
        readable_file,
        audit_file,
        quality_file,
        _video_id,
        _config_key,
    ) = _resolve_paths(
        metadata_path,
        aligned_path,
        reconciliation_result_path,
        output_dir=output_dir,
        config_root=config_root,
        canonical_path=canonical_path,
        readable_path=readable_path,
        audit_path=audit_path,
        quality_gate_path=quality_gate_path,
    )
    quality = _validate_impl(metadata_file, aligned_file, result_file, canonical_file, readable_file, audit_file, quality_file)
    existing_audit, audit_error = _read(audit_file)
    if isinstance(existing_audit, dict):
        updated_audit = dict(existing_audit)
        updated_audit["validation"] = {
            "state": quality["state"],
            "rules": quality["rules"],
            "warnings": quality["warnings"],
            "errors": quality["errors"],
            "marker_ids": quality["marker_ids"],
        }
        try:
            write_json_atomic(audit_file, updated_audit)
        except OSError as exc:
            quality["errors"].append(f"audit_write: {exc}")
            quality["state"] = NOT_READY
    quality["hashes"]["audit"] = _hash(audit_file)
    metadata_payload, _ = _read(metadata_file)
    result_payload, _ = _read(result_file)
    gate_video_id = _video_id or (metadata_payload.get("video_id") if isinstance(metadata_payload, Mapping) else None)
    gate_config_key = _config_key or (result_payload.get("config_key") if isinstance(result_payload, Mapping) else quality_file.parent.name)
    gate = {
        "schema_version": SCHEMA_VERSION,
        "video_id": gate_video_id,
        "config_key": gate_config_key,
        "reconciliation_sha256": quality["hashes"].get("reconciliation"),
        "canonical_sha256": quality["hashes"].get("canonical"),
        "readable_sha256": quality["hashes"].get("readable"),
        "audit_sha256": quality["hashes"].get("audit"),
        "state": quality["state"],
        "rules": quality["rules"],
        "warnings": quality["warnings"],
        "errors": quality["errors"],
    }
    try:
        write_json_atomic(quality_file, gate)
    except OSError as exc:
        quality["errors"].append(f"quality_gate_write: {exc}")
        quality["state"] = NOT_READY
        gate["state"] = NOT_READY
        gate["errors"] = quality["errors"]
    return {
        **quality,
        "quality_gate_path": quality_file,
        "audit_path": audit_file,
    }


validate = validate_workspace
run_validation = validate_workspace

__all__ = [
    "NOT_READY",
    "READY",
    "READY_WITH_WARNINGS",
    "ValidationError",
    "parse_readable_markers",
    "validate",
    "validate_workspace",
    "run_validation",
]
