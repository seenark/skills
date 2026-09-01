"""Strict, deterministic models and file helpers for transcript artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, TypeVar
import hashlib
import json
import math
import os
import re
import tempfile

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from typing_extensions import Annotated

SCHEMA_VERSION = "1.0"
ALIGNMENT_ALGORITHM_VERSION = "1.0"
STAGE_VERSIONS = {
    "ingest": "1.0",
    "transcribe": "1.0",
    "align": ALIGNMENT_ALGORITHM_VERSION,
    "reconcile": "1.0",
    "finalize": "1.0",
    "validate": "1.0",
}

READY = "TRANSCRIPT_READY"
READY_WITH_WARNINGS = "TRANSCRIPT_READY_WITH_WARNINGS"
NOT_READY = "TRANSCRIPT_NOT_READY"
READINESS_STATES = (READY, READY_WITH_WARNINGS, NOT_READY)


def _seconds(value: Any) -> float:
    if isinstance(value, bool):
        raise TypeError("seconds must be numeric, not bool")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise TypeError("seconds must be numeric") from exc
    if not math.isfinite(result) or result < 0:
        raise ValueError("seconds must be finite and non-negative")
    return result


def _probability(value: Any) -> float:
    if isinstance(value, bool):
        raise TypeError("probability must be numeric, not bool")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise TypeError("probability must be numeric") from exc
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError("probability must be finite and in [0, 1]")
    return result


def _identifier(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("segment ids must be integers")
    if value < 0:
        raise ValueError("segment ids must be non-negative")
    return value


def _nonempty(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("value must be a non-empty string")
    return value


Seconds = Annotated[float, BeforeValidator(_seconds)]
Probability = Annotated[float, BeforeValidator(_probability)]
SegmentId = Annotated[int, BeforeValidator(_identifier)]


class StrictModel(BaseModel):
    """Base model whose serialized shape is part of the artifact contract."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        validate_default=True,
        populate_by_name=True,
    )


class TimedModel(StrictModel):
    start: Seconds
    end: Seconds

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class SourceWord(TimedModel):
    word: str
    probability: Probability | None = None


class WhisperWord(StrictModel):
    word: str
    start: Seconds | None = None
    end: Seconds | None = None
    probability: Probability | None = None

    @model_validator(mode="after")
    def valid_optional_range(self):
        if (self.start is None) != (self.end is None):
            raise ValueError("Whisper word start and end must be supplied together")
        if self.start is not None and self.end is not None and self.end < self.start:
            raise ValueError("Whisper word end must not precede start")
        return self




class SourceSegment(TimedModel):
    id: SegmentId
    text: str
    words: list[SourceWord] = Field(default_factory=list)
    raw_text: str | None = None
    start_timestamp: str | None = None
    end_timestamp: str | None = None
    identifier: str | None = None
    normalized_text: str | None = None
    deduplicated: bool = False

    @field_validator("words")
    @classmethod
    def unique_word_ranges(cls, value: list[SourceWord]) -> list[SourceWord]:
        return value


class WhisperSegment(TimedModel):
    id: SegmentId
    text: str
    words: list[WhisperWord] = Field(default_factory=list)
    avg_logprob: float | None = None
    no_speech_prob: Probability | None = None
    temperature: float | None = None
    compression_ratio: float | None = None
    probability: Probability | None = None

class CaptionTrack(StrictModel):
    language: str
    kind: Literal["manual", "auto"]
    ext: str = "vtt"
    url: str | None = None
    name: str | None = None
    format_index: int | None = None


class NativeAudio(StrictModel):
    path: str
    extension: str
    container: str | None = None
    codec: str | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int | None = Field(default=None, ge=0)
    command: list[str] = Field(default_factory=list)
    reused: bool = False
    decoded_path: str | None = None
    decoded_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    decode_method: Literal["native", "transcoded"] = "native"
    transcode_reason: str | None = None
    transcode_command: list[str] = Field(default_factory=list)
    ffprobe: dict[str, Any] | None = None
    transcode: dict[str, Any] | None = None
    format: dict[str, Any] | None = None


