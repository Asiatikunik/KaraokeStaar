"""Inventaire hors ligne des ressources (modèles) dont un traitement a besoin.

Sert à trois choses :
- refuser AVANT tout calcul un lot dont une ressource manque, en mode hors ligne ;
- `karaoke verifier` : dire précisément ce qui est présent, absent ou corrompu ;
- fournir l'identité exacte des poids utilisés, intégrée aux clés de cache.

Aucune fonction de ce module ne télécharge : les points de téléchargement d'audio-separator
sont remplacés par de simples constats, et les autres recherches se font en
`local_files_only`. Les vérifications s'exécutent de plus sous `interdire_reseau`.
"""
from __future__ import annotations

import importlib.resources
import importlib.util
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from .outils import AccesReseauRefuse, empreinte_memorisee, interdire_reseau

log = logging.getLogger("karaoke")


@dataclass
class Ressource:
    nom: str                 # description lisible
    chemin: str              # emplacement attendu
    presente: bool
    detail: str = ""         # ex. « somme de contrôle conforme »
    role: str = ""           # clé dans le dictionnaire des identités
    identite: str = ""       # empreinte ou révision, pour les clés de cache

    def ligne(self) -> str:
        etat = "OK   " if self.presente else "ABSENT"
        return f"{etat} {self.nom}" + (f" ({self.detail})" if self.detail else "") + f" : {self.chemin}"


class RessourcesManquantes(RuntimeError):
    def __init__(self, manquantes: list[Ressource]):
        self.manquantes = manquantes
        super().__init__("mode hors ligne : ressource(s) absente(s) ou corrompue(s) — "
                         + " ; ".join(f"{r.nom} ({r.detail or 'absente'})" for r in manquantes)
                         + ". Lance « karaoke modeles » (en ligne) puis « karaoke verifier ».")


def registre_empreintes(cfg: dict) -> Path:
    return Path(cfg["chemins"]["modeles"]) / "empreintes.json"


# --- Séparation (audio-separator) --------------------------------------------------------

def sommes_publiees() -> dict[str, str]:
    """SHA-256 publiés avec audio-separator (fichier embarqué dans le paquet installé)."""
    with importlib.resources.files("audio_separator").joinpath("model-checksums.json").open(encoding="utf-8") as f:
        return json.load(f)["sha256"]


def controler_fichier(chemin: Path, registre: Path, sommes: dict) -> tuple[bool, str, str]:
    """(conforme, détail, empreinte). Un fichier sans somme publiée est accepté tel quel."""
    if not chemin.is_file():
        return False, "absent", ""
    empreinte = empreinte_memorisee(chemin, registre)
    attendue = sommes.get(chemin.name)
    if attendue is None:
        return True, "présent, pas de somme publiée", empreinte
    if empreinte != attendue:
        return False, "somme de contrôle différente de la valeur publiée", empreinte
    return True, "somme de contrôle conforme", empreinte


def _separateur_sans_reseau(dossier: Path, constat):
    """Instance d'audio-separator SANS son constructeur (ni GPU ni modèle), dont les
    deux points de téléchargement appellent `constat(url, chemin, verifier_somme)`."""
    from audio_separator.separator import Separator
    s = object.__new__(Separator)
    s.logger = logging.getLogger("audio_separator.inventaire")
    s.model_file_dir = str(dossier)
    s._model_checksums = None
    s.model_is_uvr_vip = False
    s.model_friendly_name = ""
    s.download_file_if_not_exists = lambda url, sortie, verify_checksum=False: constat(url, Path(sortie), verify_checksum)
    s.download_file_from_first_available = lambda urls, sortie: constat(urls[0], Path(sortie), True)
    return s


class _ListeAbsente(Exception):
    pass


