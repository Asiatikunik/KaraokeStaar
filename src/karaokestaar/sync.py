"""Format pivot sync.json : la seule source de vérité pour le rendu.

{
  "version": 1, "titre": "...", "langue": "fr", "duree": 245.3,
  "mode": "paroles" | "transcription",
  "decalage": 0.0,                       # décalage global (s), modifiable à la main
  "lignes": [ {"mots": [ {"texte": "Feu", "debut": 12.34, "fin": 12.61, "confiance": 0.82}, ... ]}, ... ]
}
"""
from __future__ import annotations

from pathlib import Path

from .outils import lire_json

VERSION = 1


def document(titre: str, langue: str, duree: float, mode: str, lignes: list[dict]) -> dict:
    return {"version": VERSION, "titre": titre, "langue": langue, "duree": round(duree, 3),
            "mode": mode, "decalage": 0.0, "lignes": lignes}


class SyncInvalide(ValueError):
    pass


def charger(chemin: Path) -> dict:
    try:
        doc = lire_json(chemin)
    except Exception as e:
        raise SyncInvalide(f"{chemin.name} illisible : {e}") from e
    valider(doc, chemin.name)
    return doc


def valider(doc: dict, nom: str = "sync.json") -> None:
    """Contrôle la structure (utile après une correction manuelle)."""
    if not isinstance(doc.get("lignes"), list) or not doc["lignes"]:
        raise SyncInvalide(f"{nom} : aucune ligne")
    prec = -1.0
    for i, ligne in enumerate(doc["lignes"], 1):
        mots = ligne.get("mots")
        if not mots:
            raise SyncInvalide(f"{nom} : ligne {i} sans mots")
        for m in mots:
            try:
                d, f = float(m["debut"]), float(m["fin"])
                str(m["texte"])
            except (KeyError, TypeError, ValueError) as e:
                raise SyncInvalide(f"{nom} : ligne {i}, mot mal formé {m!r}") from e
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
