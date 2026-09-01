"""Deterministic alignment of caption and Whisper evidence.

The alignment stage deliberately keeps source evidence immutable. It uses a
small amount of derived timing state only while matching segments: a global
offset is estimated from text anchors, caption intervals are shifted in memory
for graph construction, and all intervals written to an :class:`AlignedSegment`
come from the original source objects.

The module has no runtime dependency on the rest of the skill. Inputs may be
mappings, dataclasses, Pydantic models, or ordinary objects exposing ``id``,
``start``, ``end``, and ``text``. The result dataclasses are intentionally
plain so the pipeline can adapt them to its Pydantic artifact models.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, is_dataclass, asdict
from difflib import SequenceMatcher
import importlib
import inspect
import json
import math
import re
import unicodedata
from statistics import median
from typing import Any, Iterator


# Keep this value explicit: it participates in the stage cache key and makes a
# changed matching policy visible in generated artifacts.
ALIGNMENT_ALGORITHM_VERSION = "alignment-v1"
ALGORITHM_VERSION = ALIGNMENT_ALGORITHM_VERSION
ALIGNMENT_VERSION = ALIGNMENT_ALGORITHM_VERSION

_MAX_ANCHOR_DISTANCE = 5.0
_MIN_ANCHOR_SIMILARITY = 0.75
_MIN_ANCHORS = 3
_MIN_OVERLAP_RATIO = 0.15
_MAX_MIDPOINT_DISTANCE = 1.5
_MAX_BOUNDARY_GAP = 0.75
_DISAGREEMENT_THRESHOLD = 0.65

# A named entity is useful only when it has at least one Latin letter. Pure
# Arabic numbers are numeric evidence, not names.
_LATIN_ALPHANUMERIC_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]*(?:[._'\u2019-][A-Za-z0-9]+)*(?![A-Za-z0-9])"
)


@dataclass(frozen=True)
class _SourceSegment:
    """Small immutable internal view over any supported segment object."""

    position: int
    id: Any
    start: float
    end: float
    text: str
    original: Any = field(compare=False, repr=False)

    @property
    def midpoint(self) -> float:
        return (self.start + self.end) / 2.0

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class AlignedSegment:
    """One connected caption/Whisper graph component.

    ``start`` and ``end`` are the union of *original* source intervals. The
    lists retain all source IDs/texts in deterministic temporal order; an
    orphan has an empty list on one side. ``youtube`` and ``whisper`` are
    joined source text, not a semantic reconstruction.
    """

    id: int
    start: float
    end: float
    youtube_segment_ids: list[Any] = field(default_factory=list)
    whisper_segment_ids: list[Any] = field(default_factory=list)
    youtube_texts: list[str] = field(default_factory=list)
    whisper_texts: list[str] = field(default_factory=list)
    youtube: str = ""
    whisper: str = ""
    agreement: float = 0.0
    flags: list[str] = field(default_factory=list)
    numeric_claims: list[Any] = field(default_factory=list)

    @property
    def youtube_ids(self) -> list[Any]:
        """Compatibility alias used by lightweight adapters."""

        return self.youtube_segment_ids

    @property
    def whisper_ids(self) -> list[Any]:
        """Compatibility alias used by lightweight adapters."""

        return self.whisper_segment_ids

    @property
    def youtube_text(self) -> str:
        return self.youtube

    @property
    def whisper_text(self) -> str:
        return self.whisper

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible data without mutating source evidence."""

        return {
            "id": self.id,
            "start": self.start,
            "end": self.end,
            "youtube_segment_ids": list(self.youtube_segment_ids),
            "whisper_segment_ids": list(self.whisper_segment_ids),
            "youtube_texts": list(self.youtube_texts),
            "whisper_texts": list(self.whisper_texts),
            "youtube": self.youtube,
            "whisper": self.whisper,
            "agreement": self.agreement,
            "flags": list(self.flags),
            "numeric_claims": [_json_compatible(claim) for claim in self.numeric_claims],
        }

    # Pydantic-like adapters make this object convenient for callers without
    # requiring Pydantic as an alignment-stage dependency.
    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        del args, kwargs
        return self.to_dict()

    def dict(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        del args, kwargs
        return self.to_dict()


# Some integrations use the shorter name while the artifact model uses the
# full one. They intentionally refer to the same class.
AlignmentSegment = AlignedSegment


@dataclass
class AlignmentResult:
    """Result of :func:`align_segments`.

    ``offset`` is the amount added to caption timestamps *for matching only*;
    equivalently it is ``whisper_midpoint - caption_midpoint`` for the robust
    median anchor. A positive value means captions occur earlier than Whisper.
    Original source timestamps in ``segments`` are untouched.
    """

    segments: list[AlignedSegment] = field(default_factory=list)
    offset: float = 0.0
    algorithm_version: str = ALIGNMENT_ALGORITHM_VERSION

    @property
    def aligned_segments(self) -> list[AlignedSegment]:
        return self.segments

    @property
    def version(self) -> str:
        return self.algorithm_version

    def __iter__(self) -> Iterator[AlignedSegment]:
        return iter(self.segments)

    def __len__(self) -> int:
        return len(self.segments)

    def __getitem__(self, index: int | slice) -> AlignedSegment | list[AlignedSegment]:
        return self.segments[index]

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm_version": self.algorithm_version,
            "offset": self.offset,
            "segments": [segment.to_dict() for segment in self.segments],
        }

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        del args, kwargs
        return self.to_dict()

    def dict(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        del args, kwargs
        return self.to_dict()

    def to_json(self, *, ensure_ascii: bool = False, **kwargs: Any) -> str:
        options = {"ensure_ascii": ensure_ascii, "sort_keys": True}
        options.update(kwargs)
        return json.dumps(self.to_dict(), **options)


# ---------------------------------------------------------------------------
# Generic source extraction


def _value_from_object(item: Any, name: str, default: Any = None) -> Any:
    """Read one field from mappings, Pydantic models, or regular objects."""

    if isinstance(item, Mapping):
        return item.get(name, default)

    # Pydantic v2 and v1 are both common in host integrations. Do not require
    # either package; use model_dump only when an object supplies it.
    model_dump = getattr(item, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump()
        except Exception:
            dumped = None
        if isinstance(dumped, Mapping) and name in dumped:
            return dumped[name]

    value = getattr(item, name, default)
    return value


def _coerce_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        # A few Whisper wrappers expose text as token arrays. Joining is
        # lossless enough for this derived comparison and keeps source arrays
        # represented by the parent model rather than silently dropping them.
        return " ".join(_coerce_text(part) for part in value)
    return str(value)


def _coerce_float(value: Any, default: float = math.nan) -> float:
    try:
        converted = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return converted


def _coerce_segment(item: Any, position: int) -> _SourceSegment:
    segment_id = _value_from_object(item, "id", position)
    start = _coerce_float(_value_from_object(item, "start", math.nan))
    end = _coerce_float(_value_from_object(item, "end", math.nan))
    text = _coerce_text(_value_from_object(item, "text", ""))
    return _SourceSegment(position, segment_id, start, end, text, item)


def _is_segment_mapping(value: Mapping[Any, Any]) -> bool:
    return any(key in value for key in ("start", "end", "text", "id"))


def _as_segment_list(value: Any) -> list[_SourceSegment]:
    """Materialize a supported source iterable exactly once."""

    if value is None:
        return []
    if isinstance(value, Mapping):
        if _is_segment_mapping(value):
            values: Iterable[Any] = [value]
        else:
            # Be forgiving of wrappers such as {"segments": [...]}.
            values = value.get("segments", value.get("items", []))
    elif isinstance(value, (str, bytes)):
        values = [value]
    else:
        # Pydantic containers and ordinary wrappers occasionally expose a
        # ``segments`` attribute. Only unwrap it when the object itself is
        # clearly not a segment.
        has_timing = any(hasattr(value, key) for key in ("start", "end", "text", "id"))
        if not has_timing and hasattr(value, "segments"):
            values = getattr(value, "segments")
        else:
            try:
                values = iter(value)
            except TypeError:
                values = [value]

    if values is None:
        return []
    return [_coerce_segment(item, position) for position, item in enumerate(values)]


def _valid_interval(segment: _SourceSegment) -> bool:
    return (
        math.isfinite(segment.start)
        and math.isfinite(segment.end)
        and segment.start >= 0
        and segment.end > segment.start
    )


def normalize_text(value: Any) -> str:
    """NFKC/case/whitespace normalization used by all text comparisons."""

    text = unicodedata.normalize("NFKC", _coerce_text(value))
    return re.sub(r"\s+", " ", text).strip().casefold()


# Public descriptive alias for callers that want the exact alignment
# normalization when preparing diagnostics.
normalize_alignment_text = normalize_text


def _similarity(left: Any, right: Any) -> float:
    left_normalized = normalize_text(left)
    right_normalized = normalize_text(right)
    if not left_normalized and not right_normalized:
        return 1.0
    if not left_normalized or not right_normalized:
        return 0.0
    return SequenceMatcher(None, left_normalized, right_normalized, autojunk=False).ratio()


def _finite_midpoint(segment: _SourceSegment) -> float | None:
    if not _valid_interval(segment):
        return None
    return segment.midpoint


def _anchor_offsets(captions: Sequence[_SourceSegment], whisper: Sequence[_SourceSegment]) -> list[float]:
    anchors: list[float] = []
    for caption in captions:
        caption_midpoint = _finite_midpoint(caption)
        if caption_midpoint is None or not normalize_text(caption.text):
            continue
        for asr in whisper:
            asr_midpoint = _finite_midpoint(asr)
            if asr_midpoint is None or not normalize_text(asr.text):
                continue
            # ``offset`` is the shift added to captions for matching, so a
            # Whisper segment beginning 0.5 s late contributes +0.5 s.
            offset = asr_midpoint - caption_midpoint
            if abs(offset) <= _MAX_ANCHOR_DISTANCE and _similarity(caption.text, asr.text) >= _MIN_ANCHOR_SIMILARITY:
                anchors.append(offset)
    return anchors


def estimate_offset(captions: Any, whisper: Any) -> float:
    """Estimate the robust global shift to apply to caption matching times.

    Candidate pairs must have similar normalized text and midpoint distance no
    greater than five seconds. At least three anchors are required; otherwise
    returning zero avoids allowing one or two coincidental matches to move the
    graph. The resulting median is clamped defensively to the same bound.
    """

    caption_segments = _as_segment_list(captions)
    whisper_segments = _as_segment_list(whisper)
    anchors = _anchor_offsets(caption_segments, whisper_segments)
    if len(anchors) < _MIN_ANCHORS:
        return 0.0
    value = float(median(anchors))
    return max(-_MAX_ANCHOR_DISTANCE, min(_MAX_ANCHOR_DISTANCE, value))


def matching_shifted_caption(segment: Any, offset: float) -> tuple[float, float]:
    """Return a caption interval shifted for matching, never for provenance.

    This helper is intentionally tiny and accepts the same generic segment
    shapes as :func:`align_segments`. It is useful to diagnostics that need to
    explain why a graph edge was created.
    """

    view = _coerce_segment(segment, 0)
    return view.start + float(offset), view.end + float(offset)


# ---------------------------------------------------------------------------
# Bipartite interval graph


def _interval_metrics(
    caption: _SourceSegment,
    asr: _SourceSegment,
    offset: float,
) -> tuple[float, float, float]:
    """Return overlap ratio, midpoint distance, and boundary gap.

    Caption is shifted by ``offset`` only in this function. The adjusted
    values never escape into the serialized result.
    """

    adjusted_start = caption.start + offset
    adjusted_end = caption.end + offset
    intersection = max(0.0, min(adjusted_end, asr.end) - max(adjusted_start, asr.start))
    caption_duration = max(0.0, adjusted_end - adjusted_start)
    asr_duration = max(0.0, asr.end - asr.start)
    shorter = min(caption_duration, asr_duration)
    overlap_ratio = intersection / shorter if shorter > 0.0 else 0.0
    midpoint_distance = abs(((adjusted_start + adjusted_end) / 2.0) - asr.midpoint)
    if adjusted_end < asr.start:
        boundary_gap = asr.start - adjusted_end
    elif asr.end < adjusted_start:
        boundary_gap = adjusted_start - asr.end
    else:
        boundary_gap = 0.0
    return overlap_ratio, midpoint_distance, boundary_gap


def _has_edge(caption: _SourceSegment, asr: _SourceSegment, offset: float) -> bool:
    if not _valid_interval(caption) or not _valid_interval(asr):
        return False
    overlap_ratio, midpoint_distance, boundary_gap = _interval_metrics(caption, asr, offset)
    return (
        overlap_ratio >= _MIN_OVERLAP_RATIO
        or (
            midpoint_distance <= _MAX_MIDPOINT_DISTANCE
            and boundary_gap <= _MAX_BOUNDARY_GAP
        )
    )


def _component_sort_key(
    component: tuple[list[int], list[int]],
    captions: Sequence[_SourceSegment],
    whisper: Sequence[_SourceSegment],
) -> tuple[Any, ...]:
    keys: list[tuple[float, float, int, int]] = []
    for index in component[0]:
        segment = captions[index]
        start = segment.start if math.isfinite(segment.start) else math.inf
        end = segment.end if math.isfinite(segment.end) else math.inf
        keys.append((start, end, 0, index))
    for index in component[1]:
        segment = whisper[index]
        start = segment.start if math.isfinite(segment.start) else math.inf
        end = segment.end if math.isfinite(segment.end) else math.inf
        keys.append((start, end, 1, index))
    if not keys:
        return (math.inf, math.inf, 2, math.inf)
    return min(keys)


def _ordered_side(indices: Iterable[int], source: Sequence[_SourceSegment]) -> list[int]:
    return sorted(
        indices,
        key=lambda index: (
            source[index].start if math.isfinite(source[index].start) else math.inf,
            source[index].end if math.isfinite(source[index].end) else math.inf,
            source[index].position,
        ),
    )


def _connected_components(
    captions: Sequence[_SourceSegment],
    whisper: Sequence[_SourceSegment],
    offset: float,
) -> list[tuple[list[int], list[int]]]:
    """Build and deterministically traverse a bipartite graph."""

    caption_neighbors: list[list[int]] = [[] for _ in captions]
    whisper_neighbors: list[list[int]] = [[] for _ in whisper]
    for caption_index, caption in enumerate(captions):
        for whisper_index, asr in enumerate(whisper):
            if _has_edge(caption, asr, offset):
                caption_neighbors[caption_index].append(whisper_index)
                whisper_neighbors[whisper_index].append(caption_index)

    # Source order is a stable tie-breaker after temporal ordering.
    for neighbors in caption_neighbors:
        neighbors.sort()
    for neighbors in whisper_neighbors:
        neighbors.sort()

    seen_captions: set[int] = set()
    seen_whisper: set[int] = set()
    components: list[tuple[list[int], list[int]]] = []

    # Starting each connected search in input order means orphan retention and
    # exact source coverage do not depend on set iteration order.
    starts = [(0, index) for index in range(len(captions))] + [
        (1, index) for index in range(len(whisper))
    ]
    for side, start_index in starts:
        if side == 0 and start_index in seen_captions:
            continue
        if side == 1 and start_index in seen_whisper:
            continue

        pending: list[tuple[int, int]] = [(side, start_index)]
        component_captions: list[int] = []
        component_whisper: list[int] = []
        while pending:
            current_side, current_index = pending.pop(0)
            if current_side == 0:
                if current_index in seen_captions:
                    continue
                seen_captions.add(current_index)
                component_captions.append(current_index)
                for neighbor in caption_neighbors[current_index]:
                    if neighbor not in seen_whisper:
                        pending.append((1, neighbor))
            else:
                if current_index in seen_whisper:
                    continue
                seen_whisper.add(current_index)
                component_whisper.append(current_index)
                for neighbor in whisper_neighbors[current_index]:
                    if neighbor not in seen_captions:
                        pending.append((0, neighbor))

        components.append(
            (
                _ordered_side(component_captions, captions),
                _ordered_side(component_whisper, whisper),
            )
        )

    components.sort(key=lambda component: _component_sort_key(component, captions, whisper))
    return components


def _union_bounds(
    caption_indices: Sequence[int],
    whisper_indices: Sequence[int],
    captions: Sequence[_SourceSegment],
    whisper: Sequence[_SourceSegment],
) -> tuple[float, float]:
    starts: list[float] = []
    ends: list[float] = []
    for index in caption_indices:
        segment = captions[index]
        if math.isfinite(segment.start):
            starts.append(segment.start)
        if math.isfinite(segment.end):
            ends.append(segment.end)
    for index in whisper_indices:
        segment = whisper[index]
        if math.isfinite(segment.start):
            starts.append(segment.start)
        if math.isfinite(segment.end):
            ends.append(segment.end)
    if not starts or not ends:
        return 0.0, 0.0
    return min(starts), max(ends)


def _joined_text(texts: Sequence[str]) -> str:
    # Preserve each source text in its own array; one ASCII space is a stable,
    # readable separator for the derived joined field.
    return " ".join(text for text in texts if text)


def _contains_possible_named_entity(*texts: str) -> bool:
    return any(_LATIN_ALPHANUMERIC_TOKEN.search(text) for text in texts)


# ---------------------------------------------------------------------------
# Optional numeric integration


def _json_compatible(value: Any) -> Any:
    """Convert a claim/model to JSON-compatible values without losing fields."""

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Mapping):
        return {str(key): _json_compatible(item) for key, item in value.items()}
    if is_dataclass(value):
        return {key: _json_compatible(item) for key, item in asdict(value).items()}
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            dumped = model_dump()
        except Exception:
            dumped = None
        if dumped is not None:
            return _json_compatible(dumped)
    if isinstance(value, (list, tuple, set)):
        return [_json_compatible(item) for item in value]
    if hasattr(value, "__dict__"):
        return {
            str(key): _json_compatible(item)
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    return str(value)


def _numeric_function() -> Any | None:
    """Find the extraction function without making numeric.py mandatory."""

    try:
        module = importlib.import_module(".numeric", package=__package__)
    except (ImportError, ModuleNotFoundError):
        try:
            module = importlib.import_module("numeric")
        except (ImportError, ModuleNotFoundError):
            return None
    for name in (
        "extract_numeric_claims",
        "extract_claims",
        "parse_numeric_claims",
        "find_numeric_claims",
    ):
        function = getattr(module, name, None)
        if callable(function):
            return function
    return None


def _call_numeric_function(
    function: Any,
    *,
    aligned_id: int,
    youtube_texts: list[str],
    whisper_texts: list[str],
) -> Any:
    """Call likely numeric extractor signatures while keeping this module loose."""

    youtube = _joined_text(youtube_texts)
    whisper = _joined_text(whisper_texts)
    values: dict[str, Any] = {
        "aligned_segment_id": aligned_id,
        "segment_id": aligned_id,
        "id": aligned_id,
        "youtube": youtube,
        "whisper": whisper,
        "youtube_text": youtube,
        "whisper_text": whisper,
        "youtube_texts": youtube_texts,
        "whisper_texts": whisper_texts,
        "source_texts": {"youtube": youtube_texts, "whisper": whisper_texts},
    }
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        signature = None

    if signature is not None:
        parameters = signature.parameters
        if any(parameter.kind == inspect.Parameter.VAR_KEYWORD for parameter in parameters.values()):
            # The canonical names are the least surprising for a kwargs-aware
            # extractor; extra aliases are avoided to prevent duplicate values.
            return function(
                aligned_segment_id=aligned_id,
                youtube_text=youtube,
                whisper_text=whisper,
            )
        kwargs = {
            name: values[name]
            for name, parameter in parameters.items()
            if name in values
            and parameter.kind
            in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
        }
        required_missing = [
            name
            for name, parameter in parameters.items()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
            and name not in kwargs
        ]
        if not required_missing:
            return function(**kwargs)

    # Last-resort compatibility for a simple positional extractor. Exceptions
    # are deliberately allowed to reach the caller, which converts them to an
    # empty claim list while retaining all source text evidence.
    return function(aligned_id, youtube, whisper)


def _extract_numeric_claims(
    aligned_id: int,
    youtube_texts: list[str],
    whisper_texts: list[str],
) -> list[Any]:
    function = _numeric_function()
    if function is None:
        return []
    try:
        claims = _call_numeric_function(
            function,
            aligned_id=aligned_id,
            youtube_texts=youtube_texts,
            whisper_texts=whisper_texts,
        )
    except Exception:
        # Numeric analysis is additive evidence. A parser incompatibility must
        # never discard or prevent alignment of the underlying source arrays.
        return []
    if claims is None:
        return []
    if isinstance(claims, Mapping):
        claims = [claims]
    elif isinstance(claims, (str, bytes)):
        claims = [claims]
    try:
        return list(claims)
    except TypeError:
        return [claims]


# ---------------------------------------------------------------------------
# Public alignment entry point and adapters


def align_segments(captions: Any, whisper: Any) -> AlignmentResult:
    """Align generic caption and Whisper segments into stable graph components."""

    caption_segments = _as_segment_list(captions)
    whisper_segments = _as_segment_list(whisper)
    offset = estimate_offset(caption_segments, whisper_segments)
    components = _connected_components(caption_segments, whisper_segments, offset)

    result_segments: list[AlignedSegment] = []
    for aligned_id, (caption_indices, whisper_indices) in enumerate(components, start=1):
        youtube_ids = [caption_segments[index].id for index in caption_indices]
        whisper_ids = [whisper_segments[index].id for index in whisper_indices]
        youtube_texts = [caption_segments[index].text for index in caption_indices]
        whisper_texts = [whisper_segments[index].text for index in whisper_indices]
        youtube = _joined_text(youtube_texts)
        whisper = _joined_text(whisper_texts)
        agreement = _similarity(youtube, whisper)
        flags: list[str] = []
        if agreement < _DISAGREEMENT_THRESHOLD:
            flags.append("transcript_disagreement")
        if not caption_indices:
            flags.append("missing_youtube")
        if not whisper_indices:
            flags.append("missing_whisper")
        if agreement < _DISAGREEMENT_THRESHOLD and _contains_possible_named_entity(youtube, whisper):
            flags.append("possible_named_entity")

        start, end = _union_bounds(caption_indices, whisper_indices, caption_segments, whisper_segments)
        result_segments.append(
            AlignedSegment(
                id=aligned_id,
                start=start,
                end=end,
                youtube_segment_ids=youtube_ids,
                whisper_segment_ids=whisper_ids,
                youtube_texts=youtube_texts,
                whisper_texts=whisper_texts,
                youtube=youtube,
                whisper=whisper,
                agreement=agreement,
                flags=flags,
                numeric_claims=_extract_numeric_claims(aligned_id, youtube_texts, whisper_texts),
            )
        )

    return AlignmentResult(
        segments=result_segments,
        offset=offset,
        algorithm_version=ALIGNMENT_ALGORITHM_VERSION,
    )


def serialize_alignment(result: AlignmentResult) -> dict[str, Any]:
    """Serialize an alignment result through the stable adapter contract."""

    if isinstance(result, AlignmentResult):
        return result.to_dict()
    # Keep adapters useful when a host wraps/reconstructs the dataclass.
    segments = getattr(result, "segments", getattr(result, "aligned_segments", result))
    offset = _coerce_float(getattr(result, "offset", 0.0), 0.0)
    version = getattr(result, "algorithm_version", getattr(result, "version", ALIGNMENT_ALGORITHM_VERSION))
    serialized_segments: list[Any] = []
    for segment in segments:
        if isinstance(segment, AlignedSegment):
            serialized_segments.append(segment.to_dict())
        else:
            dumped = getattr(segment, "model_dump", None)
            if callable(dumped):
                try:
                    serialized_segments.append(_json_compatible(dumped()))
                    continue
                except Exception:
                    pass
            serialized_segments.append(_json_compatible(segment))
    return {
        "algorithm_version": version,
        "offset": offset,
        "segments": serialized_segments,
    }


# Common naming variants used by stage adapters.
alignment_to_dict = serialize_alignment
serialize = serialize_alignment


__all__ = [
    "ALIGNMENT_ALGORITHM_VERSION",
    "ALGORITHM_VERSION",
    "ALIGNMENT_VERSION",
    "AlignedSegment",
    "AlignmentSegment",
    "AlignmentResult",
    "align_segments",
    "estimate_offset",
    "matching_shifted_caption",
    "normalize_text",
    "normalize_alignment_text",
    "serialize_alignment",
    "alignment_to_dict",
    "serialize",
    "align",
    "run_alignment",
    "run_align",
    "build_alignment",
]
def align(
    captions: Any,
    whisper: Any,
    output_path: Any = None,
    *,
    video_id: str | None = None,
    config_key: str | None = None,
    caption_sha256: str | None = None,
    whisper_sha256: str | None = None,
) -> dict[str, Any]:
    """Load stage inputs, align them, and optionally publish ``aligned.json``.

    The core :func:`align_segments` function intentionally remains pure.  This
    thin stage adapter accepts paths as used by the CLI, retains the complete
    source payloads for finalization, and writes only after the result is fully
    assembled.
    """

    from pathlib import Path

    def read_payload(value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, bytes, Path)):
            return json.loads(Path(value).read_text(encoding="utf-8"))
        return value

    caption_result: Any = None
    caption_segments: list[Any] = []
    caption_warnings: list[str] = []
    if captions is not None:
        if isinstance(captions, (str, bytes, Path)):
            from .captions import parse_caption_file

            caption_result = parse_caption_file(Path(captions))
            caption_segments = list(caption_result.segments)
            caption_warnings = list(caption_result.warning_codes)
        elif hasattr(captions, "segments") and not isinstance(captions, Mapping):
            caption_result = captions
            caption_segments = list(getattr(captions, "segments", ()))
            caption_warnings = [
                str(getattr(item, "code", item))
                for item in getattr(captions, "warnings", ())
            ]
        else:
            payload = read_payload(captions)
            if isinstance(payload, Mapping) and "segments" in payload:
                caption_segments = list(payload.get("segments") or ())
                caption_warnings = [str(item) for item in payload.get("warnings", ())]
            elif payload is not None:
                caption_segments = list(payload)

    whisper_payload = read_payload(whisper)
    if isinstance(whisper_payload, Mapping):
        whisper_segments = list(whisper_payload.get("segments") or ())
        video_id = video_id or whisper_payload.get("video_id")
        config_key = config_key or whisper_payload.get("config_key")
    else:
        whisper_segments = list(whisper_payload or ())

    result = align_segments(caption_segments, whisper_segments)
    serialized = serialize_alignment(result)
    caption_by_id = {
        _value_from_object(item, "id", index): _json_compatible(item)
        for index, item in enumerate(caption_segments)
    }
    whisper_by_id = {
        _value_from_object(item, "id", index): _json_compatible(item)
        for index, item in enumerate(whisper_segments)
    }
    enriched_segments: list[dict[str, Any]] = []
    for segment in serialized["segments"]:
        youtube_ids = segment.get("youtube_segment_ids", ())
        whisper_ids = segment.get("whisper_segment_ids", ())
        enriched = dict(segment)
        enriched["youtube_segments"] = [
            caption_by_id[source_id]
            for source_id in youtube_ids
            if source_id in caption_by_id
        ]
        enriched["whisper_segments"] = [
            whisper_by_id[source_id]
            for source_id in whisper_ids
            if source_id in whisper_by_id
        ]
        enriched_segments.append(enriched)

    output: dict[str, Any] = {
        "schema_version": "1.0",
        "video_id": video_id,
        "config_key": config_key,
        "algorithm_version": result.algorithm_version,
        "caption_sha256": caption_sha256,
        "whisper_sha256": whisper_sha256,
        "offset_seconds": result.offset,
        "source_mode": "both" if caption_segments else "whisper_only",
        "segments": enriched_segments,
        "warnings": caption_warnings,
    }
    if output_path is not None:
        from .models import write_json_atomic

        write_json_atomic(output_path, output)
    return output


run_alignment = align
run_align = align
build_alignment = align
