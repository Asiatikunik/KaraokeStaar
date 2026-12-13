"""Montages de paroles : plusieurs versions de paroles sur une même instrumentale.

Cas d'usage : chanter une partie en français et une autre en vietnamien sur la même
musique (ex. une chanson et son adaptation).

Principe (synchronisation assistée, sans IA ni traduction) :
- les paroles de référence (<chanson>.txt) sont celles réellement chantées sur
  l'enregistrement ; elles sont alignées automatiquement sur la voix ;
- une version alternative (<chanson>.vi.txt, …) est écrite LIGNE POUR LIGNE en face
  de la référence (même mélodie, même découpage) ;
- pour une ligne remplacée, on garde la fenêtre temporelle de la ligne de référence
  et on y répartit les nouveaux mots selon leur nombre de syllabes : une adaptation
  chantée pose en général une syllabe sur chaque note.
On ne peut pas aligner automatiquement le vietnamien sur une voix qui chante en
français : le modèle chercherait des sons absents. Le résultat se corrige ensuite à la
main dans le sync.json du montage si besoin.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

import numpy as np

from .paroles import lire_paroles, sans_accents

_VOYELLES = re.compile(r"[aeiouy]+")


def syllabes(mot: str) -> int:
    """Estimation simple : groupes de voyelles (marche pour le français et le vietnamien)."""
    base = sans_accents(mot.lower()).replace("đ", "d")
    return max(1, len(_VOYELLES.findall(base)))


def repartir(mots_ref: list[dict], mots_alt: list[str]) -> list[dict]:
    """Place les mots alternatifs sur la fenêtre de la ligne de référence.

    On construit une « carte » position syllabique → temps à partir des mots de
    référence (début et fin de chaque mot), puis on y projette les syllabes des
    nouveaux mots.
    """
    poids_ref = [syllabes(m["texte"]) for m in mots_ref]
    total_ref = sum(poids_ref)
    xs, ts, cumul = [], [], 0
    for m, p in zip(mots_ref, poids_ref):
        xs += [cumul / total_ref, (cumul + p) / total_ref - 1e-6]
        ts += [m["debut"], m["fin"]]
        cumul += p
    poids_alt = [syllabes(m) for m in mots_alt]
    total_alt = sum(poids_alt)
    res, cumul = [], 0
    for texte, p in zip(mots_alt, poids_alt):
        debut = float(np.interp(cumul / total_alt, xs, ts))
        fin = float(np.interp((cumul + p) / total_alt - 1e-6, xs, ts))
        res.append({"texte": texte, "debut": round(debut, 3), "fin": round(max(fin, debut + 0.05), 3),
                    "confiance": 0.0, "assiste": True})
        cumul += p
    return res


class MontageInvalide(ValueError):
    pass


def plages(spec: str, n: int) -> tuple[str, range]:
    """« vi:9-16 » → ("vi", lignes 9 à 16) ; « fr:17- » → jusqu'à la fin ; « vi:5 » → une ligne."""
    m = re.fullmatch(r"\s*([\w-]+)\s*:\s*(\d+)\s*(?:(-)\s*(\d*))?\s*", spec)
    if not m:
        raise MontageInvalide(f"section mal écrite « {spec} » (attendu par ex. « vi:9-16 »)")
    langue, a, tiret, b = m.group(1), int(m.group(2)), m.group(3), m.group(4)
    fin = (int(b) if b else n) if tiret else a
    if not 1 <= a <= fin <= n:
        raise MontageInvalide(f"section « {spec} » hors des lignes 1 à {n}")
    return langue, range(a - 1, fin)


def construire(doc_ref: dict, langue_ref: str, versions: dict[str, Path], sections: list[str]) -> dict:
    """Crée le sync.json d'un montage à partir du sync de référence.

    `versions` : langue → fichier de paroles alternatif (ligne pour ligne).
    `sections` : ex. ["fr:1-8", "vi:9-16", "fr:17-"] ; les lignes non citées restent
    dans la langue de référence.
    """
    lignes_ref = doc_ref["lignes"]
    n = len(lignes_ref)
    textes = {}
    for langue, chemin in versions.items():
        lignes = lire_paroles(chemin)
        if len(lignes) != n:
            raise MontageInvalide(
                f"{chemin.name} : {len(lignes)} lignes au lieu de {n} (une ligne pour chaque ligne de la "
                "version de référence, en-têtes [..] et lignes vides ignorés)")
        textes[langue] = lignes
    doc = copy.deepcopy(doc_ref)
    for ligne in doc["lignes"]:
        ligne["langue"] = langue_ref
    for spec in sections:
        langue, rng = plages(spec, n)
        if langue == langue_ref:
            continue
        if langue not in textes:
            raise MontageInvalide(f"langue « {langue} » sans fichier de paroles (versions connues : "
                                  f"{', '.join(textes) or 'aucune'})")
        for i in rng:
            doc["lignes"][i] = {"langue": langue, "mots": repartir(lignes_ref[i]["mots"], textes[langue][i])}
    doc["mode"] = "montage"
    return doc
