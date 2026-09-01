"""Caption parsing and conservative rolling-caption cleanup.

``webvtt-py`` is used for the format parser.  The original bytes are kept on
:class:`CaptionParseResult` and are never rewritten; only the parsed text on
individual segments is normalized for downstream alignment.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import unescape
import io
import math
from pathlib import Path
import re
import unicodedata
from typing import Any, Iterator, Sequence


# WebVTT permits either MM:SS.mmm or HH:MM:SS.mmm timestamps.  Keep this
# stricter than webvtt-py's permissive timing regex so malformed source does
# not become apparently valid provenance.
_TIMESTAMP_RE = re.compile(
    r"(?:(?P<hours>\d+):)?(?P<minutes>\d{2}):"
    r"(?P<seconds>\d{2})\.(?P<millis>\d{3})\Z"
)
_TIMING_RE = re.compile(
    r"^\s*(?P<start>(?:(?:\d+):)?\d{2}:\d{2}\.\d{3})\s*-->"
    r"\s*(?P<end>(?:(?:\d+):)?\d{2}:\d{2}\.\d{3})"
    r"(?:\s+.*)?\Z"
)
# Caption text tags include VTT cue tags (<c.foo>, <v Speaker>, timestamps,
# ruby tags, and standard HTML-like tags).  They are markup only in the parsed
# representation; raw_text and raw_bytes retain them.
_MARKUP_RE = re.compile(r"<[^>\r\n]*>")
_TOKEN_RE = re.compile(r"\S+")


class CaptionParserUnavailableError(RuntimeError):
    """Raised when the required ``webvtt-py`` dependency cannot be imported."""


class CaptionFileError(OSError):
    """Raised when a caption file cannot be read from disk."""


@dataclass(frozen=True, slots=True)
class CaptionWarning:
    """A structured non-fatal caption parsing warning."""

    code: str
    message: str
    severity: str = "warning"

    @property
    def kind(self) -> str:
        """Alias useful to callers that call warning categories ``kind``."""

        return self.code

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "message": self.message,
            "severity": self.severity,
        }

    to_dict = as_dict


@dataclass(frozen=True, slots=True)
class CaptionSegment:
    """One parsed caption cue with immutable source and normalized text.

    ``text`` is the normalized, conservatively de-duplicated representation
    consumed by alignment.  ``raw_text`` and the two timestamp strings are the
    parsed cue provenance, while ``start``/``end`` are convenient float
    seconds.  ``normalized_text`` stores the value immediately before rolling
    cleanup so audit/debug consumers can distinguish normalization from
    de-duplication.
    """

    id: int
    start: float
    end: float
    text: str
    raw_text: str
    start_timestamp: str
    end_timestamp: str
    identifier: str | None = None
    normalized_text: str = ""
    deduplicated: bool = False

    @property
    def source_text(self) -> str:
        return self.raw_text

    @property
    def raw_start(self) -> str:
        return self.start_timestamp

    @property
    def raw_end(self) -> str:
        return self.end_timestamp

    @property
    def start_time(self) -> float:
        return self.start

    @property
    def end_time(self) -> float:
        return self.end

    @property
    def cue_id(self) -> int:
        return self.id

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly representation without raw VTT bytes."""

        return {
            "id": self.id,
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "raw_text": self.raw_text,
            "start_timestamp": self.start_timestamp,
            "end_timestamp": self.end_timestamp,
            "identifier": self.identifier,
            "normalized_text": self.normalized_text,
            "deduplicated": self.deduplicated,
        }

    to_dict = as_dict