class Metadata(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    canonical_url: str
    title: str | None = None
    duration: Seconds | None = None
    extractor: str | None = None
    requested_language: str | None = None
    caption_tracks: list[dict[str, Any]] = Field(default_factory=list)
    selected_caption: dict[str, Any] | None = None
    selection_rationale: str | dict[str, Any] = ""
    native_audio: NativeAudio | None = None
    decoded_audio: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    extractor_failure: dict[str, Any] | None = None
    source_metadata_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    extractor_metadata: dict[str, Any] = Field(default_factory=dict)
    available_caption_tracks: list[dict[str, Any]] = Field(default_factory=list)
    selected_caption_track: dict[str, Any] | None = None
    caption_selection_rationale: dict[str, Any] | None = None
    caption: dict[str, Any] | None = None
    caption_path: str | None = None
    caption_error: dict[str, Any] | None = None
    approved_risk_resolutions: list[dict[str, Any]] = Field(default_factory=list)


class WhisperArtifact(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    language: str
    model: str
    device: str
    compute_type: str
    word_timestamps: bool = True
    vad_filter: bool = True
    beam_size: int = Field(default=5, ge=1)
    audio_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    decoded_audio_path: str | None = None
    audio_path: str | None = None
    decoded_audio_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    model_size_or_path: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    info: dict[str, Any] | None = None
    segments: list[WhisperSegment]
    warnings: list[str] = Field(default_factory=list)

    @field_validator("segments")
    @classmethod
    def unique_ids(cls, value: list[WhisperSegment]) -> list[WhisperSegment]:
        _assert_unique([item.id for item in value], "Whisper segment")
        return value


class NumericCandidate(StrictModel):
    raw: str
    value: float
    unit: str | None = None
    kind: str = "numeric"
    source: Literal["youtube", "whisper", "unknown"] = "unknown"
    display_unit: str | None = None
    dimension: str | None = None
    risk: Literal["high", "low"] = "low"
    normalized_value: float | None = None
    value_end: float | None = None
    start: int | None = None
    end: int | None = None
    sequence_group: int | None = None

    @field_validator("value", "normalized_value")
    @classmethod
    def finite_values(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if not math.isfinite(float(value)):
            raise ValueError("numeric candidate values must be finite")
        return float(value)


class NumericClaim(StrictModel):
    id: str
    aligned_segment_id: SegmentId
    youtube_excerpt: str | None = None
    whisper_excerpt: str | None = None
    youtube_candidates: list[NumericCandidate] = Field(default_factory=list)
    whisper_candidates: list[NumericCandidate] = Field(default_factory=list)
    status: Literal["agree", "single_source", "conflict", "ambiguous"]
    high_risk: bool = False
    inspected: bool = False

    @model_validator(mode="after")
    def derive_risk(self):
        if not self.high_risk:
            candidates = [*self.youtube_candidates, *self.whisper_candidates]
            object.__setattr__(
                self,
                "high_risk",
                any(
                    candidate.risk == "high" or candidate.kind != "numeric"
                    for candidate in candidates
                ),
            )
        return self


class AlignedSegment(TimedModel):
    id: SegmentId
    youtube_segment_ids: list[SegmentId] = Field(default_factory=list)
    whisper_segment_ids: list[SegmentId] = Field(default_factory=list)
    youtube_texts: list[str] = Field(default_factory=list)
    whisper_texts: list[str] = Field(default_factory=list)
    youtube: str = ""
    whisper: str = ""
    agreement: Probability
    flags: list[str] = Field(default_factory=list)
    numeric_claims: list[NumericClaim] = Field(default_factory=list)
    youtube_segments: list[SourceSegment] = Field(default_factory=list)
    whisper_segments: list[WhisperSegment] = Field(default_factory=list)

    @model_validator(mode="after")
    def source_ids_match_payload(self):
        if self.youtube_segments and [s.id for s in self.youtube_segments] != self.youtube_segment_ids:
            raise ValueError("youtube source ids do not match youtube_segments")
        if self.whisper_segments and [s.id for s in self.whisper_segments] != self.whisper_segment_ids:
            raise ValueError("whisper source ids do not match whisper_segments")
        return self

    @field_validator("youtube_segment_ids", "whisper_segment_ids")
    @classmethod
    def unique_source_ids(cls, value: list[int]) -> list[int]:
        _assert_unique(value, "aligned source")
        return value


class AlignmentArtifact(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    algorithm_version: str = ALIGNMENT_ALGORITHM_VERSION
    caption_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    whisper_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    offset_seconds: float = 0.0
    source_mode: Literal["both", "whisper_only"] = "both"
    segments: list[AlignedSegment]
    warnings: list[str] = Field(default_factory=list)

    @field_validator("offset_seconds")
    @classmethod
    def finite_offset(cls, value: float) -> float:
        if not math.isfinite(float(value)):
            raise ValueError("offset must be finite")
        return float(value)

    @field_validator("segments")
    @classmethod
    def unique_aligned_ids(cls, value: list[AlignedSegment]) -> list[AlignedSegment]:
        _assert_unique([item.id for item in value], "aligned")
        return value


class Correction(StrictModel):
    from_: str = Field(alias="from")
    to: str
    type: str
    source: str

    @field_validator("from_", "to", "type", "source")
    @classmethod
    def nonempty_fields(cls, value: str) -> str:
        return _nonempty(value)


class DecisionCandidate(StrictModel):
    text: str | None = None
    raw: str | None = None
    value: float | None = None
    unit: str | None = None
    display_unit: str | None = None
    source: str | None = None
    kind: str | None = None
    numeric_claim_id: str | None = None

    @model_validator(mode="after")
    def has_candidate_content(self):
        if not any(value not in (None, "") for value in (self.text, self.raw, self.value)):
            raise ValueError("candidate must contain text, raw, or value")
        return self


class RiskResolution(StrictModel):
    numeric_claim_id: str
    method: Literal["independent_source", "human_review"]
    evidence: str
    reviewer: str | None = None

    @model_validator(mode="after")
    def review_has_reviewer(self):
        if self.method == "human_review" and not self.reviewer:
            raise ValueError("human_review risk resolutions require reviewer")
        if not self.evidence.strip():
            raise ValueError("risk resolution evidence is required")
        return self


DecisionCandidateValue = str | DecisionCandidate


class ReconciliationDecision(StrictModel):
    id: SegmentId
    text: str
    status: Literal["exact", "normalized", "corrected", "uncertain"]
    confidence: Literal["high", "medium", "low"]
    corrections: list[Correction] = Field(default_factory=list)
    candidates: list[DecisionCandidateValue] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    readable_group: int = Field(ge=0)
    heading: str | None = None
    paragraph_break_before: bool = False
    paragraph_break_after: bool = False
    paragraph_break: bool = False
    risk_resolutions: list[RiskResolution] = Field(default_factory=list)


class ReconciliationResult(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    input_hashes: dict[str, str]
    decisions: list[ReconciliationDecision]

    @field_validator("input_hashes")
    @classmethod
    def valid_hashes(cls, value: dict[str, str]) -> dict[str, str]:
        for key, digest in value.items():
            if not isinstance(key, str) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"invalid input hash for {key!r}")
        return value

    @field_validator("decisions")
    @classmethod
    def unique_decisions(cls, value: list[ReconciliationDecision]) -> list[ReconciliationDecision]:
        _assert_unique([item.id for item in value], "reconciliation decision")
        return value


class CanonicalSources(StrictModel):
    youtube: list[SourceSegment] = Field(default_factory=list)
    whisper: list[WhisperSegment] = Field(default_factory=list)


class CanonicalSegment(TimedModel):
    id: SegmentId
    text: str
    sources: CanonicalSources
    flags: list[str] = Field(default_factory=list)
    numeric_claims: list[NumericClaim] = Field(default_factory=list)
    readable_group: int = Field(ge=0)


class CanonicalTranscript(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    source_mode: Literal["both", "whisper_only"]
    segments: list[CanonicalSegment]

    @field_validator("segments")
    @classmethod
    def unique_canonical_ids(cls, value: list[CanonicalSegment]) -> list[CanonicalSegment]:
        _assert_unique([item.id for item in value], "canonical")
        return value


class StageRecord(StrictModel):
    name: str
    version: str
    status: Literal["pending", "running", "success", "failed"]
    config: dict[str, Any] = Field(default_factory=dict)
    input_hashes: dict[str, str] = Field(default_factory=dict)
    output_hashes: dict[str, str] = Field(default_factory=dict)
    started_at: str | None = None
    ended_at: str | None = None
    error: dict[str, Any] | None = None


class Manifest(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    canonical_url: str
    settings: dict[str, Any] = Field(default_factory=dict)
    stages: dict[str, StageRecord] = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)
    updated_at: str | None = None


class AuditArtifact(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    input_hashes: dict[str, str] = Field(default_factory=dict)
    source_settings: dict[str, Any] = Field(default_factory=dict)
    decisions: list[dict[str, Any]] = Field(default_factory=list)
    corrections: list[dict[str, Any]] = Field(default_factory=list)
    numeric_claims: list[dict[str, Any]] = Field(default_factory=list)
    uncertainties: list[dict[str, Any]] = Field(default_factory=list)
    coverage: dict[str, Any] = Field(default_factory=dict)
    validation: dict[str, Any] | None = None


class QualityRule(StrictModel):
    name: str
    passed: bool
    severity: Literal["hard", "warning"]
    detail: str = ""


class QualityGate(StrictModel):
    schema_version: str = SCHEMA_VERSION
    video_id: str = Field(pattern=r"^[A-Za-z0-9_-]{11}$")
    config_key: str = Field(pattern=r"^[0-9a-f]{16}$")
    reconciliation_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    canonical_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    readable_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    audit_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    state: Literal["TRANSCRIPT_READY", "TRANSCRIPT_READY_WITH_WARNINGS", "TRANSCRIPT_NOT_READY"]
    rules: list[QualityRule] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ArtifactError(RuntimeError):
    """Raised when an artifact cannot be loaded or violates its contract."""


def _assert_unique(values: Sequence[int], label: str) -> None:
    if len(set(values)) != len(values):
        raise ValueError(f"{label} ids must be unique")


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_none=False)
    if isinstance(value, Mapping):
        return {str(key): _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_jsonable(item) for item in value]
    return value


def canonical_json_bytes(value: Any) -> bytes:
    """Serialize JSON deterministically without ASCII escaping or NaN values."""

    return json.dumps(
        _to_jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def model_dump_json_utf8(value: Any) -> str:
    """Pretty deterministic UTF-8 JSON used for committed artifacts."""

    return json.dumps(
        _to_jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    ) + "\n"


def sha256_bytes(value: bytes | bytearray | memoryview) -> str:
    return hashlib.sha256(bytes(value)).hexdigest()


def sha256_file(path: os.PathLike[str] | str, *, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def write_text_atomic(path: os.PathLike[str] | str, text: str) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".partial", dir=destination.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def write_json_atomic(path: os.PathLike[str] | str, value: Any) -> Path:
    return write_text_atomic(path, model_dump_json_utf8(value))


def read_json(path: os.PathLike[str] | str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ArtifactError(f"Unable to read JSON artifact {path}: {exc}") from exc


ModelT = TypeVar("ModelT", bound=BaseModel)


def load_json_model(path: os.PathLike[str] | str, model_type: type[ModelT]) -> ModelT:
    try:
        return model_type.model_validate(read_json(path))
    except ValidationError as exc:
        raise ArtifactError(f"Invalid {model_type.__name__} in {path}: {exc}") from exc


def canonical_config(
    *,
    schema_version: str = SCHEMA_VERSION,
    language: str = "th",
    model: str = "large-v3",
    device: str = "auto",
    compute_type: str = "auto",
    vad_filter: bool = True,
    word_timestamps: bool = True,
    beam_size: int = 5,
    alignment_algorithm_version: str = ALIGNMENT_ALGORITHM_VERSION,
) -> dict[str, Any]:
    return {
        "schema_version": schema_version,
        "language": language,
        "model": model,
        "device": device,
        "compute_type": compute_type,
        "vad_filter": vad_filter,
        "word_timestamps": word_timestamps,
        "beam_size": beam_size,
        "alignment_algorithm_version": alignment_algorithm_version,
    }


def config_key(config: Mapping[str, Any] | None = None, **kwargs: Any) -> str:
    """Return the first 16 hex characters of canonical configuration SHA-256."""

    payload = dict(config or {})
    payload.update(kwargs)
    if not payload:
        payload = canonical_config()
    return sha256_bytes(canonical_json_bytes(payload))[:16]


AlignedArtifact = AlignmentArtifact
WhisperTranscript = WhisperArtifact
Audit = AuditArtifact


__all__ = [
    "AlignedArtifact",
    "ALIGNMENT_ALGORITHM_VERSION",
    "AlignmentArtifact",
    "AlignedSegment",
    "ArtifactError",
    "AuditArtifact",
    "CanonicalSegment",
    "CanonicalSources",
    "CanonicalTranscript",
    "Audit",
    "CaptionTrack",
    "Correction",
    "DecisionCandidate",
    "Manifest",
    "Metadata",
    "NativeAudio",
    "NOT_READY",
    "NumericCandidate",
    "NumericClaim",
    "Probability",
    "QualityGate",
    "QualityRule",
    "READY",
    "READY_WITH_WARNINGS",
    "ReconciliationDecision",
    "ReconciliationResult",
    "RiskResolution",
    "SCHEMA_VERSION",
    "SourceSegment",
    "WhisperTranscript",
    "SourceWord",
    "StageRecord",
    "WhisperArtifact",
    "WhisperSegment",
    "WhisperWord",
    "canonical_config",
    "canonical_json_bytes",
    "config_key",
    "load_json_model",
    "model_dump_json_utf8",
    "read_json",
    "sha256_bytes",
    "sha256_file",
    "write_json_atomic",
    "write_text_atomic",
]
