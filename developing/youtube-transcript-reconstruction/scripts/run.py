"""Command line orchestration for the transcript reconstruction lifecycle.

The CLI deliberately keeps stage imports lazy.  Importing ``scripts.run`` is
therefore safe in a fresh environment (and useful for ``--help``) even when
optional runtime dependencies such as faster-whisper or yt-dlp are absent.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _datetime
import hashlib
import importlib
import inspect
import io
import json
import os
import shlex
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

try:  # The module is also useful when executed as ``python scripts/run.py``.
    from .urls import canonical_youtube_url, normalize_youtube_url
except ImportError:  # pragma: no cover - exercised only by direct execution.
    from urls import canonical_youtube_url, normalize_youtube_url


SCHEMA_VERSION = "1.0"
MANIFEST_VERSION = "1.0"
ALIGNMENT_ALGORITHM_VERSION = "1.0"
DEFAULT_LANGUAGE = "th"
DEFAULT_MODEL = "large-v3"
DEFAULT_DEVICE = "auto"
DEFAULT_COMPUTE_TYPE = "auto"
DEFAULT_VAD_FILTER = True
DEFAULT_WORD_TIMESTAMPS = True
DEFAULT_BEAM_SIZE = 5

STAGE_VERSIONS = {
    "ingest": "1.0",
    "transcribe": "1.0",
    "align": ALIGNMENT_ALGORITHM_VERSION,
    "bundle": "1.0",
    "finalize": "1.0",
    "validate": "1.0",
}
STAGE_ORDER = ("ingest", "transcribe", "align", "bundle", "finalize", "validate")
DETERMINISTIC_STAGES = ("ingest", "transcribe", "align")
STAGE_FUNCTIONS: dict[str, tuple[str, ...]] = {
    "ingest": (
        "run_ingestion",
        "ingest",
        "run_ingest",
        "acquire_sources",
        "download_sources",
        "run",
    ),
    "transcribe": (
        "transcribe",
        "run_transcription",
        "run_transcribe",
        "transcribe_audio",
        "run",
    ),
    "align": ("align", "run_alignment", "run_align", "build_alignment", "run"),
    "bundle": (
        "create_bundle",
        "build_bundle",
        "render_reconciliation_bundle",
        "bundle",
        "run",
    ),
    "finalize": (
        "finalize",
        "finalize_workspace",
        "render_final_artifacts",
        "run_finalization",
        "run",
    ),
    "validate": (
        "validate",
        "validate_workspace",
        "run_validation",
        "run",
    ),
}


class CLIError(RuntimeError):
    """A concise, user-actionable command failure."""


class StageError(CLIError):
    """A failure raised while executing one named pipeline stage."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(f"{stage}: {message}")


class WorkspaceLockError(CLIError):
    """The workspace is already owned by another process."""


@dataclass(frozen=True)
class WorkspacePaths:
    """Canonical paths for one video/configuration workspace."""

    workspace: Path
    video_id: str
    config_key: str
    video_root: Path
    config_root: Path
    source_dir: Path
    metadata_path: Path
    manifest_path: Path
    whisper_path: Path
    aligned_path: Path
    prompt_path: Path
    reconciliation_result_path: Path
    canonical_path: Path
    readable_path: Path
    audit_path: Path
    quality_gate_path: Path
    lock_path: Path

    @property
    def final_paths(self) -> tuple[Path, ...]:
        return (self.canonical_path, self.readable_path, self.audit_path)


def workspace_paths(workspace: str | os.PathLike[str], video_id: str, config_key: str) -> WorkspacePaths:
    """Return the fixed ``PATH/<video>/<config>`` layout used by all commands."""

    root = Path(workspace).expanduser().resolve()
    video_root = root / video_id
    config_root = video_root / config_key
    source_dir = video_root / "source"
    return WorkspacePaths(
        workspace=root,
        video_id=video_id,
        config_key=config_key,
        video_root=video_root,
        config_root=config_root,
        source_dir=source_dir,
        metadata_path=video_root / "metadata.json",
        manifest_path=config_root / "manifest.json",
        whisper_path=config_root / "whisper.json",
        aligned_path=config_root / "aligned.json",
        prompt_path=config_root / "reconciliation-prompt.md",
        reconciliation_result_path=config_root / "reconciliation-result.json",
        canonical_path=config_root / "canonical.json",
        readable_path=config_root / "readable.md",
        audit_path=config_root / "audit.json",
        quality_gate_path=config_root / "quality-gate.json",
        lock_path=config_root / ".lock",
    )


def canonical_settings(
    language: str = DEFAULT_LANGUAGE,
    model: str = DEFAULT_MODEL,
    device: str = DEFAULT_DEVICE,
    compute_type: str = DEFAULT_COMPUTE_TYPE,
) -> dict[str, Any]:
    """Build the complete, hashable deterministic transcription configuration."""

    return {
        "schema_version": SCHEMA_VERSION,
        "language": str(language),
        "model": str(model),
        "device": str(device),
        "compute_type": str(compute_type),
        "vad_filter": DEFAULT_VAD_FILTER,
        "word_timestamps": DEFAULT_WORD_TIMESTAMPS,
        "beam_size": DEFAULT_BEAM_SIZE,
        "alignment_algorithm_version": ALIGNMENT_ALGORITHM_VERSION,
    }


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def sha256_file(path: str | os.PathLike[str]) -> str:
    """Hash a file incrementally, without loading media into memory."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def derive_config_key(settings: Mapping[str, Any]) -> str:
    """Return the first 16 hex SHA-256 characters of canonical settings JSON."""

    return sha256_bytes(_canonical_json(dict(settings)))[:16]


def config_key_for(
    language: str = DEFAULT_LANGUAGE,
    model: str = DEFAULT_MODEL,
    device: str = DEFAULT_DEVICE,
    compute_type: str = DEFAULT_COMPUTE_TYPE,
) -> str:
    return derive_config_key(canonical_settings(language, model, device, compute_type))


# A short alias is convenient for callers/tests and remains explicit in the API.
config_key = config_key_for


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat()


def atomic_write_bytes(path: str | os.PathLike[str], data: bytes) -> None:
    """Atomically replace *path*, fsyncing the temporary file first."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".partial", dir=str(target.parent)
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        try:
            dir_fd = os.open(target.parent, os.O_RDONLY)
        except OSError:
            dir_fd = None
        if dir_fd is not None:
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def atomic_write_text(path: str | os.PathLike[str], text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: str | os.PathLike[str], value: Any) -> None:
    atomic_write_text(
        path,
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
    )


