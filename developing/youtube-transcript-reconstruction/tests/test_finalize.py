from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.align import align
from scripts.finalize import FinalizationError, finalize
from scripts.models import CanonicalTranscript, write_json_atomic
from scripts.reconcile_bundle import create_bundle


FIXTURES = Path(__file__).parent / "fixtures"
VIDEO_ID = "dBHOEIqqijU"
CONFIG_KEY = "0000000000000000"


def build_inputs(tmp_path: Path) -> tuple[Path, Path, Path, dict]:
    metadata_path = tmp_path / "video" / "metadata.json"
    aligned_path = tmp_path / "video" / CONFIG_KEY / "aligned.json"
    result_path = tmp_path / "video" / CONFIG_KEY / "reconciliation-result.json"
    metadata_path.parent.mkdir(parents=True)
    metadata_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "video_id": VIDEO_ID,
                "canonical_url": f"https://www.youtube.com/watch?v={VIDEO_ID}",
                "requested_language": "th",
                "warnings": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    align(
        FIXTURES / "captions-noisy.th.vtt",
        FIXTURES / "whisper-noisy.json",
        aligned_path,
        video_id=VIDEO_ID,
        config_key=CONFIG_KEY,
    )
    bundle = create_bundle(metadata_path, aligned_path, result_path.parent / "reconciliation-prompt.md")
    aligned = json.loads(aligned_path.read_text(encoding="utf-8"))
    decisions = [
        {
            "id": item["id"],
            "text": item["whisper"] or item["youtube"],
            "status": "exact",
            "confidence": "high",
            "corrections": [],
            "candidates": [],
            "flags": [],
            "readable_group": item["id"],
        }
        for item in aligned["segments"]
    ]
    write_json_atomic(
        result_path,
        {
            "schema_version": "1.0",
            "video_id": VIDEO_ID,
            "config_key": CONFIG_KEY,
            "input_hashes": bundle["input_hashes"],
            "decisions": decisions,
        },
    )
    return metadata_path, aligned_path, result_path, aligned


def test_valid_reconciliation_renders_reproducible_artifacts(tmp_path: Path) -> None:
    metadata, aligned, result, aligned_payload = build_inputs(tmp_path)
    output_dir = result.parent
    first = finalize(metadata, aligned, result, output_dir)
    first_bytes = {name: path.read_bytes() for name, path in first.items()}
    second = finalize(metadata, aligned, result, output_dir)
    assert first_bytes == {name: path.read_bytes() for name, path in second.items()}
    canonical = CanonicalTranscript.model_validate_json(first["canonical_path"].read_text(encoding="utf-8"))
    assert [segment.id for segment in canonical.segments] == [item["id"] for item in aligned_payload["segments"]]
    assert canonical.segments[0].sources.youtube[0].start == 0
    readable = first["readable_path"].read_text(encoding="utf-8")
    assert "<!-- segments:" in readable
    assert "สวัสดี" in readable


def test_missing_decision_fails_before_outputs(tmp_path: Path) -> None:
    metadata, aligned, result, _ = build_inputs(tmp_path)
    payload = json.loads(result.read_text(encoding="utf-8"))
    payload["decisions"] = payload["decisions"][:-1]
    result.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(FinalizationError):
        finalize(metadata, aligned, result, result.parent)
    assert not (result.parent / "canonical.json").exists()


def test_invented_correction_fails_before_outputs(tmp_path: Path) -> None:
    metadata, aligned, result, _ = build_inputs(tmp_path)
    payload = json.loads(result.read_text(encoding="utf-8"))
    payload["decisions"][0]["status"] = "corrected"
    payload["decisions"][0]["text"] = "new"
    payload["decisions"][0]["corrections"] = [
        {"from": "not spoken", "to": "new", "type": "entity", "source": "independent.txt"}
    ]
    result.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(FinalizationError):
        finalize(metadata, aligned, result, result.parent)
