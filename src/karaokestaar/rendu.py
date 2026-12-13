"""Rendu MP4 avec FFmpeg : fond + sous-titres ASS (libass) + instrumentale, puis contrôle."""
from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from pathlib import Path

from .outils import ErreurFFmpeg, executer, ffmpeg_exe, ffprobe

log = logging.getLogger("karaoke")
# Sous Windows, libass lit directement les polices système ; ailleurs, fontconfig s'en charge.
DOSSIER_POLICES = "C\\:/Windows/Fonts" if os.name == "nt" else ""


@lru_cache(maxsize=1)
def _nvenc_disponible(exe: str) -> bool:
    try:
        executer([exe, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                  "-c:v", "h264_nvenc", "-f", "null", "-"])
        return True
    except ErreurFFmpeg:
        return False


def options_encodeur(cfg: dict) -> list[str]:
    v = cfg["video"]
    enc = v.get("encodeur", "auto")
    if enc == "auto":
        enc = "h264_nvenc" if _nvenc_disponible(str(ffmpeg_exe(cfg))) else "libx264"
    q = str(v.get("qualite", 21))
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", q, "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", q]


def _entree_fond(cfg: dict, duree: float) -> tuple[list[str], str]:
    st, v = cfg["style"], cfg["video"]
    W, H, ips = v["largeur"], v["hauteur"], v["ips"]
    fond = str(st.get("fond", "#000000"))
    if re.fullmatch(r"#?[0-9A-Fa-f]{6}", fond):
        return (["-f", "lavfi", "-i", f"color=c=0x{fond.lstrip('#')}:s={W}x{H}:r={ips}:d={duree:.3f}"], "")
    image = Path(fond)
    if not image.exists():
        raise FileNotFoundError(f"image de fond introuvable : {image}")
    filtre = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
    return (["-loop", "1", "-framerate", str(ips), "-t", f"{duree:.3f}", "-i", str(image)], filtre)


def rendre(cfg: dict, ass: Path, audio: Path, cible: Path, duree: float,
           debut: float = 0.0, extrait: float | None = None) -> None:
    """Assemble la vidéo. `debut`/`extrait` produisent une courte préécoute.

    FFmpeg est lancé depuis le dossier du fichier .ass pour éviter l'échappement
    des chemins Windows (« C: ») dans le filtre subtitles.
    """
    longueur = extrait if extrait else duree
    entree_fond, pre = _entree_fond(cfg, longueur)
    # En préécoute, on décale l'horloge vidéo pour que les sous-titres correspondent à l'extrait.
    decal = f"setpts=PTS+{debut:.3f}/TB," if debut else ""
    recal = ",setpts=PTS-STARTPTS" if debut else ""
    polices = f":fontsdir='{DOSSIER_POLICES}'" if DOSSIER_POLICES else ""
    filtre = f"[0:v]{pre}{decal}subtitles=f={ass.name}{polices}{recal},format=yuv420p[v]"
    tmp = cible.with_name(cible.stem + ".partiel.mp4")
    cible.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_exe(cfg), "-y", "-v", "error", *entree_fond]
    if debut:
        cmd += ["-ss", f"{debut:.3f}"]
    cmd += ["-t", f"{longueur:.3f}", "-i", audio.resolve(),
            "-filter_complex", filtre, "-map", "[v]", "-map", "1:a",
            *options_encodeur(cfg), "-c:a", "aac", "-b:a", cfg["video"].get("audio_debit", "320k"),
            "-t", f"{longueur:.3f}", "-movflags", "+faststart", tmp.resolve()]
    executer(cmd, cwd=ass.parent)
    os.replace(tmp, cible)


def controler(cfg: dict, video: Path, duree_attendue: float) -> list[str]:
    """Contrôle qualité automatique : flux, résolution, durée. Renvoie les problèmes."""
    info = ffprobe(cfg, video)
    pb = []
    v = [s for s in info["streams"] if s["codec_type"] == "video"]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not v or not a:
        return ["flux vidéo ou audio manquant"]
    W, H = cfg["video"]["largeur"], cfg["video"]["hauteur"]
    if (v[0]["width"], v[0]["height"]) != (W, H):
        pb.append(f"résolution {v[0]['width']}x{v[0]['height']} au lieu de {W}x{H}")
    duree = float(info["format"]["duration"])
    if abs(duree - duree_attendue) > 0.15:
        pb.append(f"durée {duree:.2f} s au lieu de {duree_attendue:.2f} s")
    da, dv = float(a[0].get("duration", duree)), float(v[0].get("duration", duree))
    if abs(da - dv) > 0.1:
        pb.append(f"écart audio/vidéo de {abs(da - dv) * 1000:.0f} ms")
    return pb
