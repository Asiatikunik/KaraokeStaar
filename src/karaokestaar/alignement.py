"""Transcription (WhisperX) et alignement forcé des paroles sur la voix séparée.

Mécanisme IA (résumé) :
1. Un modèle wav2vec2 « CTC » écoute la voix et produit, toutes les 20 ms, une
   probabilité pour chaque caractère de son alphabet (+ un symbole « blanc »).
   C'est la « matrice d'émission » (temps × caractères).
2. Si les paroles sont connues, on cherche le chemin le plus probable qui lit
   ces caractères DANS L'ORDRE à travers le temps (algorithme de Viterbi, ou
   « alignement forcé CTC »). Chaque caractère reçoit ainsi ses trames, donc chaque
   mot un début et une fin. Le modèle n'a rien à « deviner » : il localise.
3. Sans paroles, Whisper transcrit d'abord la voix (texte + horaires approximatifs
   par segment), puis WhisperX réaligne chaque segment avec wav2vec2.

On aligne les paroles fournies sur toute la chanson d'un coup (et non segment par
segment) : une erreur de découpage de Whisper ne peut donc pas déplacer les mots.
"""
from __future__ import annotations

import logging
import re

import numpy as np

from .paroles import jetons_mot

log = logging.getLogger("karaoke")

SR = 16000
HOP = 320                 # wav2vec2 : une trame toutes les 320 échantillons = 20 ms
TRAME = HOP / SR


# --- Matrice d'émission ---------------------------------------------------------

