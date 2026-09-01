"""Deterministic extraction and comparison of numeric transcript evidence.

This module deliberately has no model, network, or language-model dependencies.  It
turns Arabic-digit expressions in a source transcript into small, provenance-aware
records and compares records from the two transcript sources without selecting a
winning value.  The records are dataclasses with a mapping interface so callers can
pass them directly to either plain JSON code or the shared Pydantic models.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import re
import unicodedata
from typing import Any, ClassVar, Pattern


# These are semantic labels, rather than values tied to any particular video.  A
# number which cannot be assigned one of these labels remains ``numeric`` and low
# risk; it is never silently discarded.
NUMERIC_KINDS = frozenset(
    {
        "shoe_length",
        "shoe_size",
        "weight",
        "stack_drop",
        "price",
        "pace",
        "elapsed_time",
        "distance",
        "model_version",
        "percentage",
        "numeric",
    }
)

HIGH_RISK_KINDS = frozenset(NUMERIC_KINDS - {"numeric"})

# Unit dimensions are kept separate from presentation units.  For example, cm is
# converted to mm only while comparing two length candidates; the candidate still
# reports unit="cm" and display_unit="ซม.".
_UNIT_INFO: dict[str, tuple[str, Decimal]] = {
    "mm": ("length", Decimal("1")),
    "cm": ("length", Decimal("10")),
    "m": ("length", Decimal("1000")),
    "km": ("distance", Decimal("1000000")),
    "mi": ("distance", Decimal("1609344")),
    "g": ("mass", Decimal("1")),
    "kg": ("mass", Decimal("1000")),
    "lb": ("mass", Decimal("453.59237")),
    "oz": ("mass", Decimal("28.349523125")),
    "THB": ("currency", Decimal("1")),
    "US": ("shoe_size_us", Decimal("1")),
    "UK": ("shoe_size_uk", Decimal("1")),
    "EU": ("shoe_size_eu", Decimal("1")),
    "%": ("percentage", Decimal("1")),
    "s": ("time", Decimal("1")),
    "min": ("time", Decimal("60")),
    "h": ("time", Decimal("3600")),
    "s/km": ("pace", Decimal("1")),
    "min/km": ("pace", Decimal("60")),
}

# Keep output field order stable for deterministic JSON rendering.
_CANDIDATE_KEYS = (
    "raw",
    "value",
    "value_end",
    "unit",
    "kind",
    "source",
    "display_unit",
    "dimension",
    "risk",
)
_CLAIM_KEYS = (
    "id",
    "aligned_segment_id",
    "youtube_excerpt",
    "whisper_excerpt",
    "youtube_candidates",
    "whisper_candidates",
    "status",
)


def _as_decimal(value: Any) -> Decimal:
    """Convert a finite numeric input to Decimal without binary float math."""

    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, bool):
        result = Decimal(int(value))
    else:
        try:
            # str() avoids Decimal(float) importing the float's binary tail.
            result = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as exc:
            raise ValueError(f"numeric value is not decimal: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"numeric value is not finite: {value!r}")
    return result


def _json_number(value: Decimal | None) -> int | float | str | None:
    """Return a JSON-friendly number while retaining exact integral values."""

    if value is None:
        return None
    if value == value.to_integral_value():
        return int(value)
    try:
        converted = float(value)
    except (OverflowError, ValueError):
        # Defensive for unusually large user input.  Normal transcript values are
        # comfortably representable as JSON numbers.
        return format(value, "f")
    return converted


def _dimension_for_unit(unit: str | None, kind: str | None = None) -> str | None:
    if unit in _UNIT_INFO:
        return _UNIT_INFO[unit][0]
    if kind in {"shoe_length", "stack_drop"}:
        return "length"
    if kind == "weight":
        return "mass"
    if kind == "price":
        return "currency"
    if kind == "shoe_size":
        return "shoe_size"
    if kind == "pace":
        return "pace"
    if kind == "elapsed_time":
        return "time"
    if kind == "distance":
        return "distance"
    if kind == "percentage":
        return "percentage"
    return None


def _risk_for_kind(kind: str) -> str:
    return "high" if kind in HIGH_RISK_KINDS else "low"


@dataclass(frozen=True, slots=True)
class NumericCandidate(Mapping[str, Any]):
    """One deterministic numeric parse.

    ``value`` is a Decimal so comparisons do not inherit binary floating-point
    errors.  ``value_end`` is populated for a range such as ``4:45–4:47`` and is
    expressed in the same normalized unit as ``value``.  ``start``/``end`` and
    ``sequence_group`` are internal source-span metadata; they are intentionally
    not serialized into the shared artifact model.
    """

    raw: str
    value: Decimal
    unit: str | None
    kind: str
    source: str
    display_unit: str | None = None
    risk: str | None = None
    dimension: str | None = None
    value_end: Decimal | None = None
    start: int = field(default=-1, repr=False, compare=False)
    end: int = field(default=-1, repr=False, compare=False)
    sequence_group: int | None = field(default=None, repr=False, compare=False)

    _MAPPING_KEYS: ClassVar[tuple[str, ...]] = _CANDIDATE_KEYS

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", _as_decimal(self.value))
        if self.value_end is not None:
            object.__setattr__(self, "value_end", _as_decimal(self.value_end))
        normalized_kind = self.kind if self.kind in NUMERIC_KINDS else "numeric"
        object.__setattr__(self, "kind", normalized_kind)
        object.__setattr__(self, "source", str(self.source))
        if self.unit is not None:
            object.__setattr__(self, "unit", str(self.unit))
        if self.display_unit is not None:
            object.__setattr__(self, "display_unit", str(self.display_unit))
        if self.risk not in {"high", "low"}:
            object.__setattr__(self, "risk", _risk_for_kind(normalized_kind))
        if self.dimension is None:
            object.__setattr__(self, "dimension", _dimension_for_unit(self.unit, normalized_kind))

    @property
    def end_value(self) -> Decimal | None:
        """Alias useful to callers that call the range endpoint ``end_value``."""

        return self.value_end

    @property
    def is_range(self) -> bool:
        return self.value_end is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "raw": self.raw,
            "value": _json_number(self.value),
            "value_end": _json_number(self.value_end),
            "unit": self.unit,
            "kind": self.kind,
            "source": self.source,
            "display_unit": self.display_unit,
            "dimension": self.dimension,
            "risk": self.risk,
        }

    # Mapping compatibility lets code use candidate["value"] as well as
    # candidate.value, and lets dict(candidate) produce stable JSON input.
    def __getitem__(self, key: str) -> Any:
        if key not in self._MAPPING_KEYS:
            raise KeyError(key)
        return self.to_dict()[key]

    def __iter__(self):
        return iter(self._MAPPING_KEYS)

    def __len__(self) -> int:
        return len(self._MAPPING_KEYS)

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return self.to_dict()

    def dict(self, **_: Any) -> dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class NumericClaim(Mapping[str, Any]):
    """A source-paired numeric claim; no side is selected as authoritative."""

    id: str
    aligned_segment_id: str | int
    youtube_excerpt: str
    whisper_excerpt: str
    youtube_candidates: tuple[NumericCandidate, ...]
    whisper_candidates: tuple[NumericCandidate, ...]
    status: str

    _MAPPING_KEYS: ClassVar[tuple[str, ...]] = _CLAIM_KEYS

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", str(self.id))
        object.__setattr__(self, "youtube_candidates", tuple(self.youtube_candidates or ()))
        object.__setattr__(self, "whisper_candidates", tuple(self.whisper_candidates or ()))
        if self.status not in {"agree", "single_source", "conflict", "ambiguous"}:
            raise ValueError(f"invalid numeric claim status: {self.status!r}")

    @property
    def candidates(self) -> tuple[NumericCandidate, ...]:
        return self.youtube_candidates + self.whisper_candidates

    @property
    def risk(self) -> str:
        return "high" if any(candidate.risk == "high" for candidate in self.candidates) else "low"

    @property
    def high_risk(self) -> bool:
        return self.risk == "high"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "aligned_segment_id": self.aligned_segment_id,
            "youtube_excerpt": self.youtube_excerpt,
            "whisper_excerpt": self.whisper_excerpt,
            "youtube_candidates": [candidate.to_dict() for candidate in self.youtube_candidates],
            "whisper_candidates": [candidate.to_dict() for candidate in self.whisper_candidates],
            "status": self.status,
        }

    def __getitem__(self, key: str) -> Any:
        if key not in self._MAPPING_KEYS:
            raise KeyError(key)
        return self.to_dict()[key]

    def __iter__(self):
        return iter(self._MAPPING_KEYS)

    def __len__(self) -> int:
        return len(self._MAPPING_KEYS)

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return self.to_dict()

    def dict(self, **_: Any) -> dict[str, Any]:
        return self.to_dict()


@dataclass(frozen=True, slots=True)
class _UnitMatch:
    unit: str
    dimension: str
    token_start: int
    end: int


@dataclass(slots=True)
class _Token:
    start: int
    end: int
    value: Decimal
    value_end: Decimal | None
    unit: str | None
    display_unit: str | None
    raw_start: int
    is_time: bool = False
    sequence_group: int | None = None


@dataclass(slots=True)
class _CandidateGroup:
    candidates: list[NumericCandidate]
    ambiguous: bool = False


# Time expressions are parsed before ordinary numbers so that the minutes and
# seconds in 4:45–4:47 cannot become four separate numeric claims.
_TIME_RANGE_RE = re.compile(
    r"(?<![\d:])"
    r"(?P<left>(?:(?:\d{1,3}:)?\d{1,3}:[0-5]\d))"
    r"\s*(?:[-‐‑‒–—―−]|\bto\b)\s*"
    r"(?P<right>(?:(?:\d{1,3}:)?\d{1,3}:[0-5]\d))"
    r"(?![\d:])",
    re.IGNORECASE,
)
_TIME_RE = re.compile(
    r"(?<![\d:])"
    r"(?P<clock>(?:(?:\d{1,3}:)?\d{1,3}:[0-5]\d))"
    r"(?![\d:])"
)
_NUMBER_RE = re.compile(
    r"(?<![\d.,])"
    r"(?P<number>[+-]?(?:(?:\d{1,3}(?:,\d{3})+)|(?:\d+))(?:\.\d+)?)"
    r"(?![\d.,])"
)

# Unit patterns are anchored by _match_suffix_unit, and ordered longest/most
# specific first.  English alphabetic units have a trailing letter guard so a
# number embedded in an ordinary word is not accidentally given a unit.
_UNIT_SPECS: tuple[tuple[Pattern[str], str, str], ...] = (
    (
        re.compile(
            r"(?:min(?:ute)?s?|mins?)\s*(?:/|per)\s*(?:km|kilomet(?:er|re)s?|กม\.?|กิโล(?:เมตร)?)",
            re.IGNORECASE,
        ),
        "min/km",
        "pace",
    ),
    (
        re.compile(r"นาที\s*(?:/|ต่อ)\s*(?:กม\.?|กิโล(?:เมตร)?)", re.IGNORECASE),
        "min/km",
        "pace",
    ),
    (re.compile(r"มิลลิเมตร|มิล(?![\u0e00-\u0e7f])", re.IGNORECASE), "mm", "length"),
    (re.compile(r"มม\.?", re.IGNORECASE), "mm", "length"),
    (re.compile(r"millimet(?:er|re)s?(?![A-Za-z])", re.IGNORECASE), "mm", "length"),
    (re.compile(r"mm(?![A-Za-z])", re.IGNORECASE), "mm", "length"),
    (re.compile(r"เซนติเมตร|เซนต์(?:ิ)?เมตร", re.IGNORECASE), "cm", "length"),
    (re.compile(r"ซม\.?", re.IGNORECASE), "cm", "length"),
    (re.compile(r"centimet(?:er|re)s?(?![A-Za-z])", re.IGNORECASE), "cm", "length"),
    (re.compile(r"cm(?![A-Za-z])", re.IGNORECASE), "cm", "length"),
    (re.compile(r"กรัม(?:ม์)?", re.IGNORECASE), "g", "mass"),
    (re.compile(r"grams?(?![A-Za-z])", re.IGNORECASE), "g", "mass"),
    (re.compile(r"g(?![A-Za-z])", re.IGNORECASE), "g", "mass"),
    (re.compile(r"กก\.?", re.IGNORECASE), "kg", "mass"),
    (re.compile(r"กิโลกรัม", re.IGNORECASE), "kg", "mass"),
    (re.compile(r"kilograms?(?![A-Za-z])", re.IGNORECASE), "kg", "mass"),
    (re.compile(r"kg(?![A-Za-z])", re.IGNORECASE), "kg", "mass"),
    (re.compile(r"lbs?(?![A-Za-z])", re.IGNORECASE), "lb", "mass"),
    (re.compile(r"ounces?(?![A-Za-z])|oz(?![A-Za-z])", re.IGNORECASE), "oz", "mass"),
    (re.compile(r"บาท", re.IGNORECASE), "THB", "currency"),
    (re.compile(r"THB(?![A-Za-z])", re.IGNORECASE), "THB", "currency"),
    (re.compile(r"฿"), "THB", "currency"),
    (re.compile(r"US(?![A-Za-z])", re.IGNORECASE), "US", "shoe_size_us"),
    (re.compile(r"UK(?![A-Za-z])", re.IGNORECASE), "UK", "shoe_size_uk"),
    (re.compile(r"EU(?![A-Za-z])", re.IGNORECASE), "EU", "shoe_size_eu"),
    (re.compile(r"km(?![A-Za-z])", re.IGNORECASE), "km", "distance"),
    (re.compile(r"กิโลเมตร", re.IGNORECASE), "km", "distance"),
    (re.compile(r"กม\.?", re.IGNORECASE), "km", "distance"),
    (re.compile(r"kilomet(?:er|re)s?(?![A-Za-z])", re.IGNORECASE), "km", "distance"),
    (re.compile(r"miles?(?![A-Za-z])|ไมล์", re.IGNORECASE), "mi", "distance"),
    (re.compile(r"m(?![A-Za-z])|เมตร|ม\.?", re.IGNORECASE), "m", "distance"),
    (re.compile(r"%"), "%", "percentage"),
    (re.compile(r"hours?|hrs?|hr(?![A-Za-z])|ชั่วโมง|ชม\.?", re.IGNORECASE), "h", "time"),
    (re.compile(r"minutes?|mins?|min(?![A-Za-z])|นาที", re.IGNORECASE), "min", "time"),
    (re.compile(r"seconds?|secs?|sec(?![A-Za-z])|วินาที", re.IGNORECASE), "s", "time"),
)

_PREFIX_RE = re.compile(r"(?:฿|THB|US|UK|EU|บาท)\s*$", re.IGNORECASE)

# Context is intentionally broad enough for mixed Thai/English transcript text,
# but matching is restricted to a local window around each number.
_CONTEXT_PATTERNS: dict[str, tuple[Pattern[str], ...]] = {
    "stack_drop": (
        re.compile(r"stack\s*(?:/|และ|and)?\s*drop|stack\s*height|drop\s*height", re.IGNORECASE),
        re.compile(r"สแต็ก|ดรอป|ความสูงพื้น|ความหนาพื้น|พื้น(?:หนา|สูง)|มิดโซล|midsole", re.IGNORECASE),
    ),
    "shoe_size": (
        re.compile(r"\bshoe\s*size\b|\bsize\b|ไซ(?:ส์|ซ์)|เบอร์รองเท้า|ขนาดรองเท้า", re.IGNORECASE),
        re.compile(r"\b(?:US|UK|EU)\b", re.IGNORECASE),
    ),
    "shoe_length": (
        re.compile(r"\b(?:shoe|foot|insole|outsole)\s+length\b|\b(?:foot|shoe)\b", re.IGNORECASE),
        re.compile(r"ความยาว(?:เท้า|รองเท้า)?|รองเท้า|เท้า|ความยาว|หน้าเท้า|ปลายเท้า|ยาว", re.IGNORECASE),
    ),
    "weight": (
        re.compile(r"\bweight\b|\b(?:body\s*)?mass\b|\bgrams?\b|\bkilograms?\b|\blbs?\b|\boz\b", re.IGNORECASE),
        re.compile(r"น้ำหนัก|กรัม|กิโลกรัม|กิโล\b", re.IGNORECASE),
    ),
    "price": (
        re.compile(r"\bprice\b|\bcost\b|\bpriced\b|\bthb\b|\bbudget\b", re.IGNORECASE),
        re.compile(r"ราคา|บาท|ขาย|ซื้อ|฿", re.IGNORECASE),
    ),
    "pace": (
        re.compile(r"\bpace\b|\bmin(?:ute)?s?\s*/\s*(?:km|mile)\b|\bper\s*(?:km|mile)\b|/km\b", re.IGNORECASE),
        re.compile(r"เพซ|นาทีต่อ(?:กิโล|กม)|ต่อกิโล|ต่อนาที", re.IGNORECASE),
    ),
    "elapsed_time": (
        re.compile(r"\belapsed\b|\brace\s*time\b|\bfinish(?:ing)?\s*time\b|\btime\b|\bhours?\b|\bminutes?\b", re.IGNORECASE),
        re.compile(r"เวลา(?:แข่ง|จบ|รวม)?|ชั่วโมง|นาที|ชม\.?|มาราธอน|วิ่ง", re.IGNORECASE),
    ),
    "distance": (
        re.compile(r"\bdistance\b|\bkilomet(?:er|re)s?\b|\bmiles?\b|\bkm\b", re.IGNORECASE),
        re.compile(r"ระยะทาง|กิโลเมตร|กิโล\b|ไมล์|กม\.?", re.IGNORECASE),
    ),
    "model_version": (
        re.compile(r"\bmodel\b|\bversion\b|\bver\.?\b|\bgeneration\b|\bseries\b|\bv\s*", re.IGNORECASE),
        re.compile(r"รุ่น|เจน(?:เนอเรชั่น)?|เวอร์ชัน|ซีรีส์", re.IGNORECASE),
    ),
    "percentage": (
        re.compile(r"%|\bpercent(?:age)?\b", re.IGNORECASE),
        re.compile(r"เปอร์เซ็นต์", re.IGNORECASE),
    ),
}
_CONTEXT_PRIORITY = {
    "stack_drop": 0,
    "shoe_size": 1,
    "shoe_length": 2,
    "weight": 3,
    "price": 4,
    "pace": 5,
    "elapsed_time": 6,
    "distance": 7,
    "model_version": 8,
    "percentage": 9,
}
_CONTEXT_RADIUS = 80


def _nfkc_casefold(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _clock_seconds(value: str) -> Decimal:
    parts = value.split(":")
    try:
        values = [Decimal(part) for part in parts]
    except InvalidOperation as exc:
        raise ValueError(f"invalid clock value: {value!r}") from exc
    if len(values) == 2:
        minutes, seconds = values
        return minutes * Decimal(60) + seconds
    if len(values) == 3:
        hours, minutes, seconds = values
        return hours * Decimal(3600) + minutes * Decimal(60) + seconds
    raise ValueError(f"invalid clock value: {value!r}")


def _match_suffix_unit(text: str, position: int) -> _UnitMatch | None:
    """Find a known unit immediately after a numeric token."""

    # A short whitespace allowance handles both ``265 mm`` and ``265มม.`` while
    # preventing a distant word in a long sentence from becoming a unit.
    suffix = text[position : position + 64]
    spaces = re.match(r"\s{0,8}", suffix)
    if spaces is None:
        return None
    token_offset = spaces.end()
    token_text = suffix[token_offset:]
    for pattern, unit, dimension in _UNIT_SPECS:
        match = pattern.match(token_text)
        if match is None:
            continue
        token_start = position + token_offset
        return _UnitMatch(unit, dimension, token_start, token_start + match.end())
    return None


def _match_prefix_unit(text: str, position: int) -> tuple[str, int, int] | None:
    """Find currency or shoe-system units immediately before a number."""

    prefix_start = max(0, position - 12)
    before = text[prefix_start:position]
    match = _PREFIX_RE.search(before)
    if match is None:
        return None
    absolute_start = prefix_start + match.start()
    token = text[absolute_start:position].strip()
    # Do not treat the final letters of an ordinary word as a prefix unit.
    if token and token[-1].isalpha() and absolute_start > 0 and text[absolute_start - 1].isalnum():
        return None
    canonical = token.upper() if token.upper() in {"THB", "US", "UK", "EU"} else ("THB" if token in {"฿", "บาท"} else None)
    if canonical is None:
        return None
    return canonical, absolute_start, position


def _inside_any(start: int, end: int, spans: Sequence[tuple[int, int]]) -> bool:
    return any(start >= span_start and end <= span_end for span_start, span_end in spans)


def _nearest_context_kind(text: str, start: int, end: int) -> str | None:
    window_start = max(0, start - _CONTEXT_RADIUS)
    window_end = min(len(text), end + _CONTEXT_RADIUS)
    window = text[window_start:window_end]
    best: tuple[int, int, str] | None = None
    for kind, patterns in _CONTEXT_PATTERNS.items():
        for pattern in patterns:
            for match in pattern.finditer(window):
                match_start = window_start + match.start()
                match_end = window_start + match.end()
                distance = max(start - match_end, match_start - end, 0)
                if distance > _CONTEXT_RADIUS:
                    continue
                # Lower distance wins; priority makes ties deterministic.
                rank = (distance, _CONTEXT_PRIORITY[kind], kind)
                if best is None or rank < best:
                    best = rank
    return best[2] if best is not None else None


def _classify_kind(
    text: str,
    start: int,
    end: int,
    unit: str | None,
    *,
    is_time: bool = False,
) -> str:
    context_kind = _nearest_context_kind(text, start, end)

    if is_time:
        return "pace" if context_kind == "pace" or unit in {"s/km", "min/km"} else "elapsed_time"
    if unit in {"US", "UK", "EU"}:
        return "shoe_size"
    if unit == "THB":
        return "price"
    if unit in {"g", "kg", "lb", "oz"}:
        return "weight"
    if unit == "%":
        return "percentage"
    if unit in {"km", "mi"}:
        return "pace" if context_kind == "pace" else "distance"
    if unit in {"h", "min", "s"}:
        return "pace" if context_kind == "pace" else "elapsed_time"
    if unit in {"s/km", "min/km"}:
        return "pace"
    if unit in {"mm", "cm", "m"}:
        if context_kind in {"stack_drop", "shoe_length"}:
            return context_kind
        if context_kind == "shoe_size":
            window = text[max(0, start - _CONTEXT_RADIUS): min(len(text), end + _CONTEXT_RADIUS)]
            if any(pattern.search(window) for pattern in _CONTEXT_PATTERNS["shoe_length"]):
                return "shoe_length"
        # A naked unit without a nearby semantic label is intentionally low-risk.
        return "numeric"
    if context_kind is not None:
        return context_kind
    return "numeric"


def _make_token(
    text: str,
    start: int,
    end: int,
    value: Decimal,
    value_end: Decimal | None = None,
    *,
    is_time: bool = False,
) -> _Token:
    prefix = None if is_time else _match_prefix_unit(text, start)
    unit_match = _match_suffix_unit(text, end)
    raw_start = start
    unit: str | None = None
    display_unit: str | None = None
    token_end = end
    if prefix is not None:
        unit, raw_start, _ = prefix
        display_unit = text[raw_start:start].strip()
    if unit_match is not None:
        # A suffix is authoritative when a malformed expression has both forms;
        # ordinary well-formed expressions have one or the other.
        unit = unit_match.unit
        display_unit = text[unit_match.token_start : unit_match.end]
        token_end = unit_match.end
    return _Token(
        start=start,
        end=token_end,
        value=value,
        value_end=value_end,
        unit=unit,
        display_unit=display_unit,
        raw_start=raw_start,
        is_time=is_time,
    )


def _apply_slash_groups(tokens: list[_Token], text: str) -> None:
    """Propagate a trailing unit through expressions such as 38/30/8 mm."""

    ordinary = [token for token in tokens if not token.is_time]
    group_number = 0
    index = 0
    while index < len(ordinary):
        run = [ordinary[index]]
        cursor = index + 1
        while cursor < len(ordinary):
            gap = text[run[-1].end : ordinary[cursor].start]
            if re.fullmatch(r"\s*/\s*", gap) is None:
                break
            run.append(ordinary[cursor])
            cursor += 1
        if len(run) >= 2:
            trailing = run[-1]
            if trailing.unit is not None:
                group_number += 1
                for token in run:
                    token.sequence_group = group_number
                    if token.unit is None:
                        token.unit = trailing.unit
                        token.display_unit = trailing.display_unit
        index = cursor


def _tokenize(text: str) -> list[_Token]:
    occupied: list[tuple[int, int]] = []
    tokens: list[_Token] = []

    for match in _TIME_RANGE_RE.finditer(text):
        left = match.group("left")
        right = match.group("right")
        try:
            value = _clock_seconds(left)
            value_end = _clock_seconds(right)
        except ValueError:
            continue
        token = _make_token(text, match.start(), match.end(), value, value_end, is_time=True)
        tokens.append(token)
        occupied.append((match.start(), match.end()))

    for match in _TIME_RE.finditer(text):
        if _inside_any(match.start(), match.end(), occupied):
            continue
        try:
            value = _clock_seconds(match.group("clock"))
        except ValueError:
            continue
        tokens.append(_make_token(text, match.start(), match.end(), value, is_time=True))
        occupied.append((match.start(), match.end()))

    for match in _NUMBER_RE.finditer(text):
        if _inside_any(match.start(), match.end(), occupied):
            continue
        raw_number = match.group("number")
        try:
            value = _as_decimal(raw_number.replace(",", ""))
        except ValueError:
            continue
        tokens.append(_make_token(text, match.start(), match.end(), value))

    tokens.sort(key=lambda token: (token.start, token.end))
    _apply_slash_groups(tokens, text)
    return tokens


def extract_numeric_candidates(text: str, source: str = "unknown") -> list[NumericCandidate]:
    """Extract Arabic-digit numeric candidates from ``text`` deterministically.

    The returned records retain literal raw spelling and display-unit spelling.
    Values are Decimal internally, and each known unit receives an explicit
    dimension.  Context classification is deliberately conservative: only a
    nearby Thai/English semantic cue promotes a candidate to high risk.
    """

    if text is None:
        return []
    if not isinstance(text, str):
        text = str(text)
    if not text:
        return []

    candidates: list[NumericCandidate] = []
    for token in _tokenize(text):
        kind = _classify_kind(text, token.start, token.end, token.unit, is_time=token.is_time)
        # A clock value has a canonical comparison unit while retaining its
        # original ``mm:ss`` (or ``h:mm:ss``) in raw/display text.
        unit = token.unit
        if token.is_time and unit is None:
            unit = "s/km" if kind == "pace" else "s"
        dimension = _dimension_for_unit(unit, kind)
        if token.is_time and kind == "pace":
            dimension = "pace"
        elif token.is_time:
            dimension = "time"
        candidate = NumericCandidate(
            raw=text[token.raw_start : token.end],
            value=token.value,
            value_end=token.value_end,
            unit=unit,
            kind=kind,
            source=str(source),
            display_unit=token.display_unit,
            risk=_risk_for_kind(kind),
            dimension=dimension,
            start=token.raw_start,
            end=token.end,
            sequence_group=token.sequence_group,
        )
        candidates.append(candidate)
    return candidates


def _candidate_value(candidate: Any, key: str, default: Any = None) -> Any:
    if isinstance(candidate, Mapping):
        return candidate.get(key, default)
    return getattr(candidate, key, default)


def _coerce_candidate(candidate: Any) -> NumericCandidate:
    if isinstance(candidate, NumericCandidate):
        return candidate
    value = _candidate_value(candidate, "value")
    if value is None:
        raise TypeError(f"candidate has no value: {candidate!r}")
    return NumericCandidate(
        raw=str(_candidate_value(candidate, "raw", value)),
        value=value,
        value_end=_candidate_value(candidate, "value_end", _candidate_value(candidate, "end_value")),
        unit=_candidate_value(candidate, "unit"),
        kind=str(_candidate_value(candidate, "kind", "numeric")),
        source=str(_candidate_value(candidate, "source", "unknown")),
        display_unit=_candidate_value(candidate, "display_unit"),
        risk=_candidate_value(candidate, "risk"),
        dimension=_candidate_value(candidate, "dimension"),
    )


def _candidate_list(value: Any) -> list[NumericCandidate]:
    if value is None:
        return []
    if isinstance(value, NumericCandidate):
        return [value]
    if isinstance(value, Mapping) and "value" in value:
        return [_coerce_candidate(value)]
    if isinstance(value, (str, bytes)):
        return []
    if isinstance(value, Iterable):
        return [_coerce_candidate(item) for item in value]
    return [_coerce_candidate(value)]


def _semantic_compatible(left: NumericCandidate, right: NumericCandidate) -> bool:
    if left.kind == right.kind:
        return True
    if left.kind == "numeric" or right.kind == "numeric":
        # An unclassified unit-bearing number may still be paired with a
        # semantically classified counterpart, but only when dimensions agree.
        return left.dimension is not None and left.dimension == right.dimension
    return False


def _compare_pair(left: NumericCandidate, right: NumericCandidate) -> str:
    if not _semantic_compatible(left, right):
        return "ambiguous"
    if left.dimension != right.dimension:
        return "ambiguous"

    # Unknown/unitless values are comparable only to another unitless value.  In
    # particular, a bare shoe-length 280 is never interpreted as 280 cm.
    if left.unit is None or right.unit is None:
        if left.unit is None and right.unit is None:
            if left.value_end is not None or right.value_end is not None:
                return "agree" if left.value_end == right.value_end and left.value == right.value else "ambiguous"
            return "agree" if left.value == right.value else "conflict"
        return "ambiguous"

    left_info = _UNIT_INFO.get(left.unit)
    right_info = _UNIT_INFO.get(right.unit)
    if left_info is None or right_info is None:
        return "ambiguous"
    if left_info[0] != right_info[0]:
        return "ambiguous"
    # US and UK (and other shoe systems) are not silently converted.  Their unit
    # labels are evidence and must match exactly before values can agree.
    if left_info[0].startswith("shoe_size") and left.unit != right.unit:
        return "ambiguous"

    left_factor = left_info[1]
    right_factor = right_info[1]
    left_start = left.value * left_factor
    right_start = right.value * right_factor
    left_end = left.value_end * left_factor if left.value_end is not None else None
    right_end = right.value_end * right_factor if right.value_end is not None else None

    # A scalar and a range do not establish equivalence; preserving that
    # uncertainty is safer than selecting the scalar or an endpoint.
    if (left_end is None) != (right_end is None):
        return "ambiguous"
    if left_end is not None and right_end is not None:
        return "agree" if left_start == right_start and left_end == right_end else "conflict"
    return "agree" if left_start == right_start else "conflict"


def compare_candidates(left: Any, right: Any) -> str:
    """Compare one candidate or candidate sequences and return a claim status.

    ``agree`` means every paired value is dimensionally equivalent, ``conflict``
    means comparable values differ, ``single_source`` means one side is absent,
    and ``ambiguous`` means dimensions/units/ranges do not establish a safe
    comparison (including multiple candidates with no one-to-one pairing).
    """

    left_candidates = _candidate_list(left)
    right_candidates = _candidate_list(right)
    if not left_candidates and not right_candidates:
        return "ambiguous"
    if not left_candidates or not right_candidates:
        return "single_source"
    if len(left_candidates) != len(right_candidates):
        return "ambiguous"

    statuses = [_compare_pair(a, b) for a, b in zip(left_candidates, right_candidates)]
    if "ambiguous" in statuses:
        return "ambiguous"
    if "conflict" in statuses:
        return "conflict"
    return "agree"


def compare_candidate_details(left: Any, right: Any) -> dict[str, Any]:
    """Return status plus pair-level details for audit-oriented callers."""

    left_candidates = _candidate_list(left)
    right_candidates = _candidate_list(right)
    pair_statuses: list[str] = []
    for index in range(min(len(left_candidates), len(right_candidates))):
        pair_statuses.append(_compare_pair(left_candidates[index], right_candidates[index]))
    return {
        "status": compare_candidates(left_candidates, right_candidates),
        "pair_statuses": pair_statuses,
        "left_count": len(left_candidates),
        "right_count": len(right_candidates),
    }


def _same_group_kind(left: NumericCandidate, right: NumericCandidate) -> bool:
    if left.kind == right.kind:
        return True
    return (
        (left.kind == "numeric" or right.kind == "numeric")
        and left.dimension is not None
        and left.dimension == right.dimension
    )


def _group_candidates(candidates: Sequence[NumericCandidate], text: str) -> list[_CandidateGroup]:
    """Group slash triples and explicit alternatives without losing ordering."""

    ordered = sorted(candidates, key=lambda item: (item.start, item.end, item.raw))
    groups: list[_CandidateGroup] = []
    for candidate in ordered:
        if not groups:
            groups.append(_CandidateGroup([candidate]))
            continue
        current = groups[-1]
        previous = current.candidates[-1]
        if candidate.sequence_group is not None and candidate.sequence_group == previous.sequence_group:
            current.candidates.append(candidate)
            continue

        gap_start = max(previous.end, 0)
        gap_end = max(candidate.start, gap_start)
        gap = text[gap_start:gap_end]
        normalized_gap = _nfkc_casefold(gap)
        # stack/drop often appears as ``stack 38 mm drop 8 mm`` rather than a
        # slash triple.  Keep nearby values as one claim.  Shoe-system pairs such
        # as US/UK are similarly one semantic claim when tightly written.
        nearby_special = (
            previous.kind == candidate.kind == "stack_drop"
            or previous.kind == candidate.kind == "shoe_size"
        ) and len(gap) <= 24
        alternative = bool(re.search(r"\b(?:or|either)\b|หรือ|หรือว่า", normalized_gap, re.IGNORECASE))
        if _same_group_kind(previous, candidate) and (nearby_special or alternative):
            current.candidates.append(candidate)
            current.ambiguous = current.ambiguous or alternative
        else:
            groups.append(_CandidateGroup([candidate]))
    return groups


def _groups_compatible(left: _CandidateGroup, right: _CandidateGroup) -> bool:
    if not left.candidates or not right.candidates:
        return False
    for candidate_left in left.candidates:
        for candidate_right in right.candidates:
            if _semantic_compatible(candidate_left, candidate_right):
                return True
    return False


def _claim_id(aligned_segment_id: str | int, index: int) -> str:
    return f"{aligned_segment_id}:numeric:{index}"


def extract_numeric_claims(
    aligned_id: str | int,
    youtube_text: str | None,
    whisper_text: str | None,
) -> list[NumericClaim]:
    """Extract and pair numeric evidence from one aligned segment.

    Pairing is stable by semantic kind and source order.  Unmatched values become
    explicit ``single_source`` claims.  The function never chooses one source's
    value and repeats complete aligned excerpts on each claim for provenance.
    """

    youtube = "" if youtube_text is None else str(youtube_text)
    whisper = "" if whisper_text is None else str(whisper_text)
    youtube_candidates = extract_numeric_candidates(youtube, source="youtube")
    whisper_candidates = extract_numeric_candidates(whisper, source="whisper")
    youtube_groups = _group_candidates(youtube_candidates, youtube)
    whisper_groups = _group_candidates(whisper_candidates, whisper)

    paired: list[tuple[_CandidateGroup | None, _CandidateGroup | None, int]] = []
    used_whisper: set[int] = set()
    # Match each YouTube group to the first semantically compatible Whisper group;
    # source-order tie-breaking is deterministic and handles one-to-many groups.
    for youtube_index, youtube_group in enumerate(youtube_groups):
        match_index: int | None = None
        for whisper_index, whisper_group in enumerate(whisper_groups):
            if whisper_index in used_whisper:
                continue
            if _groups_compatible(youtube_group, whisper_group):
                match_index = whisper_index
                break
        if match_index is None:
            paired.append((youtube_group, None, youtube_index))
        else:
            used_whisper.add(match_index)
            paired.append((youtube_group, whisper_groups[match_index], youtube_index))

    for whisper_index, whisper_group in enumerate(whisper_groups):
        if whisper_index not in used_whisper:
            paired.append((None, whisper_group, len(paired)))

    # Sort by the earliest source span, putting a matched claim at the YouTube
    # position and a Whisper-only claim at its Whisper position relative to others.
    def paired_position(item: tuple[_CandidateGroup | None, _CandidateGroup | None, int]) -> tuple[int, int]:
        youtube_group, whisper_group, original = item
        positions = [
            group.candidates[0].start
            for group in (youtube_group, whisper_group)
            if group is not None and group.candidates
        ]
        return (min(positions) if positions else 10**12, original)

    paired.sort(key=paired_position)
    claims: list[NumericClaim] = []
    for index, (youtube_group, whisper_group, _) in enumerate(paired):
        left = youtube_group.candidates if youtube_group is not None else []
        right = whisper_group.candidates if whisper_group is not None else []
        if youtube_group is None or whisper_group is None:
            status = "single_source"
        elif youtube_group.ambiguous or whisper_group.ambiguous:
            status = "ambiguous"
        else:
            status = compare_candidates(left, right)
        claims.append(
            NumericClaim(
                id=_claim_id(aligned_id, index),
                aligned_segment_id=aligned_id,
                youtube_excerpt=youtube,
                whisper_excerpt=whisper,
                youtube_candidates=tuple(left),
                whisper_candidates=tuple(right),
                status=status,
            )
        )
    return claims


def candidate_to_dict(candidate: NumericCandidate | Mapping[str, Any]) -> dict[str, Any]:
    """Serialize a candidate without requiring callers to know its concrete type."""

    return _coerce_candidate(candidate).to_dict()


def claim_to_dict(claim: NumericClaim | Mapping[str, Any]) -> dict[str, Any]:
    """Serialize a claim and nested candidates to deterministic plain data."""

    if isinstance(claim, NumericClaim):
        return claim.to_dict()
    if isinstance(claim, Mapping):
        result = dict(claim)
        result["youtube_candidates"] = [candidate_to_dict(item) for item in result.get("youtube_candidates", ())]
        result["whisper_candidates"] = [candidate_to_dict(item) for item in result.get("whisper_candidates", ())]
        return result
    raise TypeError(f"unsupported numeric claim: {claim!r}")


__all__ = [
    "HIGH_RISK_KINDS",
    "NUMERIC_KINDS",
    "NumericCandidate",
    "NumericClaim",
    "candidate_to_dict",
    "claim_to_dict",
    "compare_candidate_details",
    "compare_candidates",
    "extract_numeric_candidates",
    "extract_numeric_claims",
]
