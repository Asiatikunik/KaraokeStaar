"""Mixage final : instrumentale + chœurs + voix principale (assistance), sans IA.

Les trois pistes viennent de la séparation (mise en cache). Changer un volume ou
les passages d'assistance ne relance donc aucun modèle : on refait seulement ce
mélange (quelques secondes) puis le rendu.

Assistance vocale (Smart Vocal Assist) : la voix principale originale revient,
discrète, sur quelques passages (entrées après une pause, fins de phrase, notes
longues, ou passages choisis à la main), avec des fondus pour éviter les coupures.
Elle aide à trouver la note sans chanter à la place du chanteur.
"""
from __future__ import annotations

import re

import numpy as np

AUTO_POSSIBLES = ("entrees", "fins_de_phrase", "notes_longues")


def lire_temps(texte: str) -> float:
    """« 1:02.5 » → 62.5 ; « 75 » → 75."""
    m = re.fullmatch(r"\s*(?:(\d+):)?(\d+(?:[.,]\d+)?)\s*", str(texte))
    if not m:
        raise ValueError(f"temps illisible « {texte} » (attendu « m:ss » ou secondes)")
    return int(m.group(1) or 0) * 60 + float(m.group(2).replace(",", "."))


def passages_manuels(specs: list[str]) -> list[tuple[float, float]]:
    res = []
    for s in specs:
        a, sep, b = str(s).partition("-")
        if not sep:
            raise ValueError(f"passage mal écrit « {s} » (attendu « 1:02-1:06 »)")
        debut, fin = lire_temps(a), lire_temps(b)
        if fin <= debut:
            raise ValueError(f"passage « {s} » : la fin précède le début")
        res.append((debut, fin))
    return res


def passages_auto(doc: dict, types: list[str], seuil_pause: float) -> list[tuple[float, float]]:
    """Passages déduits des horaires des paroles (aucune analyse audio)."""
    inconnus = set(types) - set(AUTO_POSSIBLES)
    if inconnus:
        raise ValueError(f"assistance auto inconnue : {', '.join(sorted(inconnus))} "
                         f"(possibles : {', '.join(AUTO_POSSIBLES)})")
    dec = float(doc.get("decalage", 0.0) or 0.0)
    res, fin_prec = [], None
    for ligne in doc["lignes"]:
        mots = ligne["mots"]
        d, f = mots[0]["debut"] + dec, mots[-1]["fin"] + dec
        if "entrees" in types and (fin_prec is None or d - fin_prec >= seuil_pause):
            res.append((d - 0.1, min(f, d + 1.5)))
        if "fins_de_phrase" in types:
            res.append((mots[-1]["debut"] + dec, f))
        if "notes_longues" in types:
            res += [(m["debut"] + dec, m["fin"] + dec) for m in mots if m["fin"] - m["debut"] >= 1.0]
        fin_prec = f
    return res


def tous_les_passages(doc: dict, assist: dict, seuil_pause: float) -> list[tuple[float, float]]:
    p = passages_manuels(assist.get("passages", [])) + passages_auto(doc, assist.get("auto", []), seuil_pause)
    return sorted((round(a, 2), round(b, 2)) for a, b in p)


def enveloppe(n: int, sr: int, passages: list[tuple[float, float]], fondu: float) -> np.ndarray:
    """Courbe 0→1→0 : montée et descente progressives (fondus) autour de chaque passage."""
    env = np.zeros(n, dtype=np.float32)
    f = max(1, int(fondu * sr))
    rampe = np.linspace(0.0, 1.0, f, dtype=np.float32)
    for debut, fin in passages:
        a, b = max(0, int(debut * sr)), min(n, int(fin * sr))
        if b <= a:
            continue
        seg = np.ones(b - a + 2 * f, dtype=np.float32)
        seg[:f], seg[-f:] = rampe, rampe[::-1]
        a0 = a - f
        lo, hi = max(0, a0), min(n, b + f)
        env[lo:hi] = np.maximum(env[lo:hi], seg[lo - a0: hi - a0])
    return env


def mixer(instru: np.ndarray, choeurs: np.ndarray | None, principale: np.ndarray | None, sr: int,
          volumes: dict, assist: dict, passages: list[tuple[float, float]]) -> tuple[np.ndarray, float]:
    """Renvoie (mélange, gain de sécurité appliqué). Les pistes sont (échantillons, 2)."""
    n = len(instru)
    out = float(volumes.get("instrumental", 1.0)) * instru
    if choeurs is not None:
        out = out + float(volumes.get("choeurs", 1.0)) * choeurs[:n]
    if principale is not None:
        gain = np.full(n, float(volumes.get("voix_principale", 0.0)), dtype=np.float32)
        if passages and assist.get("volume", 0):
            gain = np.maximum(gain, float(assist["volume"]) * enveloppe(n, sr, passages, float(assist.get("fondu", 0.3))))
        if gain.any():
            out = out + gain[:, None] * principale[:n]
    crete = float(np.abs(out).max()) if n else 0.0
    securite = 0.98 / crete if crete > 0.98 else 1.0     # évite la saturation numérique
    return (out * securite).astype(np.float32), securite
