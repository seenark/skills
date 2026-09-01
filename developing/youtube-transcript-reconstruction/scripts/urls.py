"""Strict YouTube URL normalization helpers.

The ingestion pipeline keeps one canonical representation of a video URL: its
11-character YouTube video id.  This module deliberately does not accept
playlist URLs without a video, host aliases other than the small set supported
by the pipeline, or non-HTTPS URLs.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from urllib.parse import parse_qs, urlsplit


_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_WATCH_PATH = "/watch"
_SHORTS_PREFIX = "/shorts/"
_SUPPORTED_WATCH_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
})


class URLNormalizationError(ValueError):
    """Raised when a value is not an accepted YouTube video URL or id."""


# These names make the error discoverable without forcing callers to depend on
# an implementation-specific spelling.
InvalidYouTubeURLError = URLNormalizationError
YouTubeURLNormalizationError = URLNormalizationError


def _checked_video_id(value: object, *, source: str = "video id") -> str:
    if not isinstance(value, str) or _VIDEO_ID_RE.fullmatch(value) is None:
        raise URLNormalizationError(
            f"Invalid YouTube {source}; expected exactly 11 characters "
            "matching [A-Za-z0-9_-]."
        )
    return value


def _query_video_id(query: str) -> str:
    """Extract the sole ``v`` parameter from a watch query.

    Other query parameters (including playlist and timestamp parameters) are
    intentionally ignored.  Repeated ``v`` values are rejected rather than
    selecting one arbitrarily, since that would make provenance ambiguous.
    """

    try:
        params: Mapping[str, list[str]] = parse_qs(
            query,
            keep_blank_values=True,
            strict_parsing=False,
        )
    except ValueError as exc:  # defensive: malformed percent escapes, etc.
        raise URLNormalizationError("Malformed YouTube query string.") from exc

    values = params.get("v", [])
    if len(values) != 1:
        if not values:
            raise URLNormalizationError(
                "YouTube watch URL is missing its video id (v=...)."
            )
        raise URLNormalizationError(
            "YouTube watch URL contains more than one video id (v=...)."
        )
    return _checked_video_id(values[0])


def _path_parts(path: str) -> list[str]:
    """Split a URL path while allowing one conventional trailing slash."""

    if not path.startswith("/"):
        return []
    # Empty path components from a doubled slash are not meaningful YouTube
    # routes, so retain them and reject them below instead of silently
    # normalizing an unsupported path.
    stripped = path[1:]
    if stripped.endswith("/"):
        stripped = stripped[:-1]
    return stripped.split("/") if stripped else []


def normalize_youtube_url(value: str) -> str:
    """Return the YouTube video id represented by ``value``.

    Accepted inputs are a bare 11-character id, HTTPS ``watch`` URLs on
    ``youtube.com``/``www.youtube.com``/``m.youtube.com``, HTTPS ``shorts``
    URLs on those hosts, and HTTPS ``youtu.be/<id>`` links.  Query parameters
    and fragments are ignored after extracting ``v`` where necessary, so
    timestamps never enter the canonical provenance value.

    ``URLNormalizationError`` (a ``ValueError`` subclass) is raised for every
    unsupported or ambiguous input.
    """

    if not isinstance(value, str):
        raise URLNormalizationError("YouTube URL or video id must be a string.")

    candidate = value.strip()
    if _VIDEO_ID_RE.fullmatch(candidate) is not None:
        return candidate
    if not candidate:
        raise URLNormalizationError("YouTube URL or video id is empty.")

    try:
        parsed = urlsplit(candidate)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise URLNormalizationError("Malformed YouTube URL.") from exc

    if parsed.scheme.lower() != "https":
        raise URLNormalizationError("YouTube URLs must use HTTPS.")
    if not parsed.netloc or host is None:
        raise URLNormalizationError("YouTube URL must include a supported host.")
    if parsed.username is not None or parsed.password is not None:
        raise URLNormalizationError("YouTube URLs must not include user info.")
    # Explicit ports are not part of the supported public host forms.  This
    # also avoids accepting a look-alike endpoint that happens to use a known
    # hostname with an arbitrary port.
    if port is not None:
        raise URLNormalizationError("YouTube URLs must not include a port.")

    host = host.lower().rstrip(".")
    path = parsed.path

    if host in _SUPPORTED_WATCH_HOSTS:
        if path == _WATCH_PATH:
            return _query_video_id(parsed.query)

        # The Shorts route has exactly one id component.  A single trailing
        # slash is conventional and harmless; doubled or nested components
        # remain unsupported.
        if path.startswith(_SHORTS_PREFIX):
            parts = _path_parts(path)
            if len(parts) == 2 and parts[0] == "shorts":
                return _checked_video_id(parts[1], source="shorts video id")

        raise URLNormalizationError(
            f"Unsupported YouTube path {path!r}; expected /watch or /shorts/<id>."
        )

    if host == "youtu.be":
        parts = _path_parts(path)
        if len(parts) == 1:
            return _checked_video_id(parts[0], source="short-link video id")
        raise URLNormalizationError(
            f"Unsupported youtu.be path {path!r}; expected /<id>."
        )

    raise URLNormalizationError(f"Unsupported YouTube host {host!r}.")


def canonical_youtube_url(video_id: str) -> str:
    """Build the canonical HTTPS watch URL for a validated video id."""

    checked = _checked_video_id(video_id)
    return f"https://www.youtube.com/watch?v={checked}"


__all__ = [
    "InvalidYouTubeURLError",
    "URLNormalizationError",
    "YouTubeURLNormalizationError",
    "canonical_youtube_url",
    "normalize_youtube_url",
]
