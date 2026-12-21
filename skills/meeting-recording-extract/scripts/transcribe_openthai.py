#!/usr/bin/env python
"""Thai transcript with OpenThai 2.1 ASR Edge (ONNX, CPU). Usage: transcribe_openthai.py audio.wav out.md [max_piece_s=20]
Needs: uv. Creates ./.openthai/{venv,model} on first run."""
import os, subprocess, sys

root = os.path.abspath(".openthai")
py = f"{root}/venv/bin/python"
if os.path.abspath(sys.executable) != os.path.abspath(py):
    if not os.path.exists(py):
        subprocess.run(["uv", "venv", "-q", f"{root}/venv"], check=True)
        subprocess.run(["uv", "pip", "install", "-q", "--python", py, "onnxruntime", "sentencepiece",
                        "soundfile", "numpy", "huggingface_hub"], check=True)
    os.execv(py, [py, *sys.argv])

from huggingface_hub import snapshot_download
model = snapshot_download("iapp/OpenThai2.1-ASR-Edge-20261205", allow_patterns=["onnx/*"], local_dir=f"{root}/model")
sys.path.insert(0, f"{model}/onnx")
import edge_onnx as E

audio, out = sys.argv[1], sys.argv[2]
max_s = float(sys.argv[3]) if len(sys.argv) > 3 else 20.0  # model trained on <=30 s clips
m = E.EdgeASR(f"{model}/onnx", head="tdt", threads=os.cpu_count() or 8)
x = E.read_audio(audio)
cuts = [0] + E.split_at_pauses(x, 16000, max_s=max_s) + [len(x)]
ts = lambda s: "%02d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60)
with open(out, "w") as w:
    w.write("# Transcript (OpenThai 2.1 ASR Edge; no punctuation, speakers, or custom vocabulary)\n\n")
    for a, b in zip(cuts, cuts[1:]):
        t = m.transcribe(x[a:b])
        if t:
            w.write(f"[{ts(a // 16000)}] {t}\n"); w.flush()
