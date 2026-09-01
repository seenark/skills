"""Local Whisper evidence generation.

The faster-whisper import is intentionally deferred until ``transcribe_audio`` is
called.  Importing this module therefore remains safe in environments that only run
caption, alignment, or validation stages.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"


class TranscriptionError(RuntimeError):
    """A fatal local-ASR failure with enough detail for a resumable manifest."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        stage: str = "transcribe",
        audio_path: os.PathLike[str] | str | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.stage = stage
        self.audio_path = os.fspath(audio_path) if audio_path is not None else None
        self.cause = cause

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "code": self.code,
            "stage": self.stage,
            "message": self.message,
        }
        if self.audio_path is not None:
            result["audio_path"] = self.audio_path
        return result

    def __str__(self) -> str:
        return f"{self.message} [{self.code}]"


StageError = TranscriptionError


def sha256_file(path: os.PathLike[str] | str, *, chunk_size: int = 1024 * 1024) -> str:
    """Hash decoded audio by content for stable transcription caching."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: os.PathLike[str] | str, data: bytes | bytearray | memoryview) -> Path:
    """Atomically publish a completed transcription artifact."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".partial", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(bytes(data))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def atomic_write_json(path: os.PathLike[str] | str, value: Any) -> Path:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        indent=2,
    ).encode("utf-8")
    return atomic_write_bytes(path, encoded + b"\n")


def _number_or_none(value: Any) -> float | int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    # Preserve integer IDs and integer-like values without manufacturing precision.
    if number.is_integer() and isinstance(value, int):
        return int(value)
    return number


def _get(value: Any, name: str, default: Any = None) -> Any:
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


def _as_json_safe(value: Any, *, depth: int = 0) -> Any:
    """Keep optional faster-whisper info useful without leaking arbitrary objects."""

    if depth > 6:
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    if isinstance(value, Mapping):
        return {
            str(key): _as_json_safe(item, depth=depth + 1)
            for key, item in value.items()
            if isinstance(key, (str, int, float, bool))
        }
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [_as_json_safe(item, depth=depth + 1) for item in value]
    # Whisper's TranscriptionInfo is a small attribute object.  Keep public fields
    # only; never call arbitrary methods or repr a large model object.
    attributes = getattr(value, "__dict__", None)
    if isinstance(attributes, Mapping):
        return _as_json_safe(attributes, depth=depth + 1)
    return str(value)


def cuda_is_usable() -> bool:
    """Return whether CTranslate2 reports a usable CUDA runtime/device.

    Importing CTranslate2 is deferred and failures are intentionally interpreted as
    "CUDA unavailable" for ``device='auto'``.  If both CUDA device count and
    supported-compute-type APIs exist, both must agree; this avoids selecting CUDA
    merely because a build was compiled with CUDA support but no driver is usable.
    """

    try:
        ctranslate2 = importlib.import_module("ctranslate2")
    except Exception:
        return False

    count_known = False
    device_count: int | None = None
    count_function = getattr(ctranslate2, "get_cuda_device_count", None)
    if callable(count_function):
        count_known = True
        try:
            device_count = int(count_function())
        except Exception:
            return False
        if device_count <= 0:
            return False

    supported_known = False
    supported: Any = None
    supported_function = getattr(ctranslate2, "get_supported_compute_types", None)
    if callable(supported_function):
        supported_known = True
        try:
            supported = supported_function("cuda")
        except Exception:
            return False
        if not supported:
            return False

    if count_known or supported_known:
        return bool(
            (not count_known or (device_count is not None and device_count > 0))
            and (not supported_known or bool(supported))
        )
    return False


# Public spelling for callers that prefer an is_* predicate.
is_cuda_usable = cuda_is_usable


def resolve_device(device: str | None = "auto") -> str:
    """Resolve ``auto`` to CUDA only when CTranslate2 can actually use it."""

    requested = str(device or "auto").strip().lower()
    if requested == "auto":
        return "cuda" if cuda_is_usable() else "cpu"
    if requested in {"cpu", "cuda"}:
        return requested
    raise TranscriptionError(
        f"Unsupported Whisper device {device!r}; use auto, cpu, or cuda",
        code="invalid_device",
    )


def resolve_compute_type(compute_type: str | None = "auto", *, device: str) -> str:
    """Resolve the deterministic compute default for a resolved device."""

    requested = str(compute_type or "auto").strip().lower()
    if requested == "auto":
        return "float16" if device == "cuda" else "int8"
    if not requested:
        return "float16" if device == "cuda" else "int8"
    return requested


