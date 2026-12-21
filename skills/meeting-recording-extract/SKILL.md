---
name: meeting-recording-extract
description: Turn a long meeting or screen recording (video/audio, Thai or English) into agent-readable files, a timestamped transcript plus deduplicated screen frames. Use when handed a big .mov/.mp4/.m4a of a meeting, demo, or walkthrough to mine for requirements, decisions, or action items.
---

# Meeting recording extract

Output: one folder an agent can read without the video: timestamped transcript, frames matched to time, README.

## Steps

Put everything under `<video dir>/extracted/`. Run any job longer than a minute as a named, deadline-free service (bash `name` + `ready` log regex); plain background jobs die at the tool deadline.

1. **Probe**: `ffprobe` duration, codecs. Check `ffmpeg`, `uv` exist.
2. **Audio**: `ffmpeg -nostdin -y -i IN -vn -ac 1 -ar 16000 audio.wav`.
3. **Frames**: sample every 10 s, keep only changed screens, log timestamps:
   `ffmpeg -nostdin -y -i IN -an -vf "fps=1/10,mpdecimate=hi=768:lo=512:frac=0.1,showinfo,scale=1280:-1" -fps_mode vfr -q:v 4 frames/f_%05d.jpg 2> frames.log`
   Then rename each file to `tHH-MM-SS.jpg` using the n-th `pts_time` in `frames.log` (`pts_time` is already seconds), and write `frames/INDEX.md`. Done when the file count equals the pts count.
4. **Transcript**: Thai audio → `scripts/transcribe_openthai.py` (local, CPU, ~1 min per 2 h). It writes `transcript.md` as `[hh:mm:ss] text` per ≤20 s piece. Other languages → `uvx --from mlx-whisper mlx_whisper audio.wav --model mlx-community/whisper-large-v3-mlx --output-format all --output-dir transcript`.
5. **Compare** on a sample from the 1 h mark: if the transcript misses the project's own terms, run a second engine and reconcile (step 6).
6. **Reconcile** (when quality matters): split both transcripts by time window, hand each window to a subagent with the project glossary, ask for one merged, spaced, term-corrected text per window. Done when every window of the recording has a merged block.
7. **README.md** in the folder: file list, engine used, "match a transcript time to the nearest frame at or before it".

## Engine facts

- `whisper-large-v3-turbo` gives poor Thai (distilled decoder); prefer full `large-v3` or OpenThai.
- OpenThai 2.1 ASR Edge (`iapp/OpenThai2.1-ASR-Edge-20261205`): better long Thai sentences, but no spaces, no punctuation, no custom vocabulary, digits spelled as Thai words, English product names sometimes wrong (OIC → "WiCA"). Licence: free for research/testing; commercial use by large organisations needs iApp Enterprise License. Check before using on client work.
- Tesseract ships English only; Thai slide text needs `tesseract-lang` or reading frames as images.
- Cloud ASR (OpenAI `gpt-4o-transcribe`, Chirp) is accurate but sends meeting audio off-machine; ask first.
- ffmpeg 8: use `-fps_mode vfr`, not `-vsync`.
