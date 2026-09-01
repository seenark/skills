from __future__ import annotations

from pathlib import Path

from scripts.captions import parse_caption_file, parse_vtt


FIXTURE = Path(__file__).parent / "fixtures" / "captions-noisy.th.vtt"


def test_vtt_preserves_raw_bytes_and_normalizes_markup() -> None:
    raw = FIXTURE.read_bytes()
    result = parse_caption_file(FIXTURE)
    assert result.raw_bytes == raw
    assert result.segments[0].text == "สวัสดี รองเท้า Puma"
    assert result.segments[0].start == 0
    assert result.segments[0].end == 2


def test_adjacent_rolling_overlap_is_removed_but_exact_repeat_survives() -> None:
    value = """WEBVTT

00:00:00.000 --> 00:00:03.000
alpha beta

00:00:02.000 --> 00:00:05.000
alpha beta gamma

00:00:05.000 --> 00:00:07.000
gamma gamma
"""
    result = parse_vtt(value)
    assert [segment.text for segment in result.segments] == [
        "alpha beta",
        "gamma",
        "gamma gamma",
    ]


def test_empty_or_malformed_vtt_falls_back_to_whisper_only() -> None:
    for value in (b"", b"not vtt", "WEBVTT\n\n"):
        result = parse_vtt(value)
        assert result.whisper_only
        assert result.warnings
        assert result.segments == ()