def read_json(path: str | os.PathLike[str]) -> Any:
    try:
        with Path(path).open("r", encoding="utf-8") as stream:
            return json.load(stream)
    except FileNotFoundError as exc:
        raise CLIError(f"missing JSON artifact: {Path(path)}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise CLIError(f"invalid JSON artifact {Path(path)}: {exc}") from exc


def _hash_path(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(path)
    return sha256_file(path)


def _hash_inputs(values: Mapping[str, Any]) -> dict[str, str]:
    """Hash paths by content and scalar values by canonical representation."""

    result: dict[str, str] = {}
    for key, value in values.items():
        if isinstance(value, Path):
            if value.is_file():
                result[key] = _hash_path(value)
            else:
                result[key] = sha256_text(f"missing:{value}")
        elif isinstance(value, (str, os.PathLike)):
            maybe_path = Path(value)
            if maybe_path.is_file():
                result[key] = _hash_path(maybe_path)
            else:
                result[key] = sha256_text(str(value))
        else:
            result[key] = sha256_bytes(_canonical_json(value))
    return result


def _hash_outputs(paths: Iterable[Path]) -> dict[str, str]:
    output_hashes: dict[str, str] = {}
    for path in paths:
        if path.is_file():
            output_hashes[str(path)] = sha256_file(path)
    return output_hashes


class WorkspaceLock:
    """Exclusive lock which never silently removes a stale owner's lock."""

    def __init__(self, path: Path, command: str) -> None:
        self.path = path
        self.command = command
        self._owned = False

    def __enter__(self) -> "WorkspaceLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "pid": os.getpid(),
            "started_at": utc_now(),
            "command": self.command,
        }
        encoded = (_canonical_json(payload) + b"\n")
        try:
            fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as exc:
            owner = "unknown owner"
            try:
                owner = self.path.read_text(encoding="utf-8").strip() or owner
            except OSError:
                pass
            raise WorkspaceLockError(
                f"workspace lock is active at {self.path} ({owner}); wait for its owner or recover it explicitly"
            ) from exc
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            self._owned = True
            return self
        except BaseException:
            self.path.unlink(missing_ok=True)
            raise

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        if self._owned:
            self.path.unlink(missing_ok=True)
            self._owned = False


def workspace_lock(paths: WorkspacePaths, command: str) -> WorkspaceLock:
    return WorkspaceLock(paths.lock_path, command)


def _load_manifest(paths: WorkspacePaths) -> dict[str, Any]:
    if not paths.manifest_path.exists():
        raise CLIError(f"missing manifest: {paths.manifest_path}; run prepare first")
    value = read_json(paths.manifest_path)
    if not isinstance(value, dict):
        raise CLIError(f"manifest is not an object: {paths.manifest_path}")
    if value.get("video_id") not in (None, paths.video_id):
        raise CLIError("manifest video_id does not match the requested workspace")
    if value.get("config_key") not in (None, paths.config_key):
        raise CLIError("manifest config_key does not match the requested workspace")
    value.setdefault("video_id", paths.video_id)
    value.setdefault("config_key", paths.config_key)
    value.setdefault("stages", {})
    if not isinstance(value["stages"], dict):
        raise CLIError("manifest stages must be an object")
    return value


def _new_manifest(paths: WorkspacePaths, canonical_url: str, settings: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "video_id": paths.video_id,
        "config_key": paths.config_key,
        "canonical_url": canonical_url,
        "settings": dict(settings),
        "stages": {},
        "artifacts": {},
        "updated_at": utc_now(),
    }


def _ensure_manifest(
    paths: WorkspacePaths,
    canonical_url: str,
    settings: Mapping[str, Any],
) -> dict[str, Any]:
    if paths.manifest_path.exists():
        manifest = _load_manifest(paths)
        previous_settings = manifest.get("settings")
        if previous_settings not in (None, dict(settings)):
            raise CLIError("existing manifest settings differ; use a new configuration key")
        if manifest.get("canonical_url") not in (None, canonical_url):
            raise CLIError("existing manifest URL differs from the requested video")
        manifest["schema_version"] = SCHEMA_VERSION
        manifest["canonical_url"] = canonical_url
        manifest["settings"] = dict(settings)
        manifest.setdefault("stages", {})
        manifest.setdefault("artifacts", {})
        manifest["updated_at"] = utc_now()
        manifest.setdefault("stages", {})
        return manifest
    manifest = _new_manifest(paths, canonical_url, settings)
    atomic_write_json(paths.manifest_path, manifest)
    return manifest


def _stage_record(manifest: Mapping[str, Any], stage: str) -> dict[str, Any] | None:
    stages = manifest.get("stages", {})
    if not isinstance(stages, Mapping):
        return None
    value = stages.get(stage)
    return value if isinstance(value, dict) else None


def _set_stage_record(
    paths: WorkspacePaths,
    manifest: dict[str, Any],
    stage: str,
    *,
    status: str,
    input_hashes: Mapping[str, str] | None = None,
    output_paths: Iterable[Path] = (),
    stage_config: Mapping[str, Any] | None = None,
    error: str | Mapping[str, Any] | None = None,
    started_at: str | None = None,
) -> None:
    if isinstance(error, Mapping):
        error_value: dict[str, Any] | None = dict(error)
    elif error:
        error_value = {"message": str(error)}
    else:
        error_value = None
    output_list = tuple(output_paths)
    output_hashes = _hash_outputs(output_list)
    record: dict[str, Any] = {
        "name": stage,
        "version": STAGE_VERSIONS.get(stage, "1.0"),
        "status": status,
        "started_at": started_at or utc_now(),
        "ended_at": utc_now() if status != "running" else None,
        "input_hashes": dict(input_hashes or {}),
        "output_hashes": output_hashes,
        "config": dict(stage_config or {}),
        "error": error_value,
    }
    manifest.setdefault("stages", {})[stage] = record
    artifacts = manifest.setdefault("artifacts", {})
    for path in output_list:
        if path.is_file():
            artifacts[path.name] = str(path)
    manifest["updated_at"] = utc_now()
    atomic_write_json(paths.manifest_path, manifest)


def _stage_reusable(
    manifest: Mapping[str, Any],
    stage: str,
    expected_inputs: Mapping[str, str],
    expected_config: Mapping[str, Any],
) -> bool:
    record = _stage_record(manifest, stage)
    if record is None or record.get("status") != "success":
        return False
    if record.get("input_hashes") != dict(expected_inputs):
        return False
    if record.get("config", {}) != dict(expected_config):
        return False
    outputs = record.get("output_hashes")
    if not isinstance(outputs, Mapping) or not outputs:
        return False
    for name, expected_hash in outputs.items():
        try:
            path = Path(name)
            if not path.is_file() or sha256_file(path) != expected_hash:
                return False
        except (OSError, ValueError):
            return False
    return True


def _invalidate(
    paths: WorkspacePaths,
    manifest: dict[str, Any],
    stage: str,
    *,
    remove_outputs: bool = True,
) -> None:
    """Invalidate a stage and all dependent stages, preserving independent raw input."""

    try:
        first = STAGE_ORDER.index(stage)
    except ValueError as exc:
        raise CLIError(f"unknown stage {stage!r}") from exc
    dependent = STAGE_ORDER[first:]
    output_by_stage: dict[str, tuple[Path, ...]] = {
        "ingest": (),  # metadata/native downloads are reusable independent inputs
        "transcribe": (paths.whisper_path,),
        "align": (paths.aligned_path,),
        "bundle": (paths.prompt_path, paths.reconciliation_result_path),
        "finalize": paths.final_paths,
        "validate": (paths.quality_gate_path,),
    }
    for current in dependent:
        record = _stage_record(manifest, current)
        if record is not None:
            record = dict(record)
            record["status"] = "pending"
            record["version"] = STAGE_VERSIONS.get(current, "1.0")
            record["name"] = current
            record["ended_at"] = utc_now()
            record["error"] = {"message": f"invalidated by {stage}"}
            manifest.setdefault("stages", {})[current] = record
        if remove_outputs:
            for artifact in output_by_stage[current]:
                artifact.unlink(missing_ok=True)
    manifest["updated_at"] = utc_now()
    atomic_write_json(paths.manifest_path, manifest)


def _import_stage_module(stage: str) -> Any:
    module_name = ".reconcile_bundle" if stage == "bundle" else f".{stage}"
    package = __package__ or "scripts"
    try:
        return importlib.import_module(module_name, package=package)
    except (ImportError, ModuleNotFoundError) as exc:
        raise StageError(stage, f"unable to import scripts.{stage}: {exc}") from exc


def _find_stage_callable(stage: str) -> Any:
    module = _import_stage_module(stage)
    for name in STAGE_FUNCTIONS[stage]:
        candidate = getattr(module, name, None)
        if callable(candidate):
            return candidate
    raise StageError(stage, f"scripts.{stage} exposes no supported stage function")


def _call_compatible(function: Any, values: Mapping[str, Any], positional: Sequence[Any] = ()) -> Any:
    """Call a stage API while tolerating the small signature differences between hosts."""

    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return function(*positional)
    parameters = signature.parameters
    accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values())
    if accepts_kwargs:
        return function(**dict(values))
    kwargs = {
        name: values[name]
        for name, parameter in parameters.items()
        if name in values
        and parameter.kind
        in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    missing_required = [
        parameter
        for name, parameter in parameters.items()
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        and name not in kwargs
    ]
    if not missing_required:
        return function(**kwargs)
    # Positional fallback is limited to required parameters and never mixes an
    # arbitrary extra argument into a stage API.
    count = len(missing_required)
    if len(positional) < count:
        raise TypeError(
            f"cannot satisfy required parameters {[p.name for p in missing_required]}"
        )
    return function(*tuple(positional[:count]), **kwargs)


def _returned_paths(value: Any) -> list[Path]:
    found: list[Path] = []

    def visit(item: Any) -> None:
        if isinstance(item, Path):
            found.append(item)
        elif isinstance(item, str):
            # Never interpret extractor URLs or arbitrary text as filesystem
            # paths.  Only known artifact suffixes are collected.
            if "://" not in item and item.casefold().endswith(
                (".json", ".vtt", ".md", ".wav", ".mp3", ".m4a", ".webm", ".ogg", ".opus", ".aac", ".flac")
            ):
                found.append(Path(item))
        elif isinstance(item, Mapping):
            for nested in item.values():
                visit(nested)
        elif isinstance(item, (tuple, list, set, frozenset)):
            for nested in item:
                visit(nested)
        else:
            for name in (
                "path",
                "output_path",
                "metadata_path",
                "caption_path",
                "captions_path",
                "audio_path",
                "whisper_path",
                "aligned_path",
                "prompt_path",
            ):
                nested = getattr(item, name, None)
                if nested is not None:
                    visit(nested)

    visit(value)
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in found:
        try:
            resolved = path.expanduser().resolve() if not path.is_absolute() else path
        except OSError:
            continue
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def _source_files(paths: WorkspacePaths, suffix: str | None = None) -> list[Path]:
    if not paths.source_dir.is_dir():
        return []
    values = [p for p in paths.source_dir.iterdir() if p.is_file() and not p.name.endswith(".partial")]
    if suffix is not None:
        values = [p for p in values if p.name.endswith(suffix)]
    return sorted(values, key=lambda p: p.name)


def _caption_path(paths: WorkspacePaths) -> Path | None:
    values = _source_files(paths, ".vtt")
    if not values:
        return None
    # Manual is preferred for deterministic downstream selection.
    return sorted(values, key=lambda p: ("auto" in p.name, p.name))[0]


def _audio_path(paths: WorkspacePaths, returned: Iterable[Path] = ()) -> Path | None:
    # Ingest records the exact decoded input.  Prefer it over a native download
    # when ffprobe required the one-shot WAV fallback.
    def is_file(path: Path) -> bool:
        try:
            return path.is_file()
        except OSError:
            return False

    if is_file(paths.metadata_path):
        try:
            metadata = read_json(paths.metadata_path)
            decoded = metadata.get("decoded_audio") if isinstance(metadata, Mapping) else None
            recorded = decoded.get("path") if isinstance(decoded, Mapping) else None
            if recorded:
                decoded_path = Path(str(recorded)).expanduser()
                if not decoded_path.is_absolute():
                    decoded_path = paths.video_root / decoded_path
                if is_file(decoded_path):
                    return decoded_path.resolve()
        except CLIError:
            pass
    candidates = [p for p in returned if is_file(p) and p.parent == paths.source_dir]
    candidates += [p for p in _source_files(paths) if p.name.startswith("audio.")]
    unique: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate not in seen and is_file(candidate):
            seen.add(candidate)
            unique.append(candidate)
    if not unique:
        return None
    native = [p for p in unique if p.suffix.lower() not in {".wav", ".partial"}]
    return sorted(native or unique, key=lambda p: p.name)[0]


def _artifact_paths(paths: WorkspacePaths, returned: Iterable[Path] = ()) -> dict[str, Any]:
    captions = _source_files(paths, ".vtt")
    audio = [p for p in _source_files(paths) if p.name.startswith("audio.")]
    return {
        "metadata": str(paths.metadata_path),
        "captions": [str(p) for p in captions],
        "audio": [str(p) for p in audio],
        "manifest": str(paths.manifest_path),
        "whisper": str(paths.whisper_path),
        "aligned": str(paths.aligned_path),
        "reconciliation_prompt": str(paths.prompt_path),
        "reconciliation_result": str(paths.reconciliation_result_path),
        "canonical": str(paths.canonical_path),
        "readable": str(paths.readable_path),
        "audit": str(paths.audit_path),
        "quality_gate": str(paths.quality_gate_path),
    }


def _stage_values(
    paths: WorkspacePaths,
    *,
    canonical_url: str | None = None,
    settings: Mapping[str, Any] | None = None,
    language: str | None = None,
    model: str | None = None,
    device: str | None = None,
    compute_type: str | None = None,
    audio_path: Path | None = None,
    caption_path: Path | None = None,
    workspace_value: Path | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    config = dict(settings or {})
    selected_workspace = workspace_value or paths.config_root
    selected_output = output_path or paths.aligned_path
    return {
        "url": canonical_url,
        "url_or_id": canonical_url or paths.video_id,
        "video_url": canonical_url,
        "canonical_url": canonical_url,
        "video_id": paths.video_id,
        "config_key": paths.config_key,
        "language": language or config.get("language"),
        "requested_language": language or config.get("language"),
        "model": model or config.get("model"),
        "model_size": model or config.get("model"),
        "model_size_or_path": model or config.get("model"),
        "device": device or config.get("device"),
        "compute_type": compute_type or config.get("compute_type"),
        "word_timestamps": config.get("word_timestamps", DEFAULT_WORD_TIMESTAMPS),
        "vad_filter": config.get("vad_filter", DEFAULT_VAD_FILTER),
        "beam_size": config.get("beam_size", DEFAULT_BEAM_SIZE),
        "settings": config,
        "workspace": selected_workspace,
        "workspace_path": selected_workspace,
        "transcript_workspace": paths.config_root,
        "config_dir": paths.config_root,
        "config_root": paths.config_root,
        "video_root": paths.video_root,
        "video_dir": paths.video_root,
        "source_dir": paths.source_dir,
        "source_path": paths.source_dir,
        "output_dir": paths.config_root,
        "metadata_path": paths.metadata_path,
        "manifest_path": paths.manifest_path,
        "audio_path": audio_path,
        "audio": audio_path,
        "caption_path": caption_path,
        "captions_path": caption_path,
        "whisper_path": paths.whisper_path,
        "whisper_output": paths.whisper_path,
        "aligned_path": paths.aligned_path,
        "alignment_path": paths.aligned_path,
        "output_path": selected_output,
        "prompt_path": paths.prompt_path,
        "reconciliation_prompt_path": paths.prompt_path,
        "result_path": paths.reconciliation_result_path,
        "reconciliation_result_path": paths.reconciliation_result_path,
        "canonical_path": paths.canonical_path,
        "readable_path": paths.readable_path,
        "audit_path": paths.audit_path,
        "quality_gate_path": paths.quality_gate_path,
    }


def _execute_stage(
    stage: str,
    paths: WorkspacePaths,
    manifest: dict[str, Any],
    *,
    values: Mapping[str, Any],
    input_hashes: Mapping[str, str],
    expected_config: Mapping[str, Any],
    output_paths: Iterable[Path],
    positional: Sequence[Any] = (),
) -> tuple[Any, list[Path]]:
    started = utc_now()
    _set_stage_record(
        paths,
        manifest,
        stage,
        status="running",
        input_hashes=input_hashes,
        output_paths=(),
        stage_config=expected_config,
        started_at=started,
    )
    try:
        function = _find_stage_callable(stage)
        result = _call_compatible(function, values, positional)
        returned = _returned_paths(result)
        all_outputs = list(output_paths) + returned
        missing = [path for path in output_paths if not path.is_file()]
        if missing:
            raise StageError(stage, "stage completed without required artifact(s): " + ", ".join(map(str, missing)))
    except StageError as exc:
        _set_stage_record(
            paths,
            manifest,
            stage,
            status="failed",
            input_hashes=input_hashes,
            output_paths=output_paths,
            stage_config=expected_config,
            error=str(exc),
            started_at=started,
        )
        raise
    except Exception as exc:
        message = str(exc).strip() or exc.__class__.__name__
        wrapped = StageError(stage, message)
        _set_stage_record(
            paths,
            manifest,
            stage,
            status="failed",
            input_hashes=input_hashes,
            output_paths=output_paths,
            stage_config=expected_config,
            error=message,
            started_at=started,
        )
        raise wrapped from exc
    _set_stage_record(
        paths,
        manifest,
        stage,
        status="success",
        input_hashes=input_hashes,
        output_paths=all_outputs,
        stage_config=expected_config,
        started_at=started,
    )
    return result, returned


def _json_compatible(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_compatible(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_compatible(item) for item in value]
    dumped = getattr(value, "model_dump", None)
    if callable(dumped):
        return _json_compatible(dumped(mode="json") if "mode" in inspect.signature(dumped).parameters else dumped())
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _json_compatible(to_dict())
    if hasattr(value, "__dict__"):
        return _json_compatible(vars(value))
    return str(value)


def _source_dict(value: Any, *, whisper: bool) -> dict[str, Any]:
    raw = _json_compatible(value)
    if not isinstance(raw, Mapping):
        raw = {}
    allowed = (
        ("id", "start", "end", "text", "words", "avg_logprob", "no_speech_prob", "temperature", "compression_ratio", "probability")
        if whisper
        else ("id", "start", "end", "text", "words", "raw_text", "start_timestamp", "end_timestamp", "identifier")
    )
    return {key: raw[key] for key in allowed if key in raw}


def _execute_alignment(
    paths: WorkspacePaths,
    manifest: dict[str, Any],
    *,
    caption_path: Path | None,
    input_hashes: Mapping[str, str],
    stage_config: Mapping[str, Any],
    settings: Mapping[str, Any],
) -> None:
    started = utc_now()
    _set_stage_record(
        paths,
        manifest,
        "align",
        status="running",
        input_hashes=input_hashes,
        stage_config=stage_config,
        started_at=started,
    )
    try:
        alignment_module = _import_stage_module("align")
        align_function = getattr(alignment_module, "align_segments", None)
        if not callable(align_function):
            align_function = _find_stage_callable("align")
        whisper_data = read_json(paths.whisper_path)
        if not isinstance(whisper_data, Mapping):
            raise StageError("align", "Whisper artifact must be a JSON object")
        whisper_segments = whisper_data.get("segments", whisper_data)
        caption_segments: Any = []
        warnings: list[str] = []
        if caption_path is not None:
            captions_module = _import_stage_module("captions")
            parser = getattr(captions_module, "parse_caption_file", None)
            if not callable(parser):
                raise StageError("align", "scripts.captions.parse_caption_file is unavailable")
            parsed = parser(caption_path)
            caption_segments = getattr(parsed, "segments", parsed)
            warnings.extend(
                str(getattr(item, "code", item))
                for item in getattr(parsed, "warnings", ())
            )
        alignment_result = align_function(caption_segments, whisper_segments)
        serializer = getattr(alignment_module, "serialize_alignment", None)
        serialized = serializer(alignment_result) if callable(serializer) else _json_compatible(alignment_result)
        if not isinstance(serialized, Mapping):
            raise StageError("align", "alignment function returned an invalid result")
        payload = dict(_json_compatible(serialized))
        payload["schema_version"] = SCHEMA_VERSION
        payload["video_id"] = paths.video_id
        payload["config_key"] = paths.config_key
        payload["algorithm_version"] = str(
            payload.get("algorithm_version", ALIGNMENT_ALGORITHM_VERSION)
        )
        payload["caption_sha256"] = sha256_file(caption_path) if caption_path is not None else None
        payload["whisper_sha256"] = sha256_file(paths.whisper_path)
        payload["offset_seconds"] = float(payload.pop("offset", payload.get("offset_seconds", 0.0)))
        payload["source_mode"] = "both" if caption_segments else "whisper_only"
        payload["warnings"] = list(payload.get("warnings", ())) + warnings
        # The align module intentionally returns compact source IDs/texts. Add
        # immutable source payloads here so finalization can preserve provenance.
        caption_by_id = {
            _json_compatible(getattr(item, "id", item.get("id") if isinstance(item, Mapping) else None)): item
            for item in (caption_segments or ())
        }
        whisper_by_id = {
            _json_compatible(getattr(item, "id", item.get("id") if isinstance(item, Mapping) else None)): item
            for item in (whisper_segments or ())
        }
        enriched_segments: list[dict[str, Any]] = []
        for segment in payload.get("segments", ()):
            row = dict(segment) if isinstance(segment, Mapping) else _json_compatible(segment)
            if not isinstance(row, dict):
                continue
            row["youtube_segments"] = [
                _source_dict(caption_by_id[source_id], whisper=False)
                for source_id in row.get("youtube_segment_ids", ())
                if source_id in caption_by_id
            ]
            row["whisper_segments"] = [
                _source_dict(whisper_by_id[source_id], whisper=True)
                for source_id in row.get("whisper_segment_ids", ())
                if source_id in whisper_by_id
            ]
            enriched_segments.append(row)
        payload["segments"] = enriched_segments
        atomic_write_json(paths.aligned_path, payload)
        _set_stage_record(
            paths,
            manifest,
            "align",
            status="success",
            input_hashes=input_hashes,
            output_paths=(paths.aligned_path,),
            stage_config=stage_config,
            started_at=started,
        )
    except StageError as exc:
        _set_stage_record(
            paths, manifest, "align", status="failed", input_hashes=input_hashes,
            output_paths=(paths.aligned_path,), stage_config=stage_config,
            error=str(exc), started_at=started,
        )
        raise
    except Exception as exc:
        message = str(exc).strip() or exc.__class__.__name__
        wrapped = StageError("align", message)
        _set_stage_record(
            paths, manifest, "align", status="failed", input_hashes=input_hashes,
            output_paths=(paths.aligned_path,), stage_config=stage_config,
            error=message, started_at=started,
        )
        raise wrapped from exc


def _prepare(args: argparse.Namespace) -> int:
    try:
        video_id = normalize_youtube_url(args.url)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    canonical_url = canonical_youtube_url(video_id)
    settings = canonical_settings(args.language, args.model, args.device, args.compute_type)
    key = derive_config_key(settings)
    paths = workspace_paths(args.workspace, video_id, key)
    paths.video_root.mkdir(parents=True, exist_ok=True)
    paths.source_dir.mkdir(parents=True, exist_ok=True)
    paths.config_root.mkdir(parents=True, exist_ok=True)

    with workspace_lock(paths, "prepare"):
        manifest = _ensure_manifest(paths, canonical_url, settings)
        if args.force_stage:
            _invalidate(paths, manifest, args.force_stage)
        ingest_inputs = _hash_inputs({"url": canonical_url, "language": args.language})
        ingest_config = {"language": args.language, "schema_version": SCHEMA_VERSION}
        returned: list[Path] = []
        ingest_outputs = [paths.metadata_path]
        ingest_reusable = _stage_reusable(manifest, "ingest", ingest_inputs, ingest_config)
        if not ingest_reusable:
            values = _stage_values(
                paths,
                canonical_url=canonical_url,
                settings=settings,
                language=args.language,
                model=args.model,
                device=args.device,
                compute_type=args.compute_type,
                workspace_value=paths.workspace,
            )
            _, returned = _execute_stage(
                "ingest",
                paths,
                manifest,
                values=values,
                input_hashes=ingest_inputs,
                expected_config=ingest_config,
                output_paths=ingest_outputs,
                positional=(canonical_url, paths.video_root, args.language),
            )
            _invalidate(paths, manifest, "transcribe")
        audio = _audio_path(paths, returned)
        if audio is None:
            raise StageError("ingest", f"native/decoded audio is missing under {paths.source_dir}")

        whisper_inputs = _hash_inputs({"audio": audio})
        transcribe_config = {
            "language": args.language,
            "model": args.model,
            "device": args.device,
            "compute_type": args.compute_type,
            "word_timestamps": DEFAULT_WORD_TIMESTAMPS,
            "vad_filter": DEFAULT_VAD_FILTER,
            "beam_size": DEFAULT_BEAM_SIZE,
        }
        if not _stage_reusable(manifest, "transcribe", whisper_inputs, transcribe_config):
            values = _stage_values(
                paths,
                settings=settings,
                language=args.language,
                model=args.model,
                device=args.device,
                compute_type=args.compute_type,
                audio_path=audio,
                output_path=paths.whisper_path,
            )
            _execute_stage(
                "transcribe",
                paths,
                manifest,
                values=values,
                input_hashes=whisper_inputs,
                expected_config=transcribe_config,
                output_paths=(paths.whisper_path,),
                positional=(audio, paths.whisper_path, args.language, args.model, args.device, args.compute_type),
            )
            _invalidate(paths, manifest, "align")

        caption = _caption_path(paths)
        align_inputs = _hash_inputs(
            {
                "captions": caption if caption is not None else "none",
                "whisper": paths.whisper_path,
            }
        )
        align_config = {"algorithm_version": ALIGNMENT_ALGORITHM_VERSION}
        if not _stage_reusable(manifest, "align", align_inputs, align_config):
            _execute_alignment(
                paths,
                manifest,
                caption_path=caption,
                input_hashes=align_inputs,
                stage_config=align_config,
                settings=settings,
            )
            _invalidate(paths, manifest, "bundle")

        artifact_paths = _artifact_paths(paths)
        output = {
            "video_id": video_id,
            "config_key": key,
            "artifact_paths": artifact_paths,
            "artifacts": artifact_paths,
            "state": "RECONCILIATION_REQUIRED",
        }
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 2


def _require_deterministic_inputs(paths: WorkspacePaths) -> None:
    for path in (paths.metadata_path, paths.aligned_path):
        if not path.is_file():
            raise CLIError(f"missing deterministic input: {path}; run prepare first")
    try:
        aligned = read_json(paths.aligned_path)
    except CLIError:
        raise
    if not isinstance(aligned, Mapping) or not aligned:
        raise CLIError(f"aligned artifact is empty: {paths.aligned_path}")


def _bundle(args: argparse.Namespace) -> int:
    paths = workspace_paths(args.workspace, args.video_id, args.config_key)
    _require_deterministic_inputs(paths)
    with workspace_lock(paths, "bundle"):
        manifest = _load_manifest(paths)
        input_hashes = _hash_inputs({"metadata": paths.metadata_path, "aligned": paths.aligned_path})
        stage_config = {"schema_version": SCHEMA_VERSION}
        if not _stage_reusable(manifest, "bundle", input_hashes, stage_config) or not paths.prompt_path.is_file():
            values = _stage_values(paths)
            _, returned = _execute_stage(
                "bundle",
                paths,
                manifest,
                values=values,
                input_hashes=input_hashes,
                expected_config=stage_config,
                output_paths=(paths.prompt_path,),
                positional=(paths.metadata_path, paths.aligned_path, paths.prompt_path),
            )
            # A changed prompt is not safe to pair with an old semantic result.
            paths.reconciliation_result_path.unlink(missing_ok=True)
            for dependent in ("finalize", "validate"):
                record = _stage_record(manifest, dependent)
                if record:
                    record["status"] = "pending"
                    record["ended_at"] = utc_now()
                    record["error"] = {"message": "invalidated by bundle"}
            atomic_write_json(paths.manifest_path, manifest)
        output = {
            "video_id": args.video_id,
            "config_key": args.config_key,
            "prompt": str(paths.prompt_path),
            "reconciliation_prompt": str(paths.prompt_path),
            "state": "RECONCILIATION_REQUIRED",
        }
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 2


def _finalize(args: argparse.Namespace) -> int:
    paths = workspace_paths(args.workspace, args.video_id, args.config_key)
    _require_deterministic_inputs(paths)
    if not paths.reconciliation_result_path.is_file():
        raise CLIError(f"missing reconciliation result: {paths.reconciliation_result_path}; run bundle and a fresh-context reviewer first")
    with workspace_lock(paths, "finalize"):
        manifest = _load_manifest(paths)
        input_hashes = _hash_inputs(
            {"aligned": paths.aligned_path, "reconciliation": paths.reconciliation_result_path}
        )
        config = {"schema_version": SCHEMA_VERSION}
        if not _stage_reusable(manifest, "finalize", input_hashes, config) or any(
            not path.is_file() for path in paths.final_paths
        ):
            values = _stage_values(paths)
            _execute_stage(
                "finalize",
                paths,
                manifest,
                values=values,
                input_hashes=input_hashes,
                expected_config=config,
                output_paths=paths.final_paths,
                positional=(paths.metadata_path, paths.aligned_path, paths.reconciliation_result_path, paths.config_root),
            )
            paths.quality_gate_path.unlink(missing_ok=True)
            record = _stage_record(manifest, "validate")
            if record:
                record["status"] = "pending"
                record["ended_at"] = utc_now()
                record["error"] = {"message": "invalidated by finalize"}
            atomic_write_json(paths.manifest_path, manifest)
        output = {
            "video_id": args.video_id,
            "config_key": args.config_key,
            "artifacts": {name: str(path) for name, path in (
                ("canonical", paths.canonical_path),
                ("readable", paths.readable_path),
                ("audit", paths.audit_path),
            )},
            "state": "FINALIZED",
        }
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


def _extract_state(value: Any) -> str | None:
    if isinstance(value, str) and value in {
        "TRANSCRIPT_READY",
        "TRANSCRIPT_READY_WITH_WARNINGS",
        "TRANSCRIPT_NOT_READY",
    }:
        return value
    if isinstance(value, Mapping):
        for key in ("state", "readiness", "quality_state"):
            state = _extract_state(value.get(key))
            if state:
                return state
    else:
        for key in ("state", "readiness", "quality_state"):
            state = _extract_state(getattr(value, key, None))
            if state:
                return state
    return None


def _validate(args: argparse.Namespace) -> int:
    paths = workspace_paths(args.workspace, args.video_id, args.config_key)
    with workspace_lock(paths, "validate"):
        manifest = _load_manifest(paths)
        input_hashes = _hash_inputs(
            {
                "canonical": paths.canonical_path,
                "readable": paths.readable_path,
                "audit": paths.audit_path,
            }
        )
        config = {"schema_version": SCHEMA_VERSION}
        result: Any = None
        captured = io.StringIO()
        error: str | None = None
        try:
            function = _find_stage_callable("validate")
            values = _stage_values(paths)
            # A validator may print diagnostics; keep the readiness line first.
            with contextlib.redirect_stdout(captured):
                result = _call_compatible(
                    function,
                    values,
                    (paths.metadata_path, paths.aligned_path, paths.reconciliation_result_path, paths.config_root),
                )
        except Exception as exc:
            error = str(exc).strip() or exc.__class__.__name__
        state = _extract_state(result)
        if state is None and paths.quality_gate_path.is_file():
            try:
                state = _extract_state(read_json(paths.quality_gate_path))
            except CLIError:
                state = None
        if state is None:
            state = "TRANSCRIPT_NOT_READY"
        status = "success" if state != "TRANSCRIPT_NOT_READY" and error is None else "failed"
        output_paths = (paths.quality_gate_path, paths.audit_path)
        _set_stage_record(
            paths,
            manifest,
            "validate",
            status=status,
            input_hashes=input_hashes,
            output_paths=output_paths,
            stage_config=config,
            error=error or ("quality gate rejected transcript" if status == "failed" else None),
        )
        # This must be the first line emitted by validate, including on failure.
        print(state)
        print(f"quality_gate: {paths.quality_gate_path}")
        print(f"audit: {paths.audit_path}")
        if error:
            print(f"error: {error}", file=sys.stderr)
        return 0 if status == "success" else 1


def _prepare_command(
    workspace: Path,
    url: str,
    settings: Mapping[str, Any],
    force_stage: str | None = None,
) -> str:
    parts = [
        "python -m scripts.run prepare",
        shlex.quote(url),
        "--workspace",
        shlex.quote(str(workspace)),
        "--language",
        shlex.quote(str(settings.get("language", DEFAULT_LANGUAGE))),
        "--model",
        shlex.quote(str(settings.get("model", DEFAULT_MODEL))),
        "--device",
        shlex.quote(str(settings.get("device", DEFAULT_DEVICE))),
        "--compute-type",
        shlex.quote(str(settings.get("compute_type", DEFAULT_COMPUTE_TYPE))),
    ]
    if force_stage:
        parts.extend(("--force-stage", force_stage))
    return " ".join(parts)


def _simple_command(name: str, workspace: Path, video_id: str, config_key_value: str) -> str:
    return " ".join(
        (
            "python -m scripts.run",
            name,
            "--workspace",
            shlex.quote(str(workspace)),
            "--video-id",
            shlex.quote(video_id),
            "--config-key",
            shlex.quote(config_key_value),
        )
    )


def _status(args: argparse.Namespace) -> int:
    paths = workspace_paths(args.workspace, args.video_id, args.config_key)
    if paths.manifest_path.is_file():
        manifest = _load_manifest(paths)
    else:
        manifest = {
            "video_id": args.video_id,
            "config_key": args.config_key,
            "canonical_url": canonical_youtube_url(args.video_id),
            "settings": canonical_settings(),
            "stages": {},
        }
    stages = manifest.get("stages", {})
    earliest: str | None = None
    stage_status: str | None = None
    for stage in STAGE_ORDER:
        record = stages.get(stage) if isinstance(stages, Mapping) else None
        status = record.get("status") if isinstance(record, Mapping) else None
        if status != "success":
            earliest = stage
            stage_status = status or "incomplete"
            break
        outputs = record.get("output_hashes", {})
        if not isinstance(outputs, Mapping) or any(
            not Path(name).is_file() or sha256_file(name) != expected
            for name, expected in outputs.items()
        ):
            earliest = stage
            stage_status = "incomplete"
            break
    settings = manifest.get("settings") if isinstance(manifest.get("settings"), Mapping) else canonical_settings()
    if earliest is None:
        state = "TRANSCRIPT_READY"
        next_command = None
    elif earliest in DETERMINISTIC_STAGES:
        state = "INCOMPLETE"
        next_command = _prepare_command(
            paths.workspace,
            str(manifest.get("canonical_url") or canonical_youtube_url(args.video_id)),
            settings,
            earliest,
        )
    elif earliest == "bundle":
        state = "RECONCILIATION_REQUIRED"
        next_command = _simple_command("bundle", paths.workspace, args.video_id, args.config_key)
    elif earliest == "finalize":
        state = "RECONCILIATION_REQUIRED"
        next_command = _simple_command("finalize", paths.workspace, args.video_id, args.config_key)
    else:
        state = "TRANSCRIPT_NOT_READY"
        next_command = _simple_command("validate", paths.workspace, args.video_id, args.config_key)
    quality_gate = None
    if paths.quality_gate_path.is_file():
        try:
            quality_gate = read_json(paths.quality_gate_path)
            gate_state = _extract_state(quality_gate)
            if gate_state:
                state = gate_state
        except CLIError:
            pass
    output = {
        "video_id": args.video_id,
        "config_key": args.config_key,
        "state": state,
        "earliest_stage": earliest,
        "stage_status": stage_status,
        "next_command": next_command,
        "manifest": str(paths.manifest_path),
    }
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.run",
        description="Run the deterministic YouTube transcript reconstruction lifecycle.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare", help="ingest, transcribe, and align one video")
    prepare.add_argument("url", help="YouTube video URL or bare 11-character video id")
    prepare.add_argument("--workspace", required=True, type=Path)
    prepare.add_argument("--language", default=DEFAULT_LANGUAGE)
    prepare.add_argument("--model", default=DEFAULT_MODEL)
    prepare.add_argument("--device", default=DEFAULT_DEVICE)
    prepare.add_argument("--compute-type", default=DEFAULT_COMPUTE_TYPE)
    prepare.add_argument("--force-stage", choices=DETERMINISTIC_STAGES)
    prepare.set_defaults(handler=_prepare)

    for command, handler, help_text in (
        ("bundle", _bundle, "create a fresh-context reconciliation prompt"),
        ("finalize", _finalize, "render deterministic final artifacts"),
        ("validate", _validate, "run the independent quality gate"),
        ("status", _status, "report the earliest incomplete stage"),
    ):
        command_parser = subparsers.add_parser(command, help=help_text)
        command_parser.add_argument("--workspace", required=True, type=Path)
        command_parser.add_argument("--video-id", required=True)
        command_parser.add_argument("--config-key", required=True)
        command_parser.set_defaults(handler=handler)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        print("error: interrupted", file=sys.stderr)
        return 1
    except CLIError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # Keep dependency/runtime failures concise for hosts.
        message = str(exc).strip() or exc.__class__.__name__
        print(f"error: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
