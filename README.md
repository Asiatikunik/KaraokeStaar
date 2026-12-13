# KaraokeStaar

**Local, private karaoke video generator.** Drop in legally obtained songs and get 1080p karaoke videos. The lead vocal is removed, the lyrics are highlighted word by word, and the next line is shown in advance. Everything runs on your own machine: no subscription, no paid API, no upload, no automatic publishing.

> Status: personal project, early stage (v0.1). Tested on Windows 11 with an NVIDIA RTX 2070 (8 GB).

## Features

- **One command, whole folder**: batch processing with caching, crash-safe resume, and per-song error isolation. Each run ends with a summary report (timings, GPU memory).
- **Stem separation**: instrumental, backing vocals and lead vocal, each with its own volume (BS-RoFormer + Mel-RoFormer karaoke via [audio-separator](https://github.com/nomadkaraoke/python-audio-separator)). A safety check drops the backing track when the lead/backing split looks unreliable.
- **Word-level lyric sync**:
  - with your own lyrics, a global CTC forced alignment (wav2vec2) places every word;
  - without lyrics, [WhisperX](https://github.com/m-bain/whisperX) transcribes and aligns, with a filter against Whisper hallucinations on non-vocal passages.
- **Karaoke rendering**: ASS subtitles (`\kf` progressive fill) rendered by FFmpeg/libass, with NVENC encoding when available. Includes a two-line layout, a countdown after long breaks, and a title card.
- **Human in the loop**: every step writes an editable intermediate file (lyrics `.txt`, word timings `sync.json` with a global offset, per-song `.toml`). Edits only re-run what is needed: changing a volume or a timing never re-runs the AI models.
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
git clone <this repository> KaraokeStaar
cd KaraokeStaar
uv sync                                         # installs PyTorch (CUDA 12.6), WhisperX, audio-separator…
copy config\local.example.toml config\local.toml # then edit your folders and FFmpeg path
.venv\Scripts\karaoke modeles --langues fr,en    # one-time model download (the only networked command)
.venv\Scripts\karaoke verifier                   # checks FFmpeg, GPU, models and folders
```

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
- Model weights are downloaded by each user from their original sources and have **their own licenses**. Some are non-commercial (CC BY-NC 4.0), and some have no declared license. See [docs/TIERS-ET-DROITS.md](docs/TIERS-ET-DROITS.md).
- Songs, lyrics and the karaoke videos made from them are copyrighted works. Use only legally obtained files, keep the results private, and clear the rights before any public sharing. KaraokeStaar never publishes anything.

## Author

Duy DANG. License: to be decided before any public release.
