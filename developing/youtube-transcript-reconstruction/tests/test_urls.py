from __future__ import annotations

import pytest

from scripts.urls import URLNormalizationError, canonical_youtube_url, normalize_youtube_url


VIDEO_ID = "dBHOEIqqijU"


@pytest.mark.parametrize(
    "value",
    [
        f"https://youtube.com/watch?v={VIDEO_ID}",
        f"https://www.youtube.com/watch?v={VIDEO_ID}&t=163s&list=PL1",
        f"https://m.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtu.be/{VIDEO_ID}?si=ignored&t=163",
        f"https://youtube.com/shorts/{VIDEO_ID}?feature=share",
        VIDEO_ID,
    ],
)
def test_supported_inputs_normalize_to_id(value: str) -> None:
    assert normalize_youtube_url(value) == VIDEO_ID


def test_timestamp_is_not_provenance() -> None:
    assert normalize_youtube_url(
        f"https://www.youtube.com/watch?v={VIDEO_ID}&t=163s"
    ) == VIDEO_ID
    assert canonical_youtube_url(VIDEO_ID) == f"https://www.youtube.com/watch?v={VIDEO_ID}"


@pytest.mark.parametrize(
    "value",
    [
        f"http://youtube.com/watch?v={VIDEO_ID}",
        f"https://example.com/watch?v={VIDEO_ID}",
        "https://youtube.com/watch?list=PL1",
        "https://youtube.com/watch?v=short",
        "https://youtube.com/playlist?list=PL1",
        "https://youtu.be/not-an-id",
        "",
    ],
)
def test_invalid_inputs_fail_closed(value: str) -> None:
    with pytest.raises(URLNormalizationError):
        normalize_youtube_url(value)
