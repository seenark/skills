from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


@pytest.mark.integration
def test_completed_golden_workspace_is_ready() -> None:
    if os.environ.get("RUN_GOLDEN") != "1":
        pytest.skip("set RUN_GOLDEN=1 after completing the network/inference workflow")
    workspace = Path(os.environ["GOLDEN_WORKSPACE"]).expanduser()
    video_root = workspace / "dBHOEIqqijU"
    config_key = os.environ.get("GOLDEN_CONFIG_KEY")
    if config_key:
        config_root = video_root / config_key
    else:
        candidates = sorted(path for path in video_root.iterdir() if path.is_dir() and (path / "canonical.json").is_file())
        assert len(candidates) == 1, "set GOLDEN_CONFIG_KEY when the workspace has multiple configurations"
        config_root = candidates[0]
    canonical = json.loads((config_root / "canonical.json").read_text(encoding="utf-8"))
    gate = json.loads((config_root / "quality-gate.json").read_text(encoding="utf-8"))
    text = " ".join(segment["text"] for segment in canonical["segments"])
    lowered = text.casefold()
    for entity in ("puma", "nitro", "runner's loop", "pumagrip"):
        assert entity in lowered
    for numeric in ("10 us", "9 uk", "280 mm", "28.0 cm", "265 mm", "26.5 cm", "227 g", "38", "30", "8", "5,400"):
        assert numeric.casefold() in lowered
    assert "280 cm" not in lowered
    assert {segment["id"] for segment in canonical["segments"]}
    assert gate["state"] in {"TRANSCRIPT_READY", "TRANSCRIPT_READY_WITH_WARNINGS"}