def fichiers_separation(cfg: dict, modele: str) -> tuple[list[Ressource], str]:
    """Fichiers qu'audio-separator exige pour `modele`, résolus par SA propre logique
    (download_model_files), et identité combinée de ces fichiers."""
    dossier = Path(cfg["chemins"]["modeles"]) / "separation"
    registre, sommes = registre_empreintes(cfg), sommes_publiees()
    res: list[Ressource] = []

    def constat(url, chemin: Path, verifier):
        ok, detail, emp = controler_fichier(chemin, registre, sommes) if verifier else \
            (chemin.is_file(), "présent" if chemin.is_file() else "absent", "")
        res.append(Ressource(f"séparation {modele} : {chemin.name}", str(chemin), ok, detail,
                             f"sep:{modele}", emp))
        if chemin.name == "download_checks.json" and not ok:
            raise _ListeAbsente()

    s = _separateur_sans_reseau(dossier, constat)
    with interdire_reseau():
        try:
            s.download_model_files(modele)
        except _ListeAbsente:
            res.append(Ressource(f"séparation {modele}", str(dossier / modele), False,
                                 "non vérifiable sans download_checks.json", f"sep:{modele}"))
        except ValueError:
            res.append(Ressource(f"séparation {modele}", str(dossier / modele), False,
                                 "modèle inconnu d'audio-separator", f"sep:{modele}"))
    identite = "|".join(f"{Path(r.chemin).name}={r.identite}" for r in res if r.identite)
    return res, identite


def separateur_hors_ligne(separateur, cfg: dict) -> None:
    """Remplace les téléchargements d'une VRAIE instance par un refus explicite.

    Fichier présent et conforme : rien à faire. Fichier absent, ou corrompu (en ligne,
    audio-separator le supprimerait pour le retélécharger) : AccesReseauRefuse.
    """
    registre, sommes = registre_empreintes(cfg), sommes_publiees()

    def refuser(url, chemin: Path, verifier):
        if not chemin.is_file():
            raise AccesReseauRefuse(f"mode hors ligne : {chemin.name} absent (téléchargement de {url} refusé). "
                                    "Lance « karaoke modeles » en ligne.")
        if verifier:
            ok, detail, _ = controler_fichier(chemin, registre, sommes)
            if not ok:
                raise AccesReseauRefuse(f"mode hors ligne : {chemin.name} : {detail} ; retéléchargement refusé. "
                                        "Relance « karaoke modeles » en ligne.")

    separateur.download_file_if_not_exists = lambda url, sortie, verify_checksum=False: refuser(url, Path(sortie), verify_checksum)
    separateur.download_file_from_first_available = lambda urls, sortie: refuser(urls[0], Path(sortie), True)


# --- Transcription, alignement, découpage en phrases ---------------------------------------

def modele_whisper(nom: str) -> Ressource:
    from faster_whisper.utils import download_model
    with interdire_reseau():
        try:
            chemin = Path(download_model(nom, local_files_only=True))
            ok = (chemin / "model.bin").is_file()
            return Ressource(f"Whisper {nom}", str(chemin), ok, f"révision {chemin.name}" if ok else "model.bin absent",
                             "whisper", f"{nom}@{chemin.name}")
        except Exception as e:
            return Ressource(f"Whisper {nom}", "cache Hugging Face", False, f"absent ({type(e).__name__})", "whisper")


def vad_whisperx() -> Ressource:
    spec = importlib.util.find_spec("whisperx")
    chemin = Path(next(iter(spec.submodule_search_locations))) / "assets" / "pytorch_model.bin"
    return Ressource("détection de voix (VAD) de WhisperX", str(chemin), chemin.is_file(), "embarqué dans whisperx", "vad")


def nom_aligneur(langue: str, modele: str | None) -> str | None:
    from whisperx.alignment import DEFAULT_ALIGN_MODELS_HF, DEFAULT_ALIGN_MODELS_TORCH
    return modele or DEFAULT_ALIGN_MODELS_TORCH.get(langue) or DEFAULT_ALIGN_MODELS_HF.get(langue)