@dataclass(frozen=True, slots=True)
class CaptionParseResult:
    """Structured result of parsing one VTT byte sequence.

    Empty or malformed input intentionally returns an empty segment list and
    ``whisper_only=True`` rather than raising: local Whisper remains the
    independent fallback evidence source.  File I/O and a missing parser
    dependency are different operational failures and still raise their
    dedicated exceptions.
    """

    raw_bytes: bytes
    segments: tuple[CaptionSegment, ...] = ()
    warnings: tuple[CaptionWarning, ...] = ()
    whisper_only: bool = False
    malformed: bool = False
    source_path: str | None = None

    @property
    def raw_vtt(self) -> bytes:
        """The exact bytes supplied to the parser."""

        return self.raw_bytes

    @property
    def raw_vtt_bytes(self) -> bytes:
        return self.raw_bytes

    @property
    def raw_text(self) -> str:
        """Decode the original bytes for convenience without changing bytes."""

        return self.raw_bytes.decode("utf-8", errors="replace")

    @property
    def cues(self) -> tuple[CaptionSegment, ...]:
        return self.segments

    @property
    def caption_segments(self) -> tuple[CaptionSegment, ...]:
        return self.segments

    @property
    def source_segments(self) -> tuple[CaptionSegment, ...]:
        return self.segments

    @property
    def mode(self) -> str:
        return "whisper_only" if self.whisper_only else "captions"

    @property
    def usable(self) -> bool:
        return bool(self.segments) and not self.whisper_only

    @property
    def is_empty(self) -> bool:
        return not self.segments

    @property
    def warning_codes(self) -> tuple[str, ...]:
        return tuple(item.code for item in self.warnings)

    @property
    def warning(self) -> CaptionWarning | None:
        return self.warnings[0] if self.warnings else None

    def __iter__(self) -> Iterator[CaptionSegment]:
        return iter(self.segments)

    def __len__(self) -> int:
        return len(self.segments)

    def as_dict(self) -> dict[str, Any]:
        return {
            "segments": [segment.as_dict() for segment in self.segments],
            "warnings": [warning.as_dict() for warning in self.warnings],
            "whisper_only": self.whisper_only,
            "malformed": self.malformed,
            "source_path": self.source_path,
        }

    to_dict = as_dict


@dataclass(frozen=True, slots=True)
class _RawCue:
    start: str
    end: str
    text: str
    identifier: str | None


def _warning(code: str, message: str) -> CaptionWarning:
    return CaptionWarning(code=code, message=message)


def _fallback(
    raw_bytes: bytes,
    warning: CaptionWarning,
    *,
    malformed: bool = False,
    source_path: str | None = None,
) -> CaptionParseResult:
    return CaptionParseResult(
        raw_bytes=raw_bytes,
        warnings=(warning,),
        whisper_only=True,
        malformed=malformed,
        source_path=source_path,
    )


def _load_webvtt() -> Any:
    try:
        import webvtt  # type: ignore[import-not-found]
    except ImportError as exc:
        raise CaptionParserUnavailableError(
            "webvtt-py is required to parse WebVTT captions."
        ) from exc
    return webvtt


def _timestamp_seconds(value: str) -> float:
    match = _TIMESTAMP_RE.fullmatch(value)
    if match is None:
        raise ValueError(f"Invalid WebVTT timestamp: {value!r}")

    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    millis = int(match.group("millis"))
    if minutes > 59 or seconds > 59:
        raise ValueError(f"Invalid WebVTT timestamp: {value!r}")
    result = (hours * 3600) + (minutes * 60) + seconds + (millis / 1000)
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Invalid WebVTT timestamp: {value!r}")
    return result


def _normalize_text(value: str) -> str:
    """Normalize parsed cue text in the specified, stable order."""

    without_markup = _MARKUP_RE.sub("", value)
    unescaped = unescape(without_markup)
    nfkc = unicodedata.normalize("NFKC", unescaped)
    return re.sub(r"\s+", " ", nfkc).strip()


def normalize_caption_text(value: str) -> str:
    """Public alias for the parsed-text normalization operation."""

    if not isinstance(value, str):
        raise TypeError("Caption text must be a string.")
    return _normalize_text(value)