def _load_whisper_model() -> Any:
    """Load WhisperModel only at the runtime boundary."""

    try:
        module = importlib.import_module("faster_whisper")
    except Exception as exc:
        raise TranscriptionError(
            "faster-whisper is required for local transcription",
            code="missing_faster_whisper",
            cause=exc,
        ) from exc
    model_class = getattr(module, "WhisperModel", None)
    if model_class is None:
        raise TranscriptionError(
            "faster-whisper does not expose WhisperModel",
            code="invalid_faster_whisper_installation",
        )
    return model_class


def _segment_to_dict(segment: Any, index: int) -> dict[str, Any]:
    raw_id = _get(segment, "id", index)
    try:
        segment_id = int(raw_id)
    except (TypeError, ValueError):
        segment_id = index
    start = _number_or_none(_get(segment, "start"))
    end = _number_or_none(_get(segment, "end"))
    if start is None or end is None:
        raise TranscriptionError(
            f"Whisper segment {segment_id} has no finite start/end timestamp",
            code="invalid_segment_timestamp",
        )
    if start < 0 or end <= start:
        raise TranscriptionError(
            f"Whisper segment {segment_id} has an invalid time range",
            code="invalid_segment_timestamp",
        )

    words: list[dict[str, Any]] = []
    raw_words = _get(segment, "words", ())
    if raw_words is None:
        raw_words = ()
    try:
        iterator = iter(raw_words)
    except TypeError as exc:
        raise TranscriptionError(
            f"Whisper segment {segment_id} has malformed words",
            code="invalid_word_data",
            cause=exc,
        ) from exc
    for word_index, word in enumerate(iterator):
        word_start = _number_or_none(_get(word, "start"))
        word_end = _number_or_none(_get(word, "end"))
        if word_start is not None and word_end is not None and (
            word_start < 0 or word_end < word_start
        ):
            raise TranscriptionError(
                f"Whisper word {word_index} in segment {segment_id} has an invalid time range",
                code="invalid_word_timestamp",
            )
        words.append(
            {
                "word": str(_get(word, "word", "")),
                "start": word_start,
                "end": word_end,
                "probability": _number_or_none(
                    _get(word, "probability", _get(word, "confidence"))
                ),
            }
        )

    result: dict[str, Any] = {
        "id": segment_id,
        "start": start,
        "end": end,
        "text": str(_get(segment, "text", "")),
        "words": words,
        "avg_logprob": _number_or_none(_get(segment, "avg_logprob")),
        "no_speech_prob": _number_or_none(_get(segment, "no_speech_prob")),
        "compression_ratio": _number_or_none(_get(segment, "compression_ratio")),
        "temperature": _number_or_none(_get(segment, "temperature")),
        "probability": _number_or_none(
            _get(segment, "probability", _get(segment, "confidence"))
        ),
    }
    return result


def _resolve_audio_path(audio: os.PathLike[str] | str | Mapping[str, Any]) -> Path:
    if isinstance(audio, Mapping):
        candidate = audio.get("decoded_audio_path") or audio.get("audio_path")
        decoded = audio.get("decoded_audio")
        if not candidate and isinstance(decoded, Mapping):
            candidate = decoded.get("path")
        if not candidate:
            native = audio.get("native_audio")
            if isinstance(native, Mapping):
                candidate = native.get("path")
        if not candidate:
            raise TranscriptionError(
                "Ingestion result contains no decoded audio path",
                code="missing_audio_path",
            )
        return Path(os.fspath(candidate))
    return Path(os.fspath(audio))