def emissions(modele, meta: dict, audio: np.ndarray, device: str,
              morceau_s: float = 20.0, contexte_s: float = 2.0) -> np.ndarray:
    """log-probabilités (trames × alphabet) calculées par morceaux de 20 s.

    Le calcul par morceaux borne la mémoire GPU ; 2 s de contexte de chaque côté
    évitent les effets de bord, et seules les trames centrales sont conservées.
    """
    import torch

    n = len(audio)
    morceau, ctx = int(morceau_s * SR), int(contexte_s * SR)
    parties = []
    with torch.inference_mode():
        for debut in range(0, n, morceau):
            a, b = max(0, debut - ctx), min(n, debut + morceau + ctx)
            if b - a < 800:
                break
            onde = torch.from_numpy(audio[a:b]).float().unsqueeze(0).to(device)
            if meta["type"] == "torchaudio":
                em, _ = modele(onde)
            else:
                em = modele(onde).logits
            em = torch.log_softmax(em, dim=-1)[0].float().cpu().numpy()
            k0 = (debut - a) // HOP
            k1 = min(em.shape[0], (min(n, debut + morceau) - a) // HOP)
            parties.append(em[k0:k1])
    return np.concatenate(parties, axis=0)


def id_blanc(dictionnaire: dict[str, int]) -> int:
    for c in ("[pad]", "<pad>"):
        if c in dictionnaire:
            return dictionnaire[c]
    return 0


# --- Alignement forcé CTC (Viterbi) --------------------------------------------

def viterbi_ctc(logp: np.ndarray, jetons: list[int], blanc: int) -> np.ndarray:
    """Renvoie, pour chaque trame, l'indice du jeton lu (-1 = blanc).

    États : blanc, j1, blanc, j2, ..., jL, blanc (2L+1 états). À chaque trame on peut
    rester sur l'état, avancer d'un état, ou sauter un blanc entre deux jetons
    différents. On garde le meilleur score cumulé et on remonte le chemin.
    """
    T, L = logp.shape[0], len(jetons)
    S = 2 * L + 1
    if L == 0:
        return np.full(T, -1)
    etiquettes = np.full(S, blanc)
    etiquettes[1::2] = jetons
    saut_ok = np.zeros(S, dtype=bool)
    saut_ok[3::2] = np.asarray(jetons[1:]) != np.asarray(jetons[:-1])

    NEG = -1e30
    alpha = np.full(S, NEG)
    alpha[0] = logp[0, blanc]
    alpha[1] = logp[0, etiquettes[1]]
    retour = np.zeros((T, S), dtype=np.int8)
    for t in range(1, T):
        rester = alpha
        avancer = np.concatenate(([NEG], alpha[:-1]))
        sauter = np.where(saut_ok, np.concatenate(([NEG, NEG], alpha[:-2])), NEG)
        choix = np.stack((rester, avancer, sauter))
        meilleur = choix.argmax(axis=0)
        alpha = choix[meilleur, np.arange(S)] + logp[t, etiquettes]
        retour[t] = meilleur
    s = S - 1 if alpha[S - 1] >= alpha[S - 2] else S - 2
    if alpha[s] <= NEG / 2:
        raise ValueError("audio trop court pour ces paroles")
    chemin = np.empty(T, dtype=np.int64)
    for t in range(T - 1, -1, -1):
        chemin[t] = s
        s -= int(retour[t, s])       # int() : évite un débordement int8 (NumPy 2)
    return np.where(chemin % 2 == 1, chemin // 2, -1)


def aligner_paroles(lignes: list[list[str]], logp: np.ndarray, dictionnaire: dict[str, int]) -> list[dict]:
    """Aligne les lignes de paroles sur toute la matrice d'émission."""
    blanc = id_blanc(dictionnaire)
    separateur = dictionnaire.get("|")
    jetons: list[int] = []
    plages = []                      # pour chaque mot : (premier jeton, dernier jeton + 1)
    for ligne in lignes:
        for mot in ligne:
            ids = jetons_mot(mot, dictionnaire)
            if ids and jetons and separateur is not None:
                jetons.append(separateur)
            plages.append((len(jetons), len(jetons) + len(ids)))
            jetons.extend(ids)
    if not jetons:
        raise ValueError("aucun caractère des paroles n'est connu du modèle d'alignement")
    if len(jetons) * 2 > logp.shape[0]:
        log.warning("paroles très longues par rapport à l'audio : alignement peu fiable")

    trame_jeton = viterbi_ctc(logp, jetons, blanc)
    premieres = np.full(len(jetons), -1)
    dernieres = np.full(len(jetons), -1)
    for t, j in enumerate(trame_jeton):
        if j >= 0:
            if premieres[j] < 0:
                premieres[j] = t
            dernieres[j] = t

    resultat, i = [], 0
    for ligne in lignes:
        mots = []
        for mot in ligne:
            a, b = plages[i]
            i += 1
            if a == b:
                mots.append({"texte": mot, "debut": None, "fin": None, "confiance": 0.0})
                continue
            d, f = int(premieres[a]), int(dernieres[b - 1]) + 1
            trames = [(t, trame_jeton[t]) for t in range(d, f) if a <= trame_jeton[t] < b]
            conf = float(np.mean([np.exp(logp[t, jetons[j]]) for t, j in trames])) if trames else 0.0
            mots.append({"texte": mot, "debut": round(d * TRAME, 3), "fin": round(f * TRAME, 3),
                         "confiance": round(conf, 3)})
        resultat.append({"mots": mots})
    return resultat


# --- Garde-fous contre les hallucinations de Whisper ------------------------------
# Whisper a appris sur des vidéos sous-titrées : face au silence ou à la musique seule,
# il « invente » parfois des génériques (« Sous-titrage FR 2021 », « Merci. »).
# On vérifie donc que la piste voix contient réellement du son là où il a transcrit.

SEUIL_VOIX_DB = -35.0
_HALLUCINATIONS = re.compile(
    r"sous-titr|amara\.org|subtitles? by|^\W*$|^(merci|au revoir|thank you|thanks for watching)\W*$",
    re.IGNORECASE)


def niveaux_db(audio16k: np.ndarray, pas_s: float = 0.1) -> np.ndarray:
    """Niveau (dB) de la voix séparée par tranches de 100 ms."""
    h = int(SR * pas_s)
    n = len(audio16k) // h
    if n == 0:
        return np.full(1, -120.0)
    rms = np.sqrt(np.mean(audio16k[: n * h].reshape(n, h) ** 2, axis=1))
    return 20 * np.log10(rms + 1e-9)


def part_voix(db: np.ndarray) -> float:
    return float(np.mean(db > SEUIL_VOIX_DB))


def filtrer_hallucinations(segments: list[dict], db: np.ndarray, pas_s: float = 0.1) -> list[dict]:
    gardes = []
    for s in segments:
        a, b = int(s["start"] / pas_s), max(int(s["start"] / pas_s) + 1, int(s["end"] / pas_s))
        actif = part_voix(db[a:b]) if a < len(db) else 0.0
        if _HALLUCINATIONS.search(s.get("text", "").strip()) or actif < 0.3:
            log.info("  segment ignoré (%.1f s, voix %.0f %%) : %s", s["start"], 100 * actif, s.get("text", "").strip())
            continue
        gardes.append(s)
    return gardes


# --- Mode transcription (pas de paroles fournies) --------------------------------

def lignes_depuis_whisperx(segments: list[dict], pause_s: float = 0.7, max_mots: int = 12) -> list[dict]:
    """Découpe les segments WhisperX en lignes d'affichage (pause, ponctuation, longueur)."""
    lignes = []
    for seg in segments:
        courant = []
        for m in seg.get("words", []):
            texte = m.get("word", "").strip()
            if not texte:
                continue
            mot = {"texte": texte, "debut": m.get("start"), "fin": m.get("end"),
                   "confiance": round(float(m.get("score", 0.0) or 0.0), 3)}
            if courant:
                prec = courant[-1]
                pause = (mot["debut"] is not None and prec["fin"] is not None
                         and mot["debut"] - prec["fin"] > pause_s)
                if pause or len(courant) >= max_mots or prec["texte"][-1] in ".!?":
                    lignes.append({"mots": courant})
                    courant = []
            courant.append(mot)
        if courant:
            lignes.append({"mots": courant})
    return lignes


# --- Post-traitement commun -------------------------------------------------------

def finaliser(lignes: list[dict], duree: float, prolongation: float) -> list[dict]:
    """Interpole les mots sans horaire, impose l'ordre, prolonge les mots vers le suivant.

    CTC marque surtout l'attaque des caractères : la fin brute d'un mot est souvent
    trop tôt. On la prolonge (au plus `prolongation` s) sans chevaucher le mot suivant,
    pour un remplissage jaune fluide.
    """
    mots = [m for l in lignes for m in l["mots"]]
    connus = [i for i, m in enumerate(mots) if m["debut"] is not None]
    if not connus:
        raise ValueError("aucun mot n'a pu être placé dans le temps")
    # Interpolation des trous (mots sans caractère alignable)
    i = 0
    while i < len(mots):
        if mots[i]["debut"] is not None:
            i += 1
            continue
        j = i
        while j < len(mots) and mots[j]["debut"] is None:
            j += 1
        gauche = mots[i - 1]["fin"] if i > 0 else max(0.0, mots[j]["debut"] - 0.3 * (j - i))
        droite = mots[j]["debut"] if j < len(mots) else min(duree, gauche + 0.3 * (j - i))
        pas = max(0.0, droite - gauche) / (j - i)
        for k in range(i, j):
            mots[k]["debut"] = round(gauche + pas * (k - i), 3)
            mots[k]["fin"] = round(gauche + pas * (k - i + 1), 3)
            mots[k]["interpole"] = True
        i = j
    # Ordre croissant, bornes, durée minimale
    prec_fin = 0.0
    for m in mots:
        m["debut"] = round(min(max(m["debut"], prec_fin), duree), 3)
        m["fin"] = round(min(max(m["fin"], m["debut"] + 0.05), duree), 3)
        prec_fin = m["debut"]
    # Prolongation vers le mot suivant
    for a, b in zip(mots, mots[1:]):
        a["fin"] = round(max(a["debut"] + 0.05, min(b["debut"], a["fin"] + prolongation)), 3)
    if mots:
        mots[-1]["fin"] = round(min(duree, mots[-1]["fin"] + prolongation), 3)
    return [l for l in lignes if l["mots"]]
