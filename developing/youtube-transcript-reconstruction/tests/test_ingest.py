from __future__ import annotations

from pathlib import Path

from scripts.ingest import inspect_caption_tracks, probe_audio


def test_caption_track_precedence_prefers_manual_exact() -> None:
    result = inspect_caption_tracks(
        {
            "th-TH": [{"ext": "vtt", "url": "manual-base"}],
            "th": [{"ext": "vtt", "url": "manual-exact"}],
        },
        {"th": [{"ext": "vtt", "url": "auto-exact"}]},
        "th",
    )
    assert result["selected"]["url"] == "manual-exact"
    assert result["rationale"]["selected_class"] == "manual_exact"
    assert len(result["available_tracks"]) == 3


def test_non_vtt_tracks_are_inventory_only() -> None:
    result = inspect_caption_tracks({"th": [{"ext": "srv3", "url": "xml"}]}, {}, "th")
    assert result["selected"] is None
    assert result["available_tracks"][0]["is_vtt"] is False


def test_probe_failure_is_structured_and_nonthrowing(tmp_path: Path) -> None:
    path = tmp_path / "audio.m4a"
    path.write_bytes(b"not media")
    result = probe_audio(path, ffprobe="definitely-not-installed")
    assert result["decodable"] is False
    assert result["error"]
