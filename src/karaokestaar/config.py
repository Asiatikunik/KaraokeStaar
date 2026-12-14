"""Chargement de la configuration TOML et préparation de l'environnement.

La configuration est un simple dictionnaire, construit par couches :
config/default.toml (versionné, neutre) < config/local.toml (personnel, non versionné)
< fichier --config < fichier <chanson>.toml.
"""
from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path

PROJET = Path(__file__).resolve().parents[2]
CONFIG_DEFAUT = PROJET / "config" / "default.toml"
CONFIG_LOCALE = PROJET / "config" / "local.toml"


def fusion(base: dict, ajout: dict) -> dict:
    """Fusion récursive : les valeurs de `ajout` remplacent celles de `base`."""
    res = copy.deepcopy(base)
    for k, v in ajout.items():
        if isinstance(v, dict) and isinstance(res.get(k), dict):
            res[k] = fusion(res[k], v)
        else:
            res[k] = copy.deepcopy(v)
    return res


def lire_toml(chemin: Path) -> dict:
    # utf-8-sig : tolère la marque BOM que certains éditeurs Windows ajoutent
    return tomllib.loads(Path(chemin).read_text(encoding="utf-8-sig"))


def charger(chemin: Path | None = None) -> dict:
    cfg = lire_toml(CONFIG_DEFAUT)
    if CONFIG_LOCALE.exists():
        cfg = fusion(cfg, lire_toml(CONFIG_LOCALE))
    if chemin:
        cfg = fusion(cfg, lire_toml(Path(chemin)))
    # « ~ » = dossier personnel ; chemin ffmpeg vide = FFmpeg trouvé dans le PATH
    for nom, valeur in cfg["chemins"].items():
        cfg["chemins"][nom] = str(Path(valeur).expanduser()) if valeur else ""
    return cfg


def config_chanson(cfg: dict, reglages: dict) -> dict:
    """Applique le fichier <chanson>.toml.

    Raccourcis acceptés au premier niveau : langue, versions, presets.
    Les sections complètes ([style], [separation], ...) sont aussi acceptées.
    """
    reglages = dict(reglages)
    raccourcis = {}
    if "langue" in reglages:
        raccourcis.setdefault("general", {})["langue"] = reglages.pop("langue")
    if "versions" in reglages:
        raccourcis.setdefault("transposition", {})["versions"] = reglages.pop("versions")
    if "presets" in reglages:
        raccourcis.setdefault("transposition", {})["presets"] = reglages.pop("presets")
    return fusion(fusion(cfg, reglages), raccourcis)


def preparer_environnement(cfg: dict, hors_ligne: bool | None = None) -> None:
    """Fixe les variables d'environnement AVANT tout import de torch/whisperx.

    - Tous les caches de modèles vont dans [chemins].modeles.
    - Télémétrie désactivée (pyannote, Hugging Face).
    - Mode hors ligne : Hugging Face en local seulement ; certains autres appels réseau faits
      depuis Python sont refusés par outils.interdire_reseau pendant le traitement
      (voir pipeline.traiter). Ce n'est pas un pare-feu.
    """
    modeles = Path(cfg["chemins"]["modeles"])
    for sous in ("hf", "torch", "nltk", "separation"):
        (modeles / sous).mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(modeles / "hf")
    os.environ["TORCH_HOME"] = str(modeles / "torch")
    os.environ["NLTK_DATA"] = str(modeles / "nltk")
    os.environ["PYANNOTE_METRICS_ENABLED"] = "false"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if hors_ligne is None:
        hors_ligne = bool(cfg["general"].get("hors_ligne", True))
    if hors_ligne:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    else:
        os.environ.pop("HF_HUB_OFFLINE", None)
        os.environ.pop("TRANSFORMERS_OFFLINE", None)
    ffmpeg = cfg["chemins"].get("ffmpeg")
    if ffmpeg and ffmpeg not in os.environ.get("PATH", ""):
        os.environ["PATH"] = ffmpeg + os.pathsep + os.environ.get("PATH", "")
