from __future__ import annotations

import json
from pathlib import Path

from scripts.finalize import finalize
from scripts.models import write_json_atomic
from scripts.reconcile_bundle import create_bundle
from scripts.validate import NOT_READY, READY, READY_WITH_WARNINGS, validate_workspace

VIDEO_ID = "dBHOEIqqijU"
CONFIG_KEY = "0000000000000000"


def make_workspace(tmp_path: Path, *, whisper_only: bool = False, high_risk: bool = False, resolution: bool = False):
    video_root = tmp_path / VIDEO_ID
    config_root = video_root / CONFIG_KEY
    video_root.mkdir(parents=True)
    metadata = video_root / "metadata.json"
    metadata_value = {
        "schema_version": "1.0",
        "video_id": VIDEO_ID,
        "canonical_url": f"https://www.youtube.com/watch?v={VIDEO_ID}",
        "requested_language": "th",
        "warnings": ["captions_unavailable"] if whisper_only else [],
    }
    if resolution:
        metadata_value["approved_risk_resolutions"] = [{
            "numeric_claim_id": "1:numeric:0",
            "method": "human_review",
            "evidence": "Reviewer explicitly chose 280 mm",
            "reviewer": "reviewer@example.test",
        }]
    metadata.write_text(json.dumps(metadata_value), encoding="utf-8")
    whisper_source = {"id": 0, "start": 0, "end": 1, "text": "hello"}
    youtube_source = {"id": 0, "start": 0, "end": 1, "text": "hello"}
    claim = {
        "id": "1:numeric:0",
        "aligned_segment_id": 1,
        "youtube_excerpt": "" if whisper_only else "foot 280 mm",
        "whisper_excerpt": "foot 280 mm" if whisper_only else "foot 280 mm",
        "youtube_candidates": [] if whisper_only else [{"raw": "280 mm", "value": 280, "unit": "mm", "kind": "shoe_length", "source": "youtube", "risk": "high"}],
        "whisper_candidates": [{"raw": "280 mm", "value": 280, "unit": "mm", "kind": "shoe_length", "source": "whisper", "risk": "high"}],
        "status": "single_source" if whisper_only else "agree",
        "high_risk": high_risk,
    } if high_risk or not whisper_only else None
    row = {
        "id": 1,
        "start": 0,
        "end": 1,
        "youtube_segment_ids": [] if whisper_only else [0],
        "whisper_segment_ids": [0],
        "youtube_texts": [] if whisper_only else ["hello"],
        "whisper_texts": ["hello"],
        "youtube": "" if whisper_only else "hello",
        "whisper": "hello",
        "agreement": 0 if whisper_only else 1,
        "flags": ["missing_youtube"] if whisper_only else [],
        "numeric_claims": [claim] if claim else [],
        "youtube_segments": [] if whisper_only else [youtube_source],
        "whisper_segments": [whisper_source],
    }
    aligned = config_root / "aligned.json"
    write_json_atomic(aligned, {"schema_version": "1.0", "video_id": VIDEO_ID, "config_key": CONFIG_KEY, "algorithm_version": "alignment-v1", "source_mode": "whisper_only" if whisper_only else "both", "segments": [row], "warnings": []})
    bundle = create_bundle(metadata, aligned, config_root / "reconciliation-prompt.md")
    decision = {"id": 1, "text": "hello" if not high_risk else "[unclear]", "status": "exact" if not high_risk else "uncertain", "confidence": "high", "corrections": [], "candidates": [] if not high_risk else ["280 mm"], "flags": [], "readable_group": 0}
    if resolution:
        decision["risk_resolutions"] = [{"numeric_claim_id": "1:numeric:0", "method": "human_review", "evidence": "Reviewer explicitly chose 280 mm", "reviewer": "reviewer@example.test"}]
    result = config_root / "reconciliation-result.json"
    write_json_atomic(result, {"schema_version": "1.0", "video_id": VIDEO_ID, "config_key": CONFIG_KEY, "input_hashes": bundle["input_hashes"], "decisions": [decision]})
    finalize(metadata, aligned, result, config_root)
    return metadata, aligned, result, config_root


def test_complete_two_source_transcript_is_ready(tmp_path: Path) -> None:
    metadata, aligned, result, root = make_workspace(tmp_path)
    quality = validate_workspace(metadata, aligned, result, config_root=root)
    assert quality["state"] == READY


def test_whisper_only_without_high_risk_claim_warns(tmp_path: Path) -> None:
    metadata, aligned, result, root = make_workspace(tmp_path, whisper_only=True)
    quality = validate_workspace(metadata, aligned, result, config_root=root)
    assert quality["state"] == READY_WITH_WARNINGS



def test_unapproved_human_resolution_fails_finalization(tmp_path: Path) -> None:
    metadata, aligned, result, root = make_workspace(tmp_path, whisper_only=True, high_risk=True, resolution=True)
    payload = json.loads(metadata.read_text(encoding="utf-8"))
    payload.pop("approved_risk_resolutions", None)
    metadata.write_text(json.dumps(payload), encoding="utf-8")
    hashes = create_bundle(metadata, aligned, root / "reconciliation-prompt.md")["input_hashes"]
    result_payload = json.loads(result.read_text(encoding="utf-8"))
    result_payload["input_hashes"] = hashes
    result.write_text(json.dumps(result_payload), encoding="utf-8")
    from scripts.finalize import FinalizationError, finalize
    try:
        finalize(metadata, aligned, result, root)
    except FinalizationError as exc:
        assert "unapproved human risk resolution" in str(exc)
    else:
        raise AssertionError("unapproved human resolution unexpectedly finalized")

def test_whisper_only_high_risk_claim_blocks_readiness(tmp_path: Path) -> None:
    metadata, aligned, result, root = make_workspace(tmp_path, whisper_only=True, high_risk=True)
    quality = validate_workspace(metadata, aligned, result, config_root=root)
    assert quality["state"] == NOT_READY
    assert any("high_risk_numeric_resolution" in error for error in quality["errors"])


def test_explicit_human_resolution_clears_high_risk_block(tmp_path: Path) -> None:
    metadata, aligned, result, root = make_workspace(tmp_path, whisper_only=True, high_risk=True, resolution=True)
    quality = validate_workspace(metadata, aligned, result, config_root=root)
    assert quality["state"] == READY_WITH_WARNINGS
