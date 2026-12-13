"""Lecture des paroles fournies et normalisation pour l'alignement."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

# Lignes ignorées : en-têtes de section du type [Refrain], [Couplet 1 : X], {Intro}
_SECTION = re.compile(r"^\s*[\[{].*[\]}]\s*$")
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "`": "'", "´": "'"})


def lire_texte(chemin: Path) -> str:
    brut = chemin.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return brut.decode(enc)
        except UnicodeDecodeError:
            continue
    return brut.decode("utf-8", errors="replace")


def lire_paroles(chemin: Path) -> list[list[str]]:
    """Renvoie les lignes de paroles, chacune découpée en mots (texte affiché)."""
    lignes = []
    # NFC : un même caractère vietnamien (ex. « ữ ») peut arriver décomposé en
    # lettre + diacritiques ; on le recompose pour l'affichage et les comparaisons.
    texte = unicodedata.normalize("NFC", lire_texte(chemin))
    for ligne in texte.splitlines():
        ligne = ligne.strip()
        if not ligne or _SECTION.match(ligne):
            continue
        mots = ligne.translate(_APOSTROPHES).split()
        if mots:
            lignes.append(mots)
    if not lignes:
        raise ValueError(f"fichier de paroles vide : {chemin.name}")
    return lignes


def sans_accents(c: str) -> str:
    return "".join(x for x in unicodedata.normalize("NFD", c) if unicodedata.category(x) != "Mn")


def jetons_mot(mot: str, dictionnaire: dict[str, int]) -> list[int]:
    """Convertit un mot affiché en identifiants de caractères du modèle d'alignement.

    Le modèle wav2vec2 ne connaît qu'un alphabet limité. Un caractère inconnu est
    d'abord remplacé par sa version sans accent ; sinon il est ignoré (ponctuation,
    chiffres). Un mot sans aucun caractère connu (ex. « 2 ») recevra un horaire
    interpolé entre ses voisins.
    """
    ids = []
    for c in mot.lower().translate(_APOSTROPHES):
        if c in dictionnaire:
            ids.append(dictionnaire[c])
            continue
        c2 = sans_accents(c)
        if c2 and c2 in dictionnaire:
            ids.append(dictionnaire[c2])
    return ids
