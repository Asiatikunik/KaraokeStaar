"""Transposition (pitch shifting) et analyse musicale indicative.

Transposition : filtre FFmpeg « rubberband » (bibliothèque Rubber Band, libre).
Il change la hauteur sans changer le tempo ni la durée : les horaires des paroles
restent valables, aucun modèle IA n'est relancé. Le facteur appliqué à la hauteur
est 2^(n/12) pour n demi-tons.

Analyse (sans IA, traitement du signal classique) :
- tonalité : profil de chroma (énergie des 12 notes) comparé aux profils de
  Krumhansl-Schmuckler majeur/mineur ;
- tessiture de la voix principale : fréquence fondamentale (algorithme YIN) sur la
  piste voix séparée, aux instants où la voix est assez forte.
Ces estimations aident à choisir une transposition ; elles ne décident pas à ta place.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

from .outils import executer, ffmpeg_exe

NOTES = ["Do", "Do#", "Ré", "Ré#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]
MAJEUR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINEUR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
MIN_DT, MAX_DT = -6, 6


# --- Versions demandées -------------------------------------------------------------

class VersionInvalide(ValueError):
    pass


def resoudre_versions(versions: list, presets: dict) -> list[tuple[int, str]]:
    """Traduit ["original", "Tông Nữ", -2] en [(0, ""), (5, "Tông Nữ"), (-2, "")]."""
    res = []
    for v in versions:
        nom = ""
        if isinstance(v, str) and v.strip().lower() in ("original", "originale", "0"):
            n = 0
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            n = v
        elif isinstance(v, str) and re.fullmatch(r"[+-]?\d+", v.strip()):
            n = int(v)
        elif isinstance(v, str) and v in presets:
            n, nom = presets[v], v
        else:
            connus = ", ".join(presets) or "aucun"
            raise VersionInvalide(f"version inconnue « {v} » (presets définis : {connus}). "
                                  "Définis-la dans <chanson>.toml, section [presets].")
        if n != int(n) or not MIN_DT <= int(n) <= MAX_DT:
            raise VersionInvalide(f"transposition {n} hors limites ({MIN_DT} à +{MAX_DT} demi-tons, entiers)")
        if (int(n), nom) not in res:
            res.append((int(n), nom))
    return res


def etiquette(n: int, nom: str) -> str:
    """Texte court affiché / ajouté au nom de fichier ; vide pour l'original."""
    if n == 0 and not nom:
        return ""
    signe = f"{n:+d}" if n else "0"
    return f"{nom} {signe}" if nom else f"{signe} demi-tons"


# --- Transposition ------------------------------------------------------------------

def transposer(cfg: dict, source: Path, cible: Path, demi_tons: int) -> None:
    tr = cfg["transposition"]
    facteur = 2 ** (demi_tons / 12)
    filtre = (f"rubberband=pitch={facteur:.10f}:tempo=1:pitchq={tr.get('qualite', 'quality')}"
              f":formant={tr.get('formants', 'shifted')}:channels=together")
    tmp = cible.with_name(cible.stem + ".tmp.flac")
    executer([ffmpeg_exe(cfg), "-y", "-v", "error", "-i", source, "-af", filtre,
              "-c:a", "flac", "-sample_fmt", "s32", tmp])
    tmp.replace(cible)


# --- Analyse ------------------------------------------------------------------------

def nom_note(midi: float) -> str:
    m = int(round(midi))
    return f"{NOTES[m % 12]}{m // 12 - 1}"


def tonalite(y: np.ndarray, sr: int) -> dict:
    import librosa
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=4096).mean(axis=1)
    meilleurs = []
    for mode, profil in (("majeur", MAJEUR), ("mineur", MINEUR)):
        for t in range(12):
            r = np.corrcoef(chroma, np.roll(profil, t))[0, 1]
            meilleurs.append((r, t, mode))
    meilleurs.sort(reverse=True)
    r, t, mode = meilleurs[0]
    return {"tonique": t, "mode": mode, "nom": f"{NOTES[t]} {mode}", "confiance": round(float(r), 2),
            "alternative": f"{NOTES[meilleurs[1][1]]} {meilleurs[1][2]}"}


def tessiture(voix: np.ndarray, sr: int) -> dict | None:
    import librosa
    y = librosa.resample(voix, orig_sr=sr, target_sr=16000)
    hop = 320
    f0 = librosa.yin(y, fmin=65, fmax=1050, sr=16000, frame_length=2048, hop_length=hop)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop)[0][: len(f0)]
    f0 = f0[: len(rms)]
    if rms.max() <= 0:
        return None
    voisees = f0[rms > max(0.02, 0.25 * np.percentile(rms, 95))]
    if len(voisees) < 50:
        return None
    midi = 69 + 12 * np.log2(voisees / 440.0)
    bas, med, haut = np.percentile(midi, [10, 50, 90])
    return {"bas": float(bas), "mediane": float(med), "haut": float(haut),
            "texte": f"{nom_note(bas)}–{nom_note(haut)} (médiane {nom_note(med)})"}


def analyser(instrumental: np.ndarray, voix: np.ndarray, sr: int) -> dict:
    mono_i = instrumental.mean(axis=1) if instrumental.ndim == 2 else instrumental
    mono_v = voix.mean(axis=1) if voix.ndim == 2 else voix
    return {"tonalite": tonalite(mono_i.astype(np.float32), sr),
            "tessiture": tessiture(mono_v.astype(np.float32), sr)}


def rapport_analyse(analyse: dict, versions: list[tuple[int, str]]) -> str:
    ton, tess = analyse["tonalite"], analyse.get("tessiture")
    lignes = ["Analyse indicative (traitement du signal, peut se tromper) :",
              f"  Tonalité estimée : {ton['nom']} (confiance {ton['confiance']}, sinon {ton['alternative']})",
              f"  Voix principale  : {tess['texte'] if tess else 'non mesurable'}", "",
              "Effet des transpositions (-6 à +6) :"]
    for n in range(MIN_DT, MAX_DT + 1):
        t = f"{NOTES[(ton['tonique'] + n) % 12]} {ton['mode']}"
        v = (f" ; voix {nom_note(tess['bas'] + n)}–{nom_note(tess['haut'] + n)}" if tess else "")
        marque = " <- " + ", ".join(etiquette(x, nom) or "original" for x, nom in versions if x == n) \
            if any(x == n for x, _ in versions) else ""
        lignes.append(f"  {n:+d} : {t}{v}{marque}")
    lignes += ["", "Repère : chanter confortablement dépend de chaque voix ; teste avec 'karaoke apercu'."]
    return "\n".join(lignes) + "\n"


def demi_tons_vers_facteur(n: int) -> float:
    return math.pow(2, n / 12)