def _raw_cues(value: str) -> list[_RawCue]:
    """Extract cue payloads from decoded source for lexical provenance.

    This is not a second parser: WebVTT syntax validity still comes from
    webvtt-py.  The small block scan only retains original timing spellings and
    cue payload lines, which webvtt-py intentionally canonicalizes.
    """

    lines = value.splitlines()
    if lines and lines[0].startswith("\ufeff"):
        lines[0] = lines[0][1:]

    records: list[_RawCue] = []
    index = 1  # The first line is the WEBVTT header.
    while index < len(lines):
        while index < len(lines) and not lines[index].strip():
            index += 1
        if index >= len(lines):
            break

        block: list[str] = []
        while index < len(lines) and lines[index].strip():
            block.append(lines[index])
            index += 1
        if not block:
            continue

        # NOTE, STYLE, and REGION blocks are not caption cues.
        if block[0].startswith(("NOTE", "STYLE", "REGION")):
            continue

        timing_index = 0
        timing = _TIMING_RE.fullmatch(block[0])
        if timing is None and len(block) >= 2:
            timing_index = 1
            timing = _TIMING_RE.fullmatch(block[1])
        if timing is None:
            continue

        identifier = block[0] if timing_index == 1 else None
        records.append(
            _RawCue(
                start=timing.group("start"),
                end=timing.group("end"),
                text="\n".join(block[timing_index + 1 :]),
                identifier=identifier,
            )
        )
    return records


def _raw_record_for(
    caption: Any,
    index: int,
    records: Sequence[_RawCue],
    used: set[int],
) -> _RawCue | None:
    """Match parser output to a lexical raw cue, tolerating ignored blocks."""

    parser_identifier = getattr(caption, "identifier", None)
    parser_start = getattr(caption, "start", "")
    parser_end = getattr(caption, "end", "")

    def matches(record: _RawCue) -> bool:
        if record.identifier != parser_identifier:
            return False
        try:
            return (
                math.isclose(
                    _timestamp_seconds(record.start),
                    _timestamp_seconds(parser_start),
                    abs_tol=0.001,
                )
                and math.isclose(
                    _timestamp_seconds(record.end),
                    _timestamp_seconds(parser_end),
                    abs_tol=0.001,
                )
            )
        except (TypeError, ValueError):
            return False

    if index < len(records) and index not in used and matches(records[index]):
        used.add(index)
        return records[index]
    for record_index, record in enumerate(records):
        if record_index not in used and matches(record):
            used.add(record_index)
            return record
    return None


def _token_key(value: str) -> str:
    """Return a comparison key while preserving source text for output."""

    key = unicodedata.normalize("NFKC", value).casefold()
    # Punctuation at token edges commonly differs between rolling cues (for
    # example ``world,`` then ``world``).  Do not discard punctuation inside a
    # token, where doing so could make two distinct model/version values match.
    while key and unicodedata.category(key[0]).startswith("P"):
        key = key[1:]
    while key and unicodedata.category(key[-1]).startswith("P"):
        key = key[:-1]
    return key


def _token_spans(value: str) -> list[tuple[int, int, str]]:
    return [
        (match.start(), match.end(), _token_key(match.group(0)))
        for match in _TOKEN_RE.finditer(value)
    ]


def _overlap_allowed(
    overlap_count: int,
    overlap_key_length: int,
    previous_key_length: int,
    current_key_length: int,
) -> bool:
    """Require a multi-token overlap to avoid deleting real repetition."""

    # A single shared word at a cue boundary is common in substantive repeated
    # speech (``gamma`` followed by ``gamma gamma``).  Only a multi-token
    # rolling window is strong enough evidence for token-level cleanup.
    if overlap_count < 2:
        return False
    return overlap_key_length > 0 and previous_key_length > 0 and current_key_length > 0

