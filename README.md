# KaraokeStaar

**Local, private karaoke video generator.** Drop in legally obtained songs and get 1080p karaoke videos. The lead vocal is removed, the lyrics are highlighted word by word, and the next line is shown in advance. Everything runs on your own machine: no subscription, no paid API, no upload, no automatic publishing. After a one-time model download, processing runs offline.

> Status: experimental personal project (v0.1). Tested on Windows 11 with an NVIDIA RTX 2070 (8 GB). See [Known limitations](#known-limitations).

## Features

- **One command, whole folder**: batch processing with caching, crash-safe resume, and per-song error isolation. Each run ends with a summary report (timings, GPU memory).
- **Stem separation**: instrumental, backing vocals and lead vocal, each with its own volume (BS-RoFormer + Mel-RoFormer karaoke via [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)). A safety check drops the backing track when the lead/backing split looks unreliable.
- **Word-level lyric sync**:
  - with your own lyrics, a global CTC forced alignment (wav2vec2) places every word;
  - without lyrics, [WhisperX](https://github.com/m-bain/whisperX) transcribes and aligns, with a filter against Whisper hallucinations on non-vocal passages.
- **Karaoke rendering**: ASS subtitles (`\kf` progressive fill) rendered by FFmpeg/libass, with NVENC encoding when available. Includes a two-line layout, a countdown after long breaks, and a title card.
- **Human in the loop**: you can provide the lyrics (`.txt`) and per-song settings (`.toml`) yourself; each run writes the word timings to `<output folder>/<song>/<song>.sync.json` (with a global offset). To correct them, copy that file next to the audio in the input folder, edit it and run again. Edits only re-run what is needed: changing a volume or a timing never re-runs the AI models. Without lyrics, the transcription is stored as an internal cache file, not as an editable `.txt`.
- **Key change**: -6 to +6 semitones, tempo and duration preserved (Rubber Band). Per-song presets (e.g. *Tông Nam / Tông Nữ*), an indicative key and vocal-range analysis, and short preview clips to compare keys before the full render.
- **Vocal assist**: the original lead vocal fades in softly on selected passages (manual, or automatic on phrase entries, phrase endings and long notes).
- **Multilingual lyrics**: sing some lines in another language (e.g. French + Vietnamese) on the same instrumental, with assisted, syllable-based timing.

## Requirements

- Windows 10/11 x64 (Linux x86_64 resolves but is untested)
- NVIDIA GPU with 8 GB VRAM recommended (CUDA 12 driver)
- Python 3.11 via [uv](https://github.com/astral-sh/uv)
- FFmpeg with `libass` and `rubberband` (e.g. the BtbN "gpl" builds)
- About 6 GB for models, plus about 100 MB of cache per song

## Installation

```powershell
git clone https://github.com/Asiatikunik/KaraokeStaar.git
cd KaraokeStaar
uv sync --locked                                # installs PyTorch (CUDA 12.6), WhisperX, audio-separator…
copy config\local.example.toml config\local.toml # then edit your folders and FFmpeg path
.venv\Scripts\karaoke modeles --langues fr,en    # one-time model download (the only networked command)
.venv\Scripts\karaoke verifier --langues fr,en   # offline check of FFmpeg, GPU, folders and every required model
```

`karaoke verifier` checks that each model file needed by your configuration is present (separation, backing-vocal split, Whisper, voice detection, alignment per language, NLTK data) and that the separation weights match the SHA-256 published by audio-separator. It does not load the models.

Only the source checkout with `uv sync` is supported: a standalone wheel would not find `config/default.toml`.

**Offline mode** (`hors_ligne = true`, the default): before processing, `karaoke run` and `karaoke apercu` check that every model the batch needs is present and refuse the batch otherwise, listing what is missing. During processing, DNS lookups (`socket.getaddrinfo`) and non-local connections (`socket.connect`) made from Python are refused with an explicit error (`AccesReseauRefuse`), including the model downloads attempted by audio-separator, torchaudio or NLTK. The guard is a safety net, not a sandbox: it does not cover `socket.gethostbyname`, UDP datagrams sent without connecting, traffic relayed by a proxy listening on this machine, or a native library opening its own sockets. If you need a hard guarantee, block the process in your firewall.

Optional: set `UV_CACHE_DIR` and `UV_PYTHON_INSTALL_DIR` to keep caches on a large drive.

## Usage

```powershell
karaoke run                          # convert every song in the input folder
karaoke run "path\to\song.mp3"       # one song
karaoke apercu "song.mp3" --versions "original,-2,+3"   # 20 s previews in several keys
```

For each `Song.mp3`, you can add the following files next to it:
- `Song.txt`: lyrics as sung (strongly recommended);
- `Song.vi.txt`: an alternative language, line by line;
- `Song.toml`: per-song settings;
- `Song.sync.json`: hand-corrected timings.

The full guide is in French: [docs/UTILISATION.md](docs/UTILISATION.md).

## How it works

```
audio → stems (instrumental / backing / lead) → lyrics alignment → sync.json → mix + key change → ASS → FFmpeg → MP4
```

Design notes, measurements and test results: [docs/DECISIONS-ET-MESURES.md](docs/DECISIONS-ET-MESURES.md) (French).

## Legal

- This repository contains **code only**: no audio, lyrics, videos or model weights.
- The MIT license covers **only the original source code of this repository**. Dependencies, tools and model weights keep their own terms, and **the full installed stack is neither MIT nor cleared for commercial use**:
  - `audio-separator` pulls in `diffq-fixed` (Windows) / `diffq` (Linux), licensed **CC BY-NC 4.0 (non-commercial)**;
  - the French and Vietnamese alignment models are **CC BY-NC 4.0**;
  - the separation weights (BS-RoFormer, Mel-RoFormer karaoke) have **no declared license**, so no right of use can be presumed, even for personal use;
  - FFmpeg builds with Rubber Band and x264 are GPL; FFmpeg is called as an external program and is not distributed here.

  Details and sources: [docs/TIERS-ET-DROITS.md](docs/TIERS-ET-DROITS.md).
- Songs, lyrics and the karaoke videos made from them are copyrighted works. Use only legally obtained files, keep the results private, and clear the rights before any public sharing. KaraokeStaar never publishes anything.

## Known limitations

- Experimental software: end-to-end runs were done by the author on one Windows machine; Linux and a fresh install from scratch are untested.
- Musical quality (separation, timing accuracy, key change) has not been independently assessed; it needs human listening. Performance figures in the docs are the author's own measurements, without attached raw logs.
- The cache trusts the work folder: do not run two batches on the same work folder at the same time. Writes are atomic (temporary file, then rename), but not synced to disk, so a power cut is not covered.
- Configuration files (`.toml`) are trusted local input: they choose paths and the FFmpeg binary.
- Two audio files with the same name (e.g. `song.mp3` and `song.wav`) are both refused: rename one.
- The render cache follows the lyrics, settings, separated stems, mix and background image, but not the content of the font files installed on the system.

## Author and license

Duy DANG. The source code is released under the [MIT License](LICENSE); see [Legal](#legal) for third-party components.
