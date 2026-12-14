"""Point d'entrée : karaoke run | apercu | modeles | verifier."""
from __future__ import annotations

import argparse
import logging
import sys
import warnings
from pathlib import Path

from . import config


def configurer_journal(cfg: dict, verbeux: bool) -> None:
    journal = Path(cfg["chemins"]["travail"]) / "journal.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    racine = logging.getLogger()
    racine.setLevel(logging.DEBUG)
    fichier = logging.FileHandler(journal, encoding="utf-8")
    fichier.setLevel(logging.DEBUG)
    fichier.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s : %(message)s"))
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbeux else logging.INFO)
    console.setFormatter(logging.Formatter("%(message)s"))
    console.addFilter(lambda r: r.name.startswith("karaoke") or r.levelno >= logging.ERROR)
    racine.addHandler(fichier)
    racine.addHandler(console)
    for bruyant in ("audio_separator", "whisperx", "pyannote", "lightning", "pytorch_lightning",
                    "speechbrain", "numba", "urllib3", "httpx", "faster_whisper", "matplotlib"):
        logging.getLogger(bruyant).setLevel(logging.WARNING)
    warnings.filterwarnings("ignore")


def versions_cli(texte: str | None) -> list | None:
    if not texte:
        return None
    return [v.strip() for v in texte.split(",") if v.strip()]


def cfg_depuis_args(args) -> dict:
    cfg = config.charger(args.config)
    if getattr(args, "langue", None):
        cfg["general"]["langue"] = args.langue
    if getattr(args, "versions", None):
        # Prime sur <chanson>.toml (appliqué après lui, voir pipeline.etape_preparer)
        cfg["transposition"]["versions_forcees"] = versions_cli(args.versions)
    return cfg


def cmd_traiter(args, apercu=None) -> int:
    cfg = cfg_depuis_args(args)
    config.preparer_environnement(cfg)
    configurer_journal(cfg, args.verbeux)
    from . import pipeline
    chemin = Path(args.chemin) if args.chemin else Path(cfg["chemins"]["entree"])
    chansons = pipeline.decouvrir(chemin, cfg, Path(args.paroles) if args.paroles else None)
    if not chansons:
        print(f"Aucun fichier audio dans {chemin}")
        return 1
    print(f"{len(chansons)} chanson(s) à traiter depuis {chemin}")
    r = pipeline.traiter(chansons, cfg, apercu=apercu)
    print("\n" + r["texte"])
    return 0 if all(c["statut"] == "ok" for c in r["chansons"]) else 2


def cmd_apercu(args) -> int:
    cfg = config.charger(args.config)
    debut = cfg["apercu"]["debut"] if args.debut is None else args.debut
    duree = cfg["apercu"]["duree"] if args.duree is None else args.duree
    return cmd_traiter(args, apercu=(float(debut), float(duree)))


def cmd_modeles(args) -> int:
    """Télécharge une fois pour toutes les modèles gratuits (seule commande prévue pour utiliser le réseau)."""
    cfg = config.charger(args.config)
    config.preparer_environnement(cfg, hors_ligne=False)
    configurer_journal(cfg, False)
    import os
    langues = [l.strip() for l in (args.langues or cfg["general"]["langue"]).split(",")]
    sep = cfg["separation"]
    modeles_sep = [sep["modele_instrumental"]] + ([sep["modele_choeurs"]] if sep.get("choeurs", True) else [])
    from audio_separator.separator import Separator
    s = Separator(log_level=logging.WARNING, model_file_dir=str(Path(cfg["chemins"]["modeles"]) / "separation"),
                  output_dir=str(Path(cfg["chemins"]["travail"]) / "_separateur"))
    for m in modeles_sep:
        print(f"Séparation : {m}")
        s.download_model_files(m)
    print(f"Whisper : {cfg['transcription']['modele_whisper']}")
    from faster_whisper.utils import download_model
    download_model(cfg["transcription"]["modele_whisper"])
    import whisperx
    for lang in langues:
        print(f"Alignement : {lang}")
        whisperx.load_align_model(language_code=lang, device="cpu",
                                  model_name=cfg["alignement"].get("modele") or None)
    import nltk
    nltk.download("punkt_tab", download_dir=os.environ["NLTK_DATA"], quiet=True)
    print("Modèles prêts dans", cfg["chemins"]["modeles"])
    return 0