def aligneur(cfg: dict, langue: str, modele: str | None) -> Ressource:
    """Poids wav2vec2 : fichier torch.hub (torchaudio) ou instantané Hugging Face."""
    nom = nom_aligneur(langue, modele)
    if not nom:
        return Ressource(f"alignement ({langue})", "-", False, "aucun modèle par défaut pour cette langue", "aligneur")
    import torch
    import torchaudio
    if nom in torchaudio.pipelines.__all__:
        bundle = torchaudio.pipelines.__dict__[nom]
        chemin = Path(torch.hub.get_dir()) / "checkpoints" / Path(bundle._path).name
        if not chemin.is_file():
            return Ressource(f"alignement {nom} ({langue})", str(chemin), False, "absent", "aligneur")
        emp = empreinte_memorisee(chemin, registre_empreintes(cfg))
        return Ressource(f"alignement {nom} ({langue})", str(chemin), True, "torchaudio", "aligneur", f"{nom}@{emp}")
    from huggingface_hub import snapshot_download
    with interdire_reseau():
        try:
            chemin = Path(snapshot_download(nom, local_files_only=True))
            ok = (chemin / "config.json").is_file()
            return Ressource(f"alignement {nom} ({langue})", str(chemin), ok,
                             f"révision {chemin.name}" if ok else "config.json absent", "aligneur", f"{nom}@{chemin.name}")
        except Exception as e:
            return Ressource(f"alignement {nom} ({langue})", "cache Hugging Face", False,
                             f"absent ({type(e).__name__})", "aligneur")


def decoupage_phrases(langue: str) -> Ressource:
    """Données NLTK punkt_tab utilisées par whisperx.align (mode transcription)."""
    import nltk
    from whisperx.utils import PUNKT_LANGUAGES
    cible = f"tokenizers/punkt_tab/{PUNKT_LANGUAGES.get(langue, 'english')}/"
    try:
        chemin = nltk.data.find(cible)
        return Ressource(f"NLTK punkt_tab ({langue})", str(chemin), True, role="nltk")
    except LookupError:
        return Ressource(f"NLTK punkt_tab ({langue})", cible, False, "absent", "nltk")


# --- Besoins d'une chanson -------------------------------------------------------------------

def requises(cfg: dict, transcription: bool, alignement: bool, memo: dict | None = None) -> tuple[list[Ressource], dict]:
    """Ressources nécessaires pour une configuration donnée, et identités par rôle.

    `transcription` : pas de paroles fournies ; `alignement` : pas de sync manuel.
    `memo` évite de refaire le même contrôle pour chaque chanson d'un lot.
    """
    memo = {} if memo is None else memo

    def une_fois(cle, fn):
        if cle not in memo:
            memo[cle] = fn()
        return memo[cle]

    sep = cfg["separation"]
    liste: list[Ressource] = []
    identites: dict[str, str] = {}
    modeles = [sep["modele_instrumental"]] + ([sep["modele_choeurs"]] if sep.get("choeurs", True) else [])
    for m in modeles:
        res, ident = une_fois(("sep", m), lambda m=m: fichiers_separation(cfg, m))
        liste += res
        identites[f"sep:{m}"] = ident
    langue = cfg["general"]["langue"]
    if alignement:
        if transcription:
            nom = cfg["transcription"]["modele_whisper"]
            liste += [une_fois(("whisper", nom), lambda: modele_whisper(nom)),
                      une_fois(("vad",), vad_whisperx),
                      une_fois(("nltk", langue), lambda: decoupage_phrases(langue))]
        modele_al = cfg["alignement"].get("modele") or None
        liste.append(une_fois(("al", langue, modele_al), lambda: aligneur(cfg, langue, modele_al)))
    for r in liste:
        if r.role in ("whisper", "aligneur") and r.identite:
            identites[r.role] = r.identite
    return liste, identites
