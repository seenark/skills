"""Deterministic YouTube acquisition and audio preparation.

The ingestion stage deliberately keeps all network and media-tool interaction behind
small, public helpers.  Callers (and tests) can replace ``run_command`` or pass a
runner without importing yt-dlp, ffmpeg, or ffprobe as Python modules.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

SCHEMA_VERSION = "1.0"

# Keep the command runner injectable.  A callable is intentionally accepted instead
# of a subprocess wrapper object so monkeypatching remains straightforward.
CommandRunner = Callable[..., subprocess.CompletedProcess[Any]]


class IngestError(RuntimeError):
    """A structured, rerunnable failure in acquisition or media preparation."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        stage: str,
        command: Sequence[str] | None = None,
        stderr: str = "",
        retry_command: Sequence[str] | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.stage = stage
        self.command = [str(part) for part in command] if command is not None else None
        self.stderr = _redact_stderr(stderr)
        self.retry_command = (
            [str(part) for part in retry_command] if retry_command is not None else None
        )
        self.cause = cause

    def to_dict(self) -> dict[str, Any]:
        """Return an artifact-safe representation suitable for manifest metadata."""

        result: dict[str, Any] = {
            "code": self.code,
            "stage": self.stage,
            "message": self.message,
            "stderr": self.stderr,
        }
        if self.command is not None:
            result["command"] = list(self.command)
        if self.retry_command is not None:
            result["retry_command"] = list(self.retry_command)
        return result

    def __str__(self) -> str:
        detail = f" [{self.code}]"
        if self.stderr:
            return f"{self.message}{detail}: {self.stderr.strip()}"
        return f"{self.message}{detail}"


# A compatibility alias keeps callers that use the more generic name working.
StageError = IngestError


_SENSITIVE_STDERR_RE = re.compile(
    r"(?i)(\b(?:cookie|cookies|set-cookie|authorization|proxy-authorization)\b\s*[:=]\s*)[^\s,;]+"
)
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_LANGUAGE_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _redact_stderr(value: Any) -> str:
    """Preserve extractor diagnostics while never persisting cookie values."""

    if value is None:
        return ""
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    else:
        text = str(value)
    return _SENSITIVE_STDERR_RE.sub(r"\1[redacted]", text)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _command_failure_code(stage: str, stderr: str) -> str:
    lowered = stderr.lower()
    if any(token in lowered for token in ("sign in", "login", "private video", "authentication", "unauthorized")):
        suffix = "authentication_error"
    elif any(
        token in lowered
        for token in (
            "network",
            "connection",
            "timed out",
            "timeout",
            "temporarily unavailable",
            "unable to download",
            "http error",
        )
    ):
        suffix = "network_error"
    else:
        suffix = "command_failed"
    return f"{stage}_{suffix}"


