from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.transcribe import TranscriptionError, transcribe_audio


class FakeWhisper:
    init_kwargs = None

    def __init__(self, **kwargs):
        type(self).init_kwargs = kwargs

    def transcribe(self, path, **kwargs):
        return [
            SimpleNamespace(
                id=0,
                start=0.0,
                end=1.0,
                text="สวัสดี",
                words=[SimpleNamespace(word="สวัสดี", start=0.0, end=1.0, probability=0.9)],
                avg_logprob=-0.2,
                no_speech_prob=0.01,
            )
        ], {"language": "th"}


class EmptyWhisper:
    def __init__(self, **kwargs):
        pass

    def transcribe(self, path, **kwargs):
        return [], None


def test_transcribe_keeps_words_and_resolves_cpu_defaults(tmp_path: Path) -> None:
    audio = tmp_path / "audio.m4a"
    audio.write_bytes(b"audio")
    output = tmp_path / "whisper.json"
    result = transcribe_audio(
        audio,
        output,
        video_id="dBHOEIqqijU",
        config_key="0000000000000000",
        device="cpu",
        compute_type="auto",
        model_factory=FakeWhisper,
    )
    assert result["compute_type"] == "int8"
    assert result["segments"][0]["words"][0]["probability"] == 0.9
    assert output.is_file()
    assert FakeWhisper.init_kwargs["device"] == "cpu"


def test_empty_whisper_run_is_fatal(tmp_path: Path) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"audio")
    with pytest.raises(TranscriptionError, match="empty"):
        transcribe_audio(audio, model_factory=EmptyWhisper, device="cpu")
