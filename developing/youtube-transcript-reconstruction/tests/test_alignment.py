from __future__ import annotations

from scripts.align import align_segments, estimate_offset


def segment(id: int, start: float, end: float, text: str) -> dict[str, object]:
    return {"id": id, "start": start, "end": end, "text": text}


def test_exact_overlap_and_source_coverage() -> None:
    captions = [segment(10, 0, 2, "hello world")]
    whisper = [segment(20, 0.1, 1.9, "hello world")]
    result = align_segments(captions, whisper)
    assert len(result.segments) == 1
    aligned = result.segments[0]
    assert aligned.youtube_segment_ids == [10]
    assert aligned.whisper_segment_ids == [20]
    assert aligned.start == 0
    assert aligned.end == 2
    assert aligned.agreement == 1


def test_one_to_many_many_to_one_and_orphans() -> None:
    captions = [
        segment(0, 0, 4, "one two three"),
        segment(1, 10, 11, "caption only"),
    ]
    whisper = [
        segment(0, 0, 2, "one"),
        segment(1, 2, 4, "two three"),
        segment(2, 20, 21, "whisper only"),
    ]
    result = align_segments(captions, whisper)
    assert any(s.youtube_segment_ids == [0] and s.whisper_segment_ids == [0, 1] for s in result.segments)
    assert any(s.youtube_segment_ids == [1] and not s.whisper_segment_ids for s in result.segments)
    assert any(not s.youtube_segment_ids and s.whisper_segment_ids == [2] for s in result.segments)
    assert {i for s in result.segments for i in s.youtube_segment_ids} == {0, 1}
    assert {i for s in result.segments for i in s.whisper_segment_ids} == {0, 1, 2}


def test_offset_requires_three_anchors_and_uses_whisper_minus_caption() -> None:
    words = ["alpha", "bravo", "charlie"]
    captions = [segment(i, i * 3, i * 3 + 1, words[i]) for i in range(3)]
    whisper = [segment(i, i * 3 + 0.5, i * 3 + 1.5, words[i]) for i in range(3)]
    assert estimate_offset(captions, whisper) == 0.5
    assert estimate_offset(captions[:2], whisper[:2]) == 0


def test_disagreement_and_named_entity_flags() -> None:
    result = align_segments(
        [segment(0, 0, 2, "Puma Alpha")],
        [segment(0, 0, 2, "เสียงต่างกัน")],
    )
    flags = result.segments[0].flags
    assert "transcript_disagreement" in flags
    assert "possible_named_entity" in flags