def run_command(
    args: Sequence[os.PathLike[str] | str],
    *,
    cwd: os.PathLike[str] | str | None = None,
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> subprocess.CompletedProcess[Any]:
    """Run one explicit argument-vector command without a shell.

    ``runner`` is public-by-convention via this helper so tests can inject a fake
    process without patching subprocess globally.  The default always passes an
    argument list and ``shell=False``; user-provided strings are never interpolated
    into a command line.
    """

    argv = [os.fspath(part) for part in args]
    process_runner = runner or subprocess.run
    kwargs: dict[str, Any] = {
        "capture_output": True,
        "text": True,
        "check": False,
        "shell": False,
    }
    if cwd is not None:
        kwargs["cwd"] = os.fspath(cwd)
    if timeout is not None:
        kwargs["timeout"] = timeout
    try:
        return process_runner(argv, **kwargs)
    except subprocess.TimeoutExpired as exc:
        stderr = _text(getattr(exc, "stderr", ""))
        raise IngestError(
            "External command timed out",
            code="command_timeout",
            stage="command",
            command=argv,
            stderr=stderr,
            retry_command=argv,
            cause=exc,
        ) from exc
    except OSError as exc:
        raise IngestError(
            f"Could not execute {argv[0] if argv else 'command'}",
            code="command_unavailable",
            stage="command",
            command=argv,
            stderr=str(exc),
            retry_command=argv,
            cause=exc,
        ) from exc


def _require_success(
    process: subprocess.CompletedProcess[Any],
    *,
    stage: str,
    command: Sequence[str],
) -> None:
    return_code = getattr(process, "returncode", 0)
    if return_code == 0:
        return
    stderr = _redact_stderr(getattr(process, "stderr", ""))
    raise IngestError(
        f"{stage} command failed with exit code {return_code}",
        code=_command_failure_code(stage, stderr),
        stage=stage,
        command=command,
        stderr=stderr,
        retry_command=command,
    )


def _decode_json_output(stdout: Any, *, stage: str, command: Sequence[str]) -> Any:
    text = _text(stdout).lstrip("\ufeff \t\r\n")
    if not text:
        raise IngestError(
            f"{stage} returned no JSON metadata",
            code=f"{stage}_invalid_json",
            stage=stage,
            command=command,
            stderr="",
            retry_command=command,
        )
    try:
        return json.loads(text)
    except json.JSONDecodeError as first_error:
        # yt-dlp normally emits one JSON object, but a wrapper may prepend a warning
        # line.  Decode the first complete JSON value without accepting shell-like
        # or eval-style input.
        decoder = json.JSONDecoder()
        for index, character in enumerate(text):
            if character not in "[{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            return value
        raise IngestError(
            f"{stage} returned invalid JSON metadata",
            code=f"{stage}_invalid_json",
            stage=stage,
            command=command,
            stderr=_redact_stderr(str(first_error)),
            retry_command=command,
            cause=first_error,
        ) from first_error


def _which(executable: os.PathLike[str] | str) -> str | None:
    value = os.fspath(executable)
    # shutil.which handles both a bare executable and an explicit path.  Keeping it
    # in its own helper makes preflight easy to monkeypatch.
    return shutil.which(value)


def preflight_media_tools(
    ffmpeg: os.PathLike[str] | str = "ffmpeg",
    ffprobe: os.PathLike[str] | str = "ffprobe",
) -> dict[str, str]:
    """Resolve required media binaries before any network acquisition starts."""

    ffmpeg_path = _which(ffmpeg)
    if ffmpeg_path is None:
        raise IngestError(
            "ffmpeg is required for audio preparation but was not found",
            code="missing_ffmpeg",
            stage="preflight",
            stderr="",
        )
    ffprobe_path = _which(ffprobe)
    if ffprobe_path is None:
        raise IngestError(
            "ffprobe is required for audio preparation but was not found",
            code="missing_ffprobe",
            stage="preflight",
            stderr="",
        )
    return {"ffmpeg": ffmpeg_path, "ffprobe": ffprobe_path}


# ---------------------------------------------------------------------------
# URL and metadata acquisition


def _fallback_video_id(value: str) -> str:
    candidate = value.strip()
    if _VIDEO_ID_RE.fullmatch(candidate):
        return candidate
    parsed = urlparse(candidate)
    if parsed.scheme.lower() != "https":
        raise ValueError("YouTube URL must use https")
    host = parsed.hostname.lower() if parsed.hostname else ""
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = unquote(parsed.path.strip("/").split("/", 1)[0])
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        path = parsed.path.rstrip("/")
        if path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        elif path.startswith("/shorts/"):
            video_id = path.split("/", 2)[2]
        else:
            raise ValueError("Unsupported YouTube path")
    else:
        raise ValueError("Unsupported YouTube host")
    if not _VIDEO_ID_RE.fullmatch(video_id):
        raise ValueError("Invalid YouTube video ID")
    return video_id


def _video_id_from_normalized(value: str) -> str:
    """Use the sibling URL module when available, with a strict fallback."""

    try:
        from .urls import normalize_youtube_url  # type: ignore[import-not-found]
    except (ImportError, ModuleNotFoundError):
        return _fallback_video_id(value)
    try:
        normalized = normalize_youtube_url(value)
    except Exception as exc:
        raise ValueError(str(exc)) from exc
    if not isinstance(normalized, str):
        raise ValueError("URL normalizer returned a non-string video ID")
    if _VIDEO_ID_RE.fullmatch(normalized):
        return normalized
    # Some integrations expose the canonical URL from their normalizer.  Accept it
    # only after parsing it through the same strict validation.
    return _fallback_video_id(normalized)


def canonical_video_url(value: str) -> tuple[str, str]:
    """Return ``(canonical_url, video_id)`` for an accepted YouTube reference."""

    try:
        video_id = _video_id_from_normalized(value)
    except ValueError as exc:
        raise IngestError(
            "Invalid YouTube URL or video ID",
            code="invalid_url",
            stage="metadata",
            stderr=str(exc),
        ) from exc
    return f"https://www.youtube.com/watch?v={video_id}", video_id


def fetch_metadata(
    url_or_id: str,
    *,
    python_executable: os.PathLike[str] | str | None = None,
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, Any]:
    """Fetch one video's yt-dlp JSON metadata without downloading media."""

    canonical_url, video_id = canonical_video_url(url_or_id)
    executable = os.fspath(python_executable or sys.executable)
    command = [
        executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--skip-download",
        "--no-playlist",
        "--no-warnings",
        "--",
        canonical_url,
    ]
    process = run_command(command, timeout=timeout, runner=runner)
    _require_success(process, stage="metadata", command=command)
    payload = _decode_json_output(getattr(process, "stdout", ""), stage="metadata", command=command)
    if isinstance(payload, list):
        if len(payload) != 1 or not isinstance(payload[0], Mapping):
            raise IngestError(
                "yt-dlp returned playlist metadata instead of one video",
                code="metadata_playlist",
                stage="metadata",
                command=command,
                stderr=_redact_stderr(getattr(process, "stderr", "")),
                retry_command=command,
            )
        payload = payload[0]
    if not isinstance(payload, Mapping):
        raise IngestError(
            "yt-dlp returned a non-object metadata payload",
            code="metadata_invalid_shape",
            stage="metadata",
            command=command,
            stderr=_redact_stderr(getattr(process, "stderr", "")),
            retry_command=command,
        )
    result = dict(payload)
    result.setdefault("id", video_id)
    return result


# A concise name is useful for callers that treat metadata acquisition as a stage.
def metadata(*args: Any, **kwargs: Any) -> dict[str, Any]:
    return fetch_metadata(*args, **kwargs)


get_video_metadata = fetch_metadata


# ---------------------------------------------------------------------------
# Caption track inventory and deterministic selection


def _language_sort_key(value: str) -> tuple[str, int]:
    return (value.casefold(), len(value))


def _track_extension(track: Mapping[str, Any]) -> str:
    raw = track.get("ext") or track.get("format") or track.get("extension") or ""
    extension = str(raw).lower().lstrip(".")
    if extension:
        return extension
    url = str(track.get("url") or "")
    parsed = urlparse(url)
    suffix = Path(parsed.path).suffix.lower().lstrip(".")
    return suffix


def _is_vtt_track(track: Mapping[str, Any]) -> bool:
    extension = _track_extension(track)
    return extension in {"vtt", "webvtt"}


def _normalise_track_groups(groups: Any, kind: str) -> list[dict[str, Any]]:
    if not isinstance(groups, Mapping):
        return []
    inventory: list[dict[str, Any]] = []
    for language in sorted((str(key) for key in groups.keys()), key=_language_sort_key):
        values = groups.get(language)
        # A few wrappers expose one mapping instead of yt-dlp's normal list.  Treat
        # it as one track rather than dropping it.
        if isinstance(values, Mapping):
            raw_tracks: list[Any] = [values]
        elif isinstance(values, Sequence) and not isinstance(values, (str, bytes, bytearray)):
            raw_tracks = list(values)
        else:
            raw_tracks = []
        for index, raw in enumerate(raw_tracks):
            if isinstance(raw, Mapping):
                item: dict[str, Any] = dict(raw)
            else:
                item = {"url": str(raw)}
            item["language"] = language
            item["kind"] = kind
            item["index"] = index
            item["ext"] = _track_extension(item)
            item["is_vtt"] = _is_vtt_track(item)
            inventory.append(item)
    return inventory


def inspect_caption_tracks(
    subtitles: Mapping[str, Any] | None,
    automatic_captions: Mapping[str, Any] | None,
    requested_language: str = "th",
) -> dict[str, Any]:
    """Inventory every caption track and select one using fixed precedence."""

    requested = str(requested_language).strip()
    requested_lower = requested.casefold()
    requested_base = requested_lower.split("-", 1)[0].split("_", 1)[0]
    manual = _normalise_track_groups(subtitles, "manual")
    automatic = _normalise_track_groups(automatic_captions, "auto")
    inventory = manual + automatic

    precedence = (
        ("manual_exact", manual, lambda language: language.casefold() == requested_lower),
        (
            "manual_base",
            manual,
            lambda language: language.casefold().split("-", 1)[0].split("_", 1)[0] == requested_base
            and language.casefold() != requested_lower,
        ),
        ("auto_exact", automatic, lambda language: language.casefold() == requested_lower),
        (
            "auto_base",
            automatic,
            lambda language: language.casefold().split("-", 1)[0].split("_", 1)[0] == requested_base
            and language.casefold() != requested_lower,
        ),
    )

    selected: dict[str, Any] | None = None
    selected_class: str | None = None
    for class_name, candidates, language_match in precedence:
        matching = [
            candidate
            for candidate in candidates
            if language_match(str(candidate.get("language", "")))
            and bool(candidate.get("url"))
            and bool(candidate.get("is_vtt"))
        ]
        if not matching:
            continue
        matching.sort(
            key=lambda candidate: (
                str(candidate.get("language", "")).casefold(),
                int(candidate.get("index", 0)),
                str(candidate.get("url", "")),
            )
        )
        selected = dict(matching[0])
        selected_class = class_name
        break

    if selected is None:
        rationale = {
            "requested_language": requested,
            "requested_base_language": requested_base,
            "precedence": [name for name, _, _ in precedence],
            "selected_class": None,
            "reason": "No manual or automatic VTT track matched the requested language.",
        }
    else:
        rationale = {
            "requested_language": requested,
            "requested_base_language": requested_base,
            "precedence": [name for name, _, _ in precedence],
            "selected_class": selected_class,
            "selected_language": selected["language"],
            "selected_kind": selected["kind"],
            "reason": (
                f"Selected {selected_class} track {selected['language']!r}; "
                "higher-precedence matching VTT tracks were preferred."
            ),
        }
    return {
        "available_tracks": inventory,
        "selected": selected,
        "rationale": rationale,
    }


def select_caption_track(
    subtitles: Mapping[str, Any] | None,
    automatic_captions: Mapping[str, Any] | None,
    requested_language: str = "th",
) -> dict[str, Any] | None:
    """Return only the selected VTT track, or ``None`` when captions are absent."""

    return inspect_caption_tracks(subtitles, automatic_captions, requested_language)["selected"]


choose_caption_track = select_caption_track


def _caption_destination(source_dir: Path, selected: Mapping[str, Any]) -> Path:
    language = _LANGUAGE_RE.sub("_", str(selected.get("language") or "unknown")).strip("._") or "unknown"
    kind = "manual" if str(selected.get("kind")) == "manual" else "auto"
    return source_dir / f"source.{language}.{kind}.vtt"


# ---------------------------------------------------------------------------
# Atomic files and hashes


def sha256_file(path: os.PathLike[str] | str, *, chunk_size: int = 1024 * 1024) -> str:
    """Hash a file without loading the entire media payload into memory."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_bytes(path: os.PathLike[str] | str, data: bytes | bytearray | memoryview) -> Path:
    """Write bytes through a sibling partial file and atomically replace the target."""

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".partial", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(bytes(data))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def atomic_write_json(path: os.PathLike[str] | str, value: Any) -> Path:
    """Atomically serialize UTF-8 JSON with deterministic key ordering."""

    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        indent=2,
    ).encode("utf-8")
    return atomic_write_bytes(path, encoded + b"\n")


# ---------------------------------------------------------------------------
# yt-dlp downloads


def _partial_download_dir(destination_dir: Path) -> Path:
    partial = destination_dir / ".partial"
    partial.mkdir(parents=True, exist_ok=True)
    return partial


def _remove_partial_matches(partial_dir: Path, prefix: str) -> None:
    for candidate in partial_dir.iterdir():
        if candidate.name.startswith(prefix) and candidate.is_file():
            candidate.unlink(missing_ok=True)


def _caption_output_candidates(partial_dir: Path, prefix: str) -> list[Path]:
    return sorted(
        (
            candidate
            for candidate in partial_dir.iterdir()
            if candidate.is_file()
            and candidate.name.startswith(prefix)
            and candidate.suffix.lower() == ".vtt"
        ),
        key=lambda candidate: candidate.name,
    )


def download_selected_vtt(
    canonical_url: str,
    selected_track: Mapping[str, Any],
    destination: os.PathLike[str] | str,
    *,
    python_executable: os.PathLike[str] | str | None = None,
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, Any]:
    """Download exactly one selected VTT through yt-dlp and preserve its bytes."""

    final_path = Path(destination)
    final_path.parent.mkdir(parents=True, exist_ok=True)
    partial_dir = _partial_download_dir(final_path.parent)
    prefix = final_path.stem
    _remove_partial_matches(partial_dir, prefix)
    output_template = partial_dir / f"{prefix}.%(ext)s"
    language = str(selected_track.get("language") or "")
    kind = "manual" if str(selected_track.get("kind")) == "manual" else "auto"
    executable = os.fspath(python_executable or sys.executable)
    command = [
        executable,
        "-m",
        "yt_dlp",
        "--skip-download",
        "--no-playlist",
        "--no-warnings",
        "--sub-langs",
        language,
        "--sub-format",
        "vtt",
        "--output",
        os.fspath(output_template),
    ]
    command.append("--write-subs" if kind == "manual" else "--write-auto-subs")
    command.extend(["--", canonical_url])
    process = run_command(command, timeout=timeout, runner=runner)
    _require_success(process, stage="caption", command=command)
    candidates = _caption_output_candidates(partial_dir, prefix)
    if not candidates:
        raise IngestError(
            "yt-dlp completed but produced no VTT caption file",
            code="caption_output_missing",
            stage="caption",
            command=command,
            stderr=_redact_stderr(getattr(process, "stderr", "")),
            retry_command=command,
        )
    candidate = candidates[0]
    # os.replace preserves the downloaded bytes and makes the completed file visible
    # only after the writer has finished.  It also avoids a second decode/encode pass.
    os.replace(candidate, final_path)
    return {
        "path": str(final_path),
        "sha256": sha256_file(final_path),
        "bytes": final_path.stat().st_size,
        "command": command,
        "language": language,
        "kind": kind,
    }


# Alias with a name that makes the VTT contract explicit.
download_caption_vtt = download_selected_vtt


def _audio_output_candidates(partial_dir: Path) -> list[Path]:
    return sorted(
        (
            candidate
            for candidate in partial_dir.iterdir()
            if candidate.is_file()
            and candidate.name.startswith("audio.")
            and candidate.suffix.lower() not in {".part", ".ytdl", ".json", ".partial"}
        ),
        key=lambda candidate: candidate.name,
    )


def download_native_audio(
    canonical_url: str,
    destination_dir: os.PathLike[str] | str,
    *,
    python_executable: os.PathLike[str] | str | None = None,
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, Any]:
    """Download yt-dlp's native bestaudio stream without requesting video."""

    source_dir = Path(destination_dir)
    source_dir.mkdir(parents=True, exist_ok=True)
    partial_dir = _partial_download_dir(source_dir)
    _remove_partial_matches(partial_dir, "audio.")
    output_template = partial_dir / "audio.%(ext)s"
    executable = os.fspath(python_executable or sys.executable)
    command = [
        executable,
        "-m",
        "yt_dlp",
        "--format",
        "bestaudio",
        "--no-playlist",
        "--no-warnings",
        "--output",
        os.fspath(output_template),
        "--",
        canonical_url,
    ]
    process = run_command(command, timeout=timeout, runner=runner)
    _require_success(process, stage="audio", command=command)
    candidates = _audio_output_candidates(partial_dir)
    if not candidates:
        raise IngestError(
            "yt-dlp completed but produced no native audio file",
            code="audio_output_missing",
            stage="audio",
            command=command,
            stderr=_redact_stderr(getattr(process, "stderr", "")),
            retry_command=command,
        )
    candidate = candidates[0]
    final_path = source_dir / f"audio{candidate.suffix}"
    os.replace(candidate, final_path)
    return {
        "path": str(final_path),
        "sha256": sha256_file(final_path),
        "bytes": final_path.stat().st_size,
        "extension": candidate.suffix.lstrip("."),
        "command": command,
    }


# ---------------------------------------------------------------------------
# ffprobe inspection and one-shot fallback transcode


def probe_audio(
    audio_path: os.PathLike[str] | str,
    *,
    ffprobe: os.PathLike[str] | str = "ffprobe",
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, Any]:
    """Inspect streams and report whether ffprobe sees a decodable audio stream."""

    path = Path(audio_path)
    command = [
        os.fspath(ffprobe),
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        os.fspath(path),
    ]
    try:
        process = run_command(command, timeout=timeout, runner=runner)
    except IngestError as exc:
        return {
            "path": str(path),
            "command": command,
            "decodable": False,
            "streams": [],
            "audio_stream": None,
            "container": path.suffix.lstrip(".").lower() or None,
            "codec": None,
            "error": exc.to_dict(),
        }
    stderr = _redact_stderr(getattr(process, "stderr", ""))
    if getattr(process, "returncode", 0) != 0:
        return {
            "path": str(path),
            "command": command,
            "decodable": False,
            "streams": [],
            "audio_stream": None,
            "container": path.suffix.lstrip(".").lower() or None,
            "codec": None,
            "stderr": stderr,
            "error": {
                "code": _command_failure_code("ffprobe", stderr),
                "stage": "ffprobe",
                "message": "ffprobe could not decode the native audio stream",
                "stderr": stderr,
                "command": command,
            },
        }
    try:
        payload = _decode_json_output(getattr(process, "stdout", ""), stage="ffprobe", command=command)
    except IngestError as exc:
        return {
            "path": str(path),
            "command": command,
            "decodable": False,
            "streams": [],
            "audio_stream": None,
            "container": path.suffix.lstrip(".").lower() or None,
            "codec": None,
            "stderr": stderr,
            "error": exc.to_dict(),
        }
    streams = payload.get("streams", []) if isinstance(payload, Mapping) else []
    if not isinstance(streams, list):
        streams = []
    audio_streams = [
        dict(stream)
        for stream in streams
        if isinstance(stream, Mapping) and str(stream.get("codec_type", "")) == "audio"
    ]
    audio_stream = audio_streams[0] if audio_streams else None
    media_format = payload.get("format", {}) if isinstance(payload, Mapping) else {}
    if not isinstance(media_format, Mapping):
        media_format = {}
    container = str(media_format.get("format_name") or "") or (
        path.suffix.lstrip(".").lower() or None
    )
    codec = str(audio_stream.get("codec_name") or "") if audio_stream else None
    codec = codec or None
    result: dict[str, Any] = {
        "path": str(path),
        "command": command,
        "decodable": bool(audio_stream and codec and not stderr),
        "streams": [dict(stream) for stream in streams if isinstance(stream, Mapping)],
        "audio_stream": audio_stream,
        "audio_streams": audio_streams,
        "container": container,
        "codec": codec,
        "format": dict(media_format),
    }
    if stderr:
        result["stderr"] = stderr
    if not result["decodable"]:
        result["error"] = {
            "code": "ffprobe_no_decodable_audio",
            "stage": "ffprobe",
            "message": "ffprobe returned no decodable audio stream",
            "stderr": stderr,
            "command": command,
        }
    return result


ffprobe_audio = probe_audio
inspect_audio = probe_audio


def transcode_to_wav(
    native_audio_path: os.PathLike[str] | str,
    destination: os.PathLike[str] | str,
    *,
    reason: str,
    ffmpeg: os.PathLike[str] | str = "ffmpeg",
    timeout: float | None = None,
    runner: CommandRunner | None = None,
) -> dict[str, Any]:
    """Transcode one failed native decode to lossless mono PCM WAV exactly once."""

    source = Path(native_audio_path)
    final_path = Path(destination)
    if final_path.suffix.lower() != ".wav":
        final_path = final_path.with_suffix(".wav")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    partial_path = final_path.with_name(f".{final_path.name}.partial")
    partial_path.unlink(missing_ok=True)
    command = [
        os.fspath(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        os.fspath(source),
        "-map",
        "0:a:0",
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        os.fspath(partial_path),
    ]
    process = run_command(command, timeout=timeout, runner=runner)
    _require_success(process, stage="transcode", command=command)
    if not partial_path.is_file():
        raise IngestError(
            "ffmpeg completed but produced no PCM WAV",
            code="transcode_output_missing",
            stage="transcode",
            command=command,
            stderr=_redact_stderr(getattr(process, "stderr", "")),
            retry_command=command,
        )
    os.replace(partial_path, final_path)
    return {
        "path": str(final_path),
        "sha256": sha256_file(final_path),
        "bytes": final_path.stat().st_size,
        "format": "wav",
        "codec": "pcm_s16le",
        "reason": str(reason),
        "command": command,
    }


transcode_audio = transcode_to_wav


# ---------------------------------------------------------------------------
# End-to-end stage


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return dict(value) if isinstance(value, Mapping) else None


def _existing_native_audio(source_dir: Path, prior: Mapping[str, Any] | None) -> Path | None:
    if isinstance(prior, Mapping):
        candidate = prior.get("path")
        if candidate:
            path = Path(str(candidate))
            if path.is_file():
                return path
    candidates = sorted(
        (
            path
            for path in source_dir.glob("audio.*")
            if path.is_file() and path.name != "audio.decoded.wav"
        ),
        key=lambda path: path.name,
    )
    return candidates[0] if candidates else None


def _metadata_payload(
    *,
    video_id: str,
    canonical_url: str,
    extractor_metadata: Mapping[str, Any],
    track_info: Mapping[str, Any],
    requested_language: str,
    caption: Mapping[str, Any] | None,
    caption_error: Mapping[str, Any] | None,
    native_audio: Mapping[str, Any],
    decoded_audio: Mapping[str, Any],
    warnings: Sequence[str],
) -> dict[str, Any]:
    selected = track_info.get("selected")
    available = list(track_info.get("available_tracks", []))
    rationale = dict(track_info.get("rationale", {}))
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "video_id": video_id,
        "canonical_url": canonical_url,
        "extractor_metadata": dict(extractor_metadata),
        "requested_language": requested_language,
        "available_caption_tracks": available,
        "selected_caption_track": dict(selected) if isinstance(selected, Mapping) else None,
        "caption_selection_rationale": rationale,
        "native_audio": dict(native_audio),
        "decoded_audio": dict(decoded_audio),
        "warnings": list(dict.fromkeys(str(item) for item in warnings)),
    }
    if caption is not None:
        result["caption"] = dict(caption)
        result["caption_path"] = caption.get("path")
    else:
        result["caption_path"] = None
    if caption_error is not None:
        result["caption_error"] = dict(caption_error)
    # These aliases make metadata straightforward to consume without requiring the
    # caller to know whether it is using old or new stage naming.
    result["caption_tracks"] = available
    result["selection_rationale"] = rationale
    return result


def ingest_video(
    url_or_id: str,
    workspace: os.PathLike[str] | str,
    *,
    requested_language: str = "th",
    language: str | None = None,
    python_executable: os.PathLike[str] | str | None = None,
    ffmpeg: os.PathLike[str] | str = "ffmpeg",
    ffprobe: os.PathLike[str] | str = "ffprobe",
    timeout: float | None = None,
    runner: CommandRunner | None = None,
    metadata_data: Mapping[str, Any] | None = None,
    force: bool = False,
    force_metadata: bool = False,
    force_captions: bool = False,
    force_audio: bool = False,
) -> dict[str, Any]:
    """Acquire captions/native audio and prepare an audio path for transcription.

    Missing captions are represented as a warning and do not fail the stage.  Audio
    remains required: Whisper must always receive either a verified native stream or
    the single lossless-WAV fallback.
    """

    requested = str(language or requested_language)
    tools = preflight_media_tools(ffmpeg=ffmpeg, ffprobe=ffprobe)
    canonical_url, video_id = canonical_video_url(url_or_id)
    root = Path(workspace).expanduser().resolve() / video_id
    source_dir = root / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = root / "metadata.json"

    prior = _read_json_file(metadata_path) if not (force or force_metadata) else None
    raw_metadata: dict[str, Any]
    if metadata_data is not None:
        raw_metadata = dict(metadata_data)
    elif prior and isinstance(prior.get("extractor_metadata"), Mapping):
        raw_metadata = dict(prior["extractor_metadata"])
    else:
        raw_metadata = fetch_metadata(
            canonical_url,
            python_executable=python_executable,
            timeout=timeout,
            runner=runner,
        )
    raw_metadata.setdefault("id", video_id)

    track_info = inspect_caption_tracks(
        raw_metadata.get("subtitles"),
        raw_metadata.get("automatic_captions"),
        requested,
    )
    selected = track_info.get("selected")
    warnings: list[str] = []
    caption_info: dict[str, Any] | None = None
    caption_error: dict[str, Any] | None = None
    if selected is None:
        warnings.append("captions_unavailable")
    else:
        caption_path = _caption_destination(source_dir, selected)
        previous_caption = prior.get("caption", {}) if prior else {}
        can_reuse_caption = (
            caption_path.is_file()
            and not (force or force_captions)
            and isinstance(previous_caption, Mapping)
            and previous_caption.get("sha256") == sha256_file(caption_path)
            and previous_caption.get("language") == selected.get("language")
            and previous_caption.get("kind") == selected.get("kind")
        )
        try:
            if can_reuse_caption:
                caption_info = {
                    "path": str(caption_path),
                    "sha256": sha256_file(caption_path),
                    "bytes": caption_path.stat().st_size,
                    "language": selected.get("language"),
                    "kind": selected.get("kind"),
                    "reused": True,
                }
            else:
                caption_info = download_selected_vtt(
                    canonical_url,
                    selected,
                    caption_path,
                    python_executable=python_executable,
                    timeout=timeout,
                    runner=runner,
                )
        except IngestError as exc:
            # Caption loss is explicitly nonfatal; preserve the structured extractor
            # diagnostic in metadata so a later run can retry without hiding it.
            caption_error = exc.to_dict()
            warnings.append("caption_download_failed")
            caption_info = None

    prior_native = prior.get("native_audio") if prior else None
    native_path = None if (force or force_audio) else _existing_native_audio(source_dir, prior_native)
    if native_path is None:
        downloaded_audio = download_native_audio(
            canonical_url,
            source_dir,
            python_executable=python_executable,
            timeout=timeout,
            runner=runner,
        )
        native_path = Path(str(downloaded_audio["path"]))
        native_info: dict[str, Any] = dict(downloaded_audio)
    else:
        native_info = {
            "path": str(native_path),
            "sha256": sha256_file(native_path),
            "bytes": native_path.stat().st_size,
            "extension": native_path.suffix.lstrip("."),
            "reused": True,
        }

    probe = probe_audio(native_path, ffprobe=tools["ffprobe"], timeout=timeout, runner=runner)
    native_info["container"] = probe.get("container")
    native_info["codec"] = probe.get("codec")
    native_info["ffprobe"] = probe
    if bool(probe.get("decodable")):
        decoded_info: dict[str, Any] = {
            "path": str(native_path),
            "sha256": native_info["sha256"],
            "mode": "native",
            "native_path": str(native_path),
        }
    else:
        warnings.append("native_audio_decode_failed")
        reason = str(
            probe.get("error", {}).get("message")
            if isinstance(probe.get("error"), Mapping)
            else probe.get("stderr") or "ffprobe did not confirm a decodable audio stream"
        )
        wav_path = source_dir / "audio.decoded.wav"
        transcoded = transcode_to_wav(
            native_path,
            wav_path,
            reason=reason,
            ffmpeg=tools["ffmpeg"],
            timeout=timeout,
            runner=runner,
        )
        decoded_info = {
            "path": transcoded["path"],
            "sha256": transcoded["sha256"],
            "mode": "transcoded",
            "native_path": str(native_path),
            "reason": transcoded["reason"],
            "command": transcoded["command"],
            "codec": transcoded["codec"],
            "format": transcoded["format"],
        }
        native_info["transcode"] = transcoded

    final_metadata = _metadata_payload(
        video_id=video_id,
        canonical_url=canonical_url,
        extractor_metadata=raw_metadata,
        track_info=track_info,
        requested_language=requested,
        caption=caption_info,
        caption_error=caption_error,
        native_audio=native_info,
        decoded_audio=decoded_info,
        warnings=warnings,
    )
    atomic_write_json(metadata_path, final_metadata)
    return {
        "video_id": video_id,
        "canonical_url": canonical_url,
        "workspace": str(root),
        "source_dir": str(source_dir),
        "metadata_path": str(metadata_path),
        "metadata": final_metadata,
        "caption_path": caption_info.get("path") if caption_info else None,
        "audio_path": decoded_info["path"],
        "native_audio_path": native_info["path"],
        "decoded_audio_path": decoded_info["path"],
        "decoded_audio_sha256": decoded_info["sha256"],
        "native_audio": native_info,
        "decoded_audio": decoded_info,
        "warnings": list(final_metadata["warnings"]),
    }


# A stage-oriented spelling is convenient for runners that call every stage by name.
ingest = ingest_video

__all__ = [
    "SCHEMA_VERSION",
    "IngestError",
    "StageError",
    "run_command",
    "preflight_media_tools",
    "canonical_video_url",
    "fetch_metadata",
    "metadata",
    "get_video_metadata",
    "inspect_caption_tracks",
    "select_caption_track",
    "choose_caption_track",
    "sha256_file",
    "atomic_write_bytes",
    "atomic_write_json",
    "download_selected_vtt",
    "download_caption_vtt",
    "download_native_audio",
    "probe_audio",
    "ffprobe_audio",
    "inspect_audio",
    "transcode_to_wav",
    "transcode_audio",
    "ingest_video",
    "ingest",
]