def _deduplicate_rolling_text(
    previous_text: str,
    current_text: str,
    previous_start: float,
    previous_end: float,
    current_start: float,
) -> tuple[str, bool]:
    """Remove only a proper adjacent overlap from a rolling caption.

    A cue boundary must overlap or touch in time. Exact repeated cues and overlaps
    consuming all of the current cue remain untouched, preserving substantive
    repetition.  We compare against the previous *pre-cleanup* cue so a
    three-cue rolling window (A, A+B, A+B+C) is handled correctly.
    """

    if not previous_text or not current_text or previous_end < current_start:
        return current_text, False

    previous_tokens = _token_spans(previous_text)
    current_tokens = _token_spans(current_text)
    previous_keys = [item[2] for item in previous_tokens]
    current_keys = [item[2] for item in current_tokens]
    if not previous_keys or not current_keys:
        return current_text, False

    candidates: list[int] = []
    maximum = min(len(previous_keys), len(current_keys)) - 1
    # Prefix-of-current cumulative windows: A then A+B.
    if len(previous_keys) < len(current_keys):
        count = len(previous_keys)
        if previous_keys == current_keys[:count]:
            candidates.append(count)
    # Suffix-to-prefix windows: A+B then B+C.
    for count in range(maximum, 0, -1):
        if previous_keys[-count:] == current_keys[:count]:
            candidates.append(count)
            break

    # Prefer the longest token overlap.  The proper-current condition above
    # means an exact duplicate never enters candidates.
    if candidates:
        overlap_count = max(candidates)
        overlap_key = "".join(current_keys[:overlap_count])
        if _overlap_allowed(
            overlap_count,
            len(overlap_key),
            len("".join(previous_keys)),
            len("".join(current_keys)),
        ):
            end_offset = current_tokens[overlap_count - 1][1]
            remainder = current_text[end_offset:].lstrip()
            if remainder:
                return remainder, True

    # Thai captions (and some transliterations) may have no whitespace.  Use a
    # character-boundary overlap only when it is substantial and proper; this
    # avoids deleting short repeated words while still cleaning rolling Thai.
    previous_key = _token_key(previous_text)
    current_key = _token_key(current_text)
    max_chars = min(len(previous_key), len(current_key)) - 1
    if max_chars >= 4 and not (len(previous_keys) > 1 and len(current_keys) > 1):
        char_count = 0
        if len(previous_key) < len(current_key) and current_key.startswith(previous_key):
            char_count = len(previous_key)
        else:
            for count in range(max_chars, 3, -1):
                if previous_key.endswith(current_key[:count]):
                    char_count = count
                    break
        if char_count >= 4:
            shorter = min(len(previous_key), len(current_key))
            if char_count / shorter >= 0.35:
                # NFKC/casefold can change code-point counts for unusual text;
                # normal caption text does not, and a prefix check gives us a
                # safe source offset.  Fall back to no cleanup if it changed.
                overlap_source = current_text[:char_count]
                if _token_key(overlap_source) == current_key[:char_count]:
                    remainder = current_text[char_count:].lstrip()
                    if remainder:
                        return remainder, True

    return current_text, False


