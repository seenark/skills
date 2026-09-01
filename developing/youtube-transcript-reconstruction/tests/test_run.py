from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts.models import write_json_atomic
from scripts.reconcile_bundle import create_bundle
from scripts.run import atomic_write_json, canonical_settings, _new_manifest, workspace_paths
from test_validation import make_workspace

VIDEO_ID = "dBHOEIqqijU"
CONFIG_KEY = "0000000000000000"


def invoke(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "scripts.run", *args],
        text=True,
        capture_output=True,
        check=False,
    )


def test_explicit_cli_lifecycle(tmp_path: Path) -> None:
    metadata, aligned, result, config_root = make_workspace(tmp_path)
    original_result = json.loads(result.read_text(encoding="utf-8"))
    for name in ("canonical.json", "readable.md", "audit.json", "quality-gate.json", "reconciliation-result.json"):
        (config_root / name).unlink(missing_ok=True)
    paths = workspace_paths(tmp_path, VIDEO_ID, CONFIG_KEY)
    manifest = _new_manifest(paths, f"https://www.youtube.com/watch?v={VIDEO_ID}", canonical_settings())
    atomic_write_json(paths.manifest_path, manifest)

    bundled = invoke("bundle", "--workspace", str(tmp_path), "--video-id", VIDEO_ID, "--config-key", CONFIG_KEY)
    assert bundled.returncode == 2
    bundle_payload = json.loads(bundled.stdout)
    assert bundle_payload["state"] == "RECONCILIATION_REQUIRED"
    bundle_hashes = create_bundle(metadata, aligned, config_root / "reconciliation-prompt.md")["input_hashes"]
    original_result["input_hashes"] = bundle_hashes
    write_json_atomic(result, original_result)

    finalized = invoke("finalize", "--workspace", str(tmp_path), "--video-id", VIDEO_ID, "--config-key", CONFIG_KEY)
    assert finalized.returncode == 0, finalized.stderr
    validated = invoke("validate", "--workspace", str(tmp_path), "--video-id", VIDEO_ID, "--config-key", CONFIG_KEY)
    assert validated.returncode == 0, validated.stderr
    assert validated.stdout.splitlines()[0] == "TRANSCRIPT_READY"


def test_prepare_reuses_stage_adapters_without_network(tmp_path: Path, monkeypatch, capsys) -> None:
    import scripts.ingest as ingest_module
    import scripts.run as run_module
    import scripts.transcribe as transcribe_module

    def fake_ingest(url_or_id, workspace, requested_language="th", **kwargs):
        root = Path(workspace) / VIDEO_ID
        source = root / "source"
        source.mkdir(parents=True, exist_ok=True)
        caption = source / "source.th.manual.vtt"
        caption.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nhello\n", encoding="utf-8")
        audio = source / "audio.m4a"
        audio.write_bytes(b"audio")
        metadata = root / "metadata.json"
        metadata.write_text(json.dumps({"schema_version": "1.0", "video_id": VIDEO_ID, "canonical_url": f"https://www.youtube.com/watch?v={VIDEO_ID}", "requested_language": requested_language, "warnings": []}), encoding="utf-8")
        return {"metadata_path": str(metadata), "caption_path": str(caption), "audio_path": str(audio), "native_audio_path": str(audio)}

    def fake_transcribe(audio_path, output_path, **kwargs):
        write_json_atomic(Path(output_path), {"schema_version": "1.0", "video_id": VIDEO_ID, "config_key": kwargs.get("config_key"), "audio_path": str(audio_path), "audio_sha256": "a" * 64, "model": "test", "language": "th", "device": "cpu", "compute_type": "int8", "segments": [{"id": 0, "start": 0.0, "end": 1.0, "text": "hello", "words": []}]})
        return {"output_path": str(output_path)}

    monkeypatch.setattr(ingest_module, "ingest", fake_ingest)
    monkeypatch.setattr(transcribe_module, "transcribe", fake_transcribe)
    args = run_module.build_parser().parse_args(["prepare", f"https://www.youtube.com/watch?v={VIDEO_ID}&t=163s", "--workspace", str(tmp_path)])
    assert run_module._prepare(args) == 2
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["video_id"] == VIDEO_ID
    assert payload["state"] == "RECONCILIATION_REQUIRED"
    paths = workspace_paths(tmp_path, VIDEO_ID, payload["config_key"])
    assert paths.manifest_path.is_file()
    assert paths.aligned_path.is_file()
