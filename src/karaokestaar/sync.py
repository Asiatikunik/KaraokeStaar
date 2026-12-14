"""Format pivot sync.json : la seule source de vérité pour le rendu.

{
  "version": 1, "titre": "...", "langue": "fr", "duree": 245.3,
  "mode": "paroles" | "transcription",
  "decalage": 0.0,                       # décalage global (s), modifiable à la main
  "lignes": [ {"mots": [ {"texte": "Feu", "debut": 12.34, "fin": 12.61, "confiance": 0.82}, ... ]}, ... ]
}
"""
from __future__ import annotations

import math
from pathlib import Path

from .outils import lire_json

VERSION = 1


def document(titre: str, langue: str, duree: float, mode: str, lignes: list[dict]) -> dict:
    return {"version": VERSION, "titre": titre, "langue": langue, "duree": round(duree, 3),
            "mode": mode, "decalage": 0.0, "lignes": lignes}


class SyncInvalide(ValueError):
    pass


def charger(chemin: Path, duree_audio: float | None = None) -> dict:
    try:
        doc = lire_json(chemin)
    except Exception as e:
        raise SyncInvalide(f"{chemin.name} illisible : {e}") from e
    valider(doc, chemin.name, duree_audio)
    return doc


# Tolérance sur la fin du dernier mot par rapport à la durée de l'audio (arrondis).
MARGE_FIN_S = 0.5


def nombre(valeur, quoi: str) -> float:
    """Un horaire doit être un vrai nombre JSON fini : ni texte ("1.0"), ni booléen,
    ni NaN/Infinity (que Python accepte dans du JSON mais qui cassent les calculs)."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise SyncInvalide(f"{quoi} : {valeur!r} n'est pas un nombre")
    if not math.isfinite(valeur):
        raise SyncInvalide(f"{quoi} : {valeur!r} n'est pas un nombre fini")
    return float(valeur)


def valider(doc: dict, nom: str = "sync.json", duree_audio: float | None = None) -> None:
    """Contrôle la structure, les types et les bornes (utile après une correction manuelle).

    `duree_audio` : si connue, chaque mot (décalage global compris) doit tomber dans l'audio.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get("lignes"), list) or not doc["lignes"]:
        raise SyncInvalide(f"{nom} : aucune ligne")
    decalage = nombre(doc.get("decalage", 0.0), f"{nom} : decalage")
    prec = -1.0
    for i, ligne in enumerate(doc["lignes"], 1):
        mots = ligne.get("mots") if isinstance(ligne, dict) else None
        if not mots or not isinstance(mots, list):
            raise SyncInvalide(f"{nom} : ligne {i} sans mots")
        for m in mots:
            if not isinstance(m, dict) or not isinstance(m.get("texte"), str) or "debut" not in m or "fin" not in m:
                raise SyncInvalide(f"{nom} : ligne {i}, mot mal formé {m!r}")
            d = nombre(m["debut"], f"{nom} : ligne {i}, début de « {m['texte']} »")
            f = nombre(m["fin"], f"{nom} : ligne {i}, fin de « {m['texte']} »")
            conf = m.get("confiance")
            # Indicative seulement : un score NaN de WhisperX est toléré (traité comme inconnu).
            if conf is not None and (isinstance(conf, bool) or not isinstance(conf, (int, float))):
                raise SyncInvalide(f"{nom} : ligne {i}, confiance de « {m['texte']} » : {conf!r} n'est pas un nombre")
            if d + decalage < 0:
                raise SyncInvalide(f"{nom} : ligne {i}, « {m['texte']} » commence avant le début de l'audio "
                                   f"({d} s, décalage {decalage} s)")
            if duree_audio and f + decalage > duree_audio + MARGE_FIN_S:
                raise SyncInvalide(f"{nom} : ligne {i}, « {m['texte']} » finit après la fin de l'audio "
                                   f"({f} s, décalage {decalage} s, audio {duree_audio:.2f} s)")
            if f <= d:
                raise SyncInvalide(f"{nom} : ligne {i}, « {m['texte']} » finit avant de commencer ({d} → {f})")
            if d < prec - 0.001:
                raise SyncInvalide(f"{nom} : ligne {i}, « {m['texte']} » commence avant le mot précédent ({d} < {prec})")
            prec = d


def avertissements(doc: dict) -> list[str]:
    """Signale ce qu'un humain devrait vérifier en priorité."""
    av = []
    mots = [m for l in doc["lignes"] for m in l["mots"]]
    if not mots:
        return ["aucun mot"]
    # Sur du chant, la confiance moyenne d'une ligne bien placée tourne autour de 0,1 à 0,8 :
    # en dessous de 0,08, la ligne mérite une vérification à l'oreille.
    douteuses = []
    for l in doc["lignes"]:
        c = [m.get("confiance") for m in l["mots"] if m.get("confiance") is not None and not m.get("interpole")]
        if c and sum(c) / len(c) < 0.08:
            douteuses.append(l["mots"][0]["debut"])
    interp = [m for m in mots if m.get("interpole")]
    longs = [m for m in mots if m["fin"] - m["debut"] > 4.0]
    if douteuses:
        exemples = ", ".join(f"{t // 60:.0f}:{t % 60:04.1f}" for t in douteuses[:5])
        av.append(f"{len(douteuses)}/{len(doc['lignes'])} ligne(s) à vérifier (confiance basse) vers {exemples}")
    if interp:
        av.append(f"{len(interp)} mot(s) placé(s) par interpolation (chiffres, symboles…)")
    if longs:
        av.append(f"{len(longs)} mot(s) de plus de 4 s (ex. « {longs[0]['texte']} » à {longs[0]['debut']:.1f} s)")
    duree = doc.get("duree") or 0
    if duree and mots[-1]["fin"] < 0.5 * duree:
        av.append("les paroles se terminent avant la moitié de la chanson : paroles incomplètes ?")
    return av
