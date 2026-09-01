from __future__ import annotations

from pathlib import Path

import pytest

from scripts.run import (
    WorkspaceLockError,
    _new_manifest,
    _set_stage_record,
    _stage_reusable,
    canonical_settings,
    sha256_file,
    workspace_lock,
    workspace_paths,
)

VIDEO_ID = "dBHOEIqqijU"
CONFIG_KEY = "0000000000000000"


def test_successful_stage_reuses_matching_hashes(tmp_path: Path) -> None:
    paths = workspace_paths(tmp_path, VIDEO_ID, CONFIG_KEY)
    output = paths.config_root / "stage-output.json"
    output.parent.mkdir(parents=True)
    output.write_text("stable", encoding="utf-8")
    manifest = _new_manifest(paths, f"https://www.youtube.com/watch?v={VIDEO_ID}", canonical_settings())
    inputs = {"input": "hash"}
    config = {"algorithm_version": "1.0"}
    _set_stage_record(paths, manifest, "align", status="success", input_hashes=inputs, output_paths=(output,), stage_config=config)
    before = output.stat().st_mtime_ns
    assert _stage_reusable(manifest, "align", inputs, config)
    assert output.stat().st_mtime_ns == before
    output.write_text("changed", encoding="utf-8")
    assert not _stage_reusable(manifest, "align", inputs, config)


def test_lock_reports_existing_owner(tmp_path: Path) -> None:
    paths = workspace_paths(tmp_path, VIDEO_ID, CONFIG_KEY)
    with workspace_lock(paths, "first"):
        with pytest.raises(WorkspaceLockError, match="workspace lock is active"):
            with workspace_lock(paths, "second"):
                pass
