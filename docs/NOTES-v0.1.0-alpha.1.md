# KaraokeStaar v0.1.0-alpha.1

**Experimental alpha, source code only.** KaraokeStaar is a local karaoke video generator: it removes the lead vocal from songs you obtained legally, aligns the lyrics word by word and renders 1080p videos on your own machine.

## Read before installing

- The MIT license covers **only the original source code** of this repository.
- The full installed stack is **neither MIT nor cleared for commercial use**: `diffq-fixed` / `diffq` and the French and Vietnamese alignment models are CC BY-NC 4.0, and the separation weights have no declared license. See [TIERS-ET-DROITS.md](https://github.com/Asiatikunik/KaraokeStaar/blob/v0.1.0-alpha.1/docs/TIERS-ET-DROITS.md) (French).
- No model, weight, binary, song, lyrics or video is included.
- Read the [known limitations](https://github.com/Asiatikunik/KaraokeStaar/blob/v0.1.0-alpha.1/docs/LIMITATIONS.md) (French; English summary in the [README](https://github.com/Asiatikunik/KaraokeStaar/blob/v0.1.0-alpha.1/README.md#alpha-limitations)).

## What is in this alpha

- Batch processing with caching, resume and per-song error isolation.
- Stem separation: instrumental, backing vocals, lead vocal.
- Word-level lyric sync from your own lyrics, or by transcription.
- ASS + FFmpeg rendering, key change (-6 to +6 semitones), previews, vocal assist, line-by-line multilingual montages.

## Changes since the initial v0.1 code

- MIT license file and third-party notices.
- Fixed: stale key change after a source file was replaced; render cache ignoring the effective mix and background; models reused with different settings; same-named files colliding; invalid timings accepted in `sync.json`.
- Offline mode now checks required models before processing and refuses the covered network calls. It is not a firewall.
- `karaoke verifier` checks every model required by the configuration.
- Caches created by the initial code are recomputed once.

## What has and has not been validated

- An independent audit of commit `ca6f148` re-ran the 50 automated tests with none skipped and fully decoded five existing videos, which are technically valid. Later changes cover documentation, comments and the version number.
- There was **no independent listening test**: judge the audio and the timing yourself.
- **No new full processing run from scratch** and **no fresh installation** were performed.

## Requirements and support

Windows with an NVIDIA GPU is the only platform the author has run (Windows 11, RTX 2070 8 GB). A fresh install from scratch has not been tested. Linux has not been validated. No processing time is guaranteed.

Install from the source checkout with `uv sync`; a standalone wheel is not supported.