def parse_vtt(
    value: str | bytes | bytearray | memoryview,
    *,
    source_path: str | Path | None = None,
) -> CaptionParseResult:
    """Parse VTT bytes/text into deterministic caption segments.

    ``webvtt-py`` performs standards-aware parsing.  Empty, invalid-UTF-8, and
    malformed inputs return an explicit Whisper-only result with a structured
    warning, preserving the original bytes in all cases.
    """

    if not isinstance(value, (str, bytes, bytearray, memoryview)):
        raise TypeError("VTT input must be str, bytes, bytearray, or memoryview.")

    if isinstance(value, str):
        raw_bytes = value.encode("utf-8")
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:  # impossible for str, defensive
            return _fallback(
                raw_bytes,
                _warning("invalid_utf8", "Caption bytes are not valid UTF-8; using Whisper-only mode."),
                malformed=True,
                source_path=str(source_path) if source_path is not None else None,
            )
    else:
        raw_bytes = bytes(value)
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return _fallback(
                raw_bytes,
                _warning("invalid_utf8", "Caption bytes are not valid UTF-8; using Whisper-only mode."),
                malformed=True,
                source_path=str(source_path) if source_path is not None else None,
            )

    path_value = str(source_path) if source_path is not None else None
    if not raw_bytes or not text.strip():
        return _fallback(
            raw_bytes,
            _warning("empty_input", "Caption input is empty; using Whisper-only mode."),
            source_path=path_value,
        )

    lines = text.splitlines()
    first_line = lines[0].lstrip("\ufeff") if lines else ""
    if not (
        first_line == "WEBVTT"
        or first_line.startswith("WEBVTT ")
        or first_line.startswith("WEBVTT\t")
    ):
        return _fallback(
            raw_bytes,
            _warning("malformed_vtt", "Caption input has no valid WEBVTT header; using Whisper-only mode."),
            malformed=True,
            source_path=path_value,
        )

    webvtt = _load_webvtt()
    try:
        parsed = webvtt.from_buffer(io.StringIO(text), format="vtt")
        captions = list(getattr(parsed, "captions", ()))
    except Exception as exc:
        return _fallback(
            raw_bytes,
            _warning(
                "malformed_vtt",
                f"Caption input could not be parsed ({type(exc).__name__}); using Whisper-only mode.",
            ),
            malformed=True,
            source_path=path_value,
        )

    if not captions:
        return _fallback(
            raw_bytes,
            _warning("empty_vtt", "Caption input contains no cues; using Whisper-only mode."),
            source_path=path_value,
        )

    raw_records = _raw_cues(text)
    used_records: set[int] = set()
    parsed_rows: list[tuple[Any, str, str, str, float, float]] = []
    try:
        for index, caption in enumerate(captions):
            record = _raw_record_for(caption, index, raw_records, used_records)
            if record is None:
                start_timestamp = str(caption.start)
                end_timestamp = str(caption.end)
                raw_text = str(getattr(caption, "raw_text", ""))
            else:
                start_timestamp = record.start
                end_timestamp = record.end
                raw_text = record.text
            start = _timestamp_seconds(start_timestamp)
            end = _timestamp_seconds(end_timestamp)
            if end <= start:
                raise ValueError("cue end must be after cue start")
            parsed_rows.append(
                (
                    caption,
                    raw_text,
                    start_timestamp,
                    end_timestamp,
                    start,
                    end,
                )
            )
    except (TypeError, ValueError, AttributeError) as exc:
        return _fallback(
            raw_bytes,
            _warning(
                "malformed_vtt",
                f"Caption cue timing/text is malformed ({type(exc).__name__}); using Whisper-only mode.",
            ),
            malformed=True,
            source_path=path_value,
        )

    segments: list[CaptionSegment] = []
    previous_normalized = ""
    previous_start = 0.0
    previous_end = 0.0
    for index, (_caption, raw_text, start_timestamp, end_timestamp, start, end) in enumerate(parsed_rows):
        normalized_before_cleanup = _normalize_text(raw_text)
        text_value, deduplicated = _deduplicate_rolling_text(
            previous_normalized,
            normalized_before_cleanup,
            previous_start,
            previous_end,
            start,
        )
        identifier = getattr(_caption, "identifier", None)
        segments.append(
            CaptionSegment(
                id=index,
                start=start,
                end=end,
                text=text_value,
                raw_text=raw_text,
                start_timestamp=start_timestamp,
                end_timestamp=end_timestamp,
                identifier=identifier,
                normalized_text=normalized_before_cleanup,
                deduplicated=deduplicated,
            )
        )
        # Keep the source-normalized cue, not the cleaned result, as the next
        # rolling-window reference (A, A+B, A+B+C must all deduplicate).
        previous_normalized = normalized_before_cleanup
        previous_start = start
        previous_end = end

    return CaptionParseResult(
        raw_bytes=raw_bytes,
        segments=tuple(segments),
        source_path=path_value,
    )


def parse_caption_file(path: str | Path) -> CaptionParseResult:
    """Read and parse one caption file while preserving its bytes exactly."""

    try:
        file_path = Path(path)
    except TypeError as exc:
        raise CaptionFileError("Caption path must be a filesystem path.") from exc
    try:
        raw_bytes = file_path.read_bytes()
    except OSError as exc:
        raise CaptionFileError(f"Could not read caption file {file_path}: {exc}") from exc
    return parse_vtt(raw_bytes, source_path=file_path)


__all__ = [
    "CaptionFileError",
    "CaptionParseResult",
    "CaptionParserUnavailableError",
    "CaptionSegment",
    "CaptionWarning",
    "normalize_caption_text",
    "parse_caption_file",
    "parse_vtt",
]