def transcribe_audio(
    audio_path: os.PathLike[str] | str | Mapping[str, Any],
    output_path: os.PathLike[str] | str | None = None,
    *,
    model_size_or_path: str = "large-v3",
    model: str | None = None,
    language: str = "th",
    device: str = "auto",
    compute_type: str = "auto",
    word_timestamps: bool = True,
    vad_filter: bool = True,
    beam_size: int = 5,
    video_id: str | None = None,
    config_key: str | None = None,
    model_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Run faster-whisper and atomically write complete local-ASR evidence.

    ``WhisperModel`` and all optional CUDA checks are loaded lazily.  The returned
    artifact is plain JSON-compatible data so a caller may validate it with its own
    shared Pydantic models before or after writing ``output_path``.
    """

    path = _resolve_audio_path(audio_path)
    if not path.is_file():
        raise TranscriptionError(
            f"Decoded audio file does not exist: {path}",
            code="missing_audio",
            audio_path=path,
        )
    try:
        decoded_audio_hash = sha256_file(path)
    except OSError as exc:
        raise TranscriptionError(
            f"Could not hash decoded audio: {path}",
            code="audio_hash_failed",
            audio_path=path,
            cause=exc,
        ) from exc

    resolved_device = resolve_device(device)
    resolved_compute_type = resolve_compute_type(compute_type, device=resolved_device)
    model_name = str(model or model_size_or_path)
    if not model_name:
        raise TranscriptionError("Whisper model name is empty", code="invalid_model")
    try:
        model_class = model_factory or _load_whisper_model()
        whisper_model = model_class(
            model_size_or_path=model_name,
            device=resolved_device,
            compute_type=resolved_compute_type,
        )
    except TranscriptionError:
        raise
    except Exception as exc:
        raise TranscriptionError(
            f"Could not initialize Whisper model {model_name!r}",
            code="whisper_model_init_failed",
            audio_path=path,
            cause=exc,
        ) from exc

    try:
        transcription = whisper_model.transcribe(
            os.fspath(path),
            language=language,
            word_timestamps=bool(word_timestamps),
            vad_filter=bool(vad_filter),
            beam_size=int(beam_size),
        )
    except Exception as exc:
        raise TranscriptionError(
            "Whisper transcription failed",
            code="whisper_failed",
            audio_path=path,
            cause=exc,
        ) from exc

    if isinstance(transcription, tuple) and len(transcription) == 2:
        raw_segments, info = transcription
    else:
        # Keep compatibility with simple test doubles while still rejecting an
        # unstructured production result rather than silently losing metadata.
        raw_segments, info = transcription, None
    try:
        segment_iterator = iter(raw_segments)
    except TypeError as exc:
        raise TranscriptionError(
            "Whisper returned no iterable segments",
            code="whisper_invalid_result",
            audio_path=path,
            cause=exc,
        ) from exc

    segments: list[dict[str, Any]] = []
    try:
        for index, segment in enumerate(segment_iterator):
            segments.append(_segment_to_dict(segment, index))
    except TranscriptionError as exc:
        if exc.audio_path is None:
            exc.audio_path = os.fspath(path)
        raise
    except Exception as exc:
        raise TranscriptionError(
            "Could not serialize Whisper segments",
            code="whisper_invalid_result",
            audio_path=path,
            cause=exc,
        ) from exc

    if not segments or not any(segment["text"].strip() for segment in segments):
        raise TranscriptionError(
            "Whisper returned an empty transcription",
            code="whisper_empty",
            audio_path=path,
        )

    settings = {
        "model_size_or_path": model_name,
        "language": language,
        "device": resolved_device,
        "compute_type": resolved_compute_type,
        "word_timestamps": bool(word_timestamps),
        "vad_filter": bool(vad_filter),
        "beam_size": int(beam_size),
    }
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
        "config_key": config_key,
        "audio_path": os.fspath(path),
        "audio_sha256": decoded_audio_hash,
        "decoded_audio_sha256": decoded_audio_hash,
        "model": model_name,
        "model_size_or_path": model_name,
        "language": language,
        "device": resolved_device,
        "compute_type": resolved_compute_type,
        "word_timestamps": bool(word_timestamps),
        "vad_filter": bool(vad_filter),
        "beam_size": int(beam_size),
        "settings": settings,
        "segments": segments,
    }
    if info is not None:
        result["info"] = _as_json_safe(info)
    if output_path is not None:
        try:
            atomic_write_json(output_path, result)
        except (OSError, TypeError, ValueError) as exc:
            raise TranscriptionError(
                f"Could not write Whisper artifact: {output_path}",
                code="whisper_artifact_write_failed",
                audio_path=path,
                cause=exc,
            ) from exc
    return result


transcribe = transcribe_audio

__all__ = [
    "SCHEMA_VERSION",
    "TranscriptionError",
    "StageError",
    "sha256_file",
    "atomic_write_bytes",
    "atomic_write_json",
    "cuda_is_usable",
    "is_cuda_usable",
    "resolve_device",
    "resolve_compute_type",
    "transcribe_audio",
    "transcribe",
]