def cmd_verifier(args) -> int:
    """Contrôle l'installation sous le garde hors ligne, sans charger de modèle.

    Vérifié : FFmpeg (filtres), GPU, dossiers ; pour chaque modèle requis par la
    configuration (séparation, chœurs, Whisper, VAD, alignement par langue, NLTK) :
    présence ; pour les poids de séparation, conformité à la somme SHA-256 publiée par
    audio-separator. Non vérifié : qu'un modèle se charge et calcule correctement.
    """
    cfg = config.charger(args.config)
    config.preparer_environnement(cfg)
    from .outils import executer, ffmpeg_exe, interdire_reseau
    ok = True

    def ligne(etat, texte):
        nonlocal ok
        ok &= etat
        print(("  OK   " if etat else "  ÉCHEC ") + texte)

    with interdire_reseau():
        try:
            filtres = executer([ffmpeg_exe(cfg), "-hide_banner", "-filters"])
            ligne("subtitles" in filtres and "rubberband" in filtres, "FFmpeg avec libass et rubberband")
        except Exception as e:
            ligne(False, f"FFmpeg : {e}")
        import torch
        ligne(torch.cuda.is_available(), f"GPU : {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'absent'}")
        from .rendu import options_encodeur
        print(f"  INFO encodeur vidéo : {options_encodeur(cfg)[1]}")
        from . import ressources
        langues = [l.strip() for l in (args.langues or cfg["general"]["langue"]).split(",") if l.strip()]
        memo: dict = {}
        vues = set()
        for lang in langues:
            c = config.fusion(cfg, {"general": {"langue": lang}})
            for r in ressources.requises(c, transcription=True, alignement=True, memo=memo)[0]:
                if (r.nom, r.chemin) not in vues:
                    vues.add((r.nom, r.chemin))
                    ligne(r.presente, f"{r.nom}" + (f" — {r.detail}" if r.detail else "") + f" : {r.chemin}")
        for nom in ("entree", "sortie", "travail"):
            p = Path(cfg["chemins"][nom])
            p.mkdir(parents=True, exist_ok=True)
            ligne(p.exists(), f"dossier {nom} : {p}")
    print("  INFO présence et sommes publiées contrôlées ; aucun modèle n'a été chargé.")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="karaoke", description="KaraokeStaar — générateur local de vidéos karaoké")
    p.add_argument("--config", help="fichier TOML qui surcharge config/default.toml et config/local.toml")
    p.add_argument("-v", "--verbeux", action="store_true")
    sous = p.add_subparsers(dest="commande", required=True)

    def options_communes(sp):
        sp.add_argument("chemin", nargs="?", help="fichier audio ou dossier (défaut : dossier d'entrée)")
        sp.add_argument("--paroles", help="fichier .txt de paroles (une seule chanson)")
        sp.add_argument("--langue", help="langue des paroles (fr, en…)")
        sp.add_argument("--versions", help='ex. "original,-2,Tông Nữ"')

    r = sous.add_parser("run", help="convertir une chanson ou tout un dossier")
    options_communes(r)
    r.set_defaults(fn=cmd_traiter)
    a = sous.add_parser("apercu", help="courte préécoute vidéo avant le rendu complet")
    options_communes(a)
    a.add_argument("--debut", type=float, help="début de l'extrait en secondes")
    a.add_argument("--duree", type=float, help="durée de l'extrait en secondes")
    a.set_defaults(fn=cmd_apercu)
    m = sous.add_parser("modeles", help="télécharger les modèles (une fois)")
    m.add_argument("--langues", help="langues d'alignement, ex. fr,en")
    m.set_defaults(fn=cmd_modeles)
    v = sous.add_parser("verifier", help="vérifier l'installation et la présence des modèles")
    v.add_argument("--langues", help="langues d'alignement à vérifier, ex. fr,en (défaut : [general].langue)")
    v.set_defaults(fn=cmd_verifier)
    args = p.parse_args(argv)
    if not hasattr(args, "verbeux"):
        args.verbeux = False
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
