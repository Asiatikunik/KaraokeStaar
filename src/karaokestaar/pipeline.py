"""Orchestration déterministe du traitement d'un lot de chansons.

Ordre « par étape » : toutes les chansons passent par l'étape 1, puis toutes par
l'étape 2, etc. Chaque modèle IA est donc chargé une seule fois par lot, et un seul
occupe la mémoire GPU à la fois.

Cache : chaque résultat intermédiaire est rangé dans travail/<empreinte audio>/
sous un nom qui contient la clé de ses entrées et paramètres. Si la clé n'a pas
changé et que le fichier existe, l'étape est sautée. Relancer la même commande
après une interruption reprend donc là où on s'était arrêté.

Isolation : une erreur sur une chanson la marque « échec » et le lot continue.
"""
from __future__ import annotations

import logging
import re
import shutil
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from . import ass as ass_mod
from . import mixage, montage, musique, rendu, sync
from .config import config_chanson, lire_toml
from .outils import (MesureGPU, cle, ecrire_audio, ecrire_json, ecrire_texte, empreinte_fichier,
                     executer, ffmpeg_exe, ffprobe, interdire_reseau, liberer_gpu, lire_json)
from .paroles import lire_paroles, lire_texte

log = logging.getLogger("karaoke")

EXTENSIONS_AUDIO = {".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wma"}
# Incrémenter une version invalide le cache de l'étape correspondante (et, via les clés
# chaînées, celui de toutes les étapes en aval).
V_PREP, V_SEP, V_ANA, V_TR, V_AL, V_MIX, V_TRANSPO, V_RENDU = "1", "1", "1", "1", "2", "1", "1", "2"


@dataclass
class Chanson:
    nom: str
    audio: Path
    paroles: Path | None = None
    sync_manuel: Path | None = None
    reglages: Path | None = None
    cfg: dict = field(default_factory=dict)
    id: str = ""
    dossier: Path | None = None
    duree: float = 0.0
    statut: str = "en cours"
    etape_echec: str = ""
    erreur: str = ""
    mesures: dict = field(default_factory=dict)
    avertissements: list = field(default_factory=list)
    sorties: list = field(default_factory=list)
    f: dict = field(default_factory=dict)          # chemins et clés intermédiaires
    versions: list = field(default_factory=list)
    paroles_alt: dict = field(default_factory=dict)   # langue -> <chanson>.<langue>.txt

    @property
    def dossier_sortie(self) -> Path:
        return Path(self.cfg["chemins"]["sortie"]) / self.nom


# --- Découverte -----------------------------------------------------------------------

def paroles_alternatives(audio: Path) -> dict[str, Path]:
    """<chanson>.vi.txt, <chanson>.en.txt… : autres versions des paroles, ligne pour ligne."""
    res = {}
    prefixe = audio.stem + "."
    for p in audio.parent.iterdir():
        if p.is_file() and p.name.startswith(prefixe) and p.suffix.lower() == ".txt":
            code = p.name[len(prefixe):-4]
            if code and "." not in code and len(code) <= 12:
                res[code] = p
    return res


def decouvrir(chemin: Path, cfg: dict, paroles: Path | None = None) -> list[Chanson]:
    if chemin.is_file():
        fichiers = [chemin]
    elif chemin.is_dir():
        fichiers = sorted(p for p in chemin.iterdir()
                          if p.is_file() and p.suffix.lower() in EXTENSIONS_AUDIO
                          and not p.name.startswith((".", "~")))
    else:
        raise FileNotFoundError(f"introuvable : {chemin}")
    chansons = []
    for a in fichiers:
        voisin = lambda ext: a.with_name(a.stem + ext) if a.with_name(a.stem + ext).exists() else None
        chansons.append(Chanson(
            nom=a.stem, audio=a, cfg=cfg,
            paroles=paroles if (paroles and len(fichiers) == 1) else voisin(".txt"),
            sync_manuel=voisin(".sync.json"), reglages=voisin(".toml"),
            paroles_alt=paroles_alternatives(a)))
    signaler_collisions(chansons)
    return chansons


def signaler_collisions(chansons: list[Chanson]) -> None:
    """Deux fichiers audio de même nom (ex. titre.mp3 et titre.wav) partageraient le même
    dossier de sortie, les mêmes vidéos et les mêmes fichiers voisins (.txt, .toml,
    .sync.json) : l'un écraserait l'autre. On les refuse tous les deux, explicitement.
    La comparaison ignore la casse, comme le système de fichiers Windows."""
    groupes: dict[str, list[Chanson]] = {}
    for c in chansons:
        groupes.setdefault(c.nom.casefold(), []).append(c)
    for groupe in groupes.values():
        if len(groupe) > 1:
            noms = ", ".join(c.audio.name for c in groupe)
            for c in groupe:
                c.statut, c.etape_echec = "échec", "decouverte"
                c.erreur = (f"plusieurs fichiers audio portent le même nom ({noms}) : leurs sorties "
                            "s'écraseraient. Renomme-les pour qu'ils soient distincts.")


# --- Moteur d'étapes ---------------------------------------------------------------------

def calmer_journaux() -> None:
    """Certaines bibliothèques ajoutent leurs propres messages INFO à leur import."""
    for nom in list(logging.root.manager.loggerDict):
        if nom.startswith(("whisperx", "lightning", "pytorch_lightning", "pyannote", "audio_separator")):
            logging.getLogger(nom).setLevel(logging.WARNING)


class Paresseux:
    """Charge un modèle au premier besoin seulement (aucun chargement si tout est en cache)."""

    chargements: dict = {}          # nom du modèle -> secondes de chargement (pour le résumé)

    def __init__(self, nom: str, fabrique):
        self.nom, self.fabrique, self.valeur, self.secondes = nom, fabrique, None, 0.0

    def get(self):
        if self.valeur is None:
            log.info("  chargement du modèle %s…", self.nom)
            t0 = time.perf_counter()
            self.valeur = self.fabrique()
            self.secondes = round(time.perf_counter() - t0, 2)
            Paresseux.chargements[self.nom] = self.secondes
            calmer_journaux()
            log.info("  modèle chargé en %.1f s", self.secondes)
        return self.valeur

    def liberer(self):
        if self.valeur is None:
            return
        self.valeur = None
        liberer_gpu()


def executer_etape(chansons: list[Chanson], nom: str, fonction, stats: dict) -> None:
    actives = [c for c in chansons if c.statut != "échec"]
    if not actives:
        return
    log.info("== Étape %s (%d chanson(s))", nom, len(actives))
    for ch in actives:
        try:
            with MesureGPU() as m:
                calcule = fonction(ch)
            if calcule is None:          # étape sans objet pour cette chanson
                continue
            ch.mesures[nom] = {**m.resultat(), "cache": not calcule}
            log.info("  %-40s %s (%.1f s)", ch.nom[:40], "calculé" if calcule else "cache", m.secondes)
        except KeyboardInterrupt:
            raise
        except Exception as e:
            ch.statut, ch.etape_echec = "échec", nom
            ch.erreur = f"{type(e).__name__}: {e}"
            log.error("  %-40s ÉCHEC : %s", ch.nom[:40], ch.erreur)
            log.debug("détail", exc_info=True)
            liberer_gpu()


# --- Étapes ------------------------------------------------------------------------------

def etape_preparer(ch: Chanson, cfg: dict) -> bool:
    """Empreinte, réglages de la chanson, conversion en FLAC 44,1 kHz stéréo."""
    if ch.reglages:
        ch.cfg = config_chanson(cfg, lire_toml(ch.reglages))
    tr = ch.cfg["transposition"]
    ch.versions = musique.resoudre_versions(tr.get("versions_forcees") or tr["versions"],
                                            tr.get("presets", {}))
    ch.id = empreinte_fichier(ch.audio)[:16]
    ch.dossier = Path(ch.cfg["chemins"]["travail"]) / ch.id
    source, meta = ch.dossier / "source.flac", ch.dossier / "source.json"
    ch.f["source"] = source
    ch.f["prep_cle"] = cle(ch.id, V_PREP)      # propagée à toutes les clés en aval
    if source.exists() and meta.exists() and lire_json(meta).get("v") == V_PREP:
        ch.duree = lire_json(meta)["duree"]
        return False
    info = ffprobe(ch.cfg, ch.audio)
    if not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        raise ValueError("aucun flux audio dans ce fichier")
    ch.dossier.mkdir(parents=True, exist_ok=True)
    tmp = source.with_name("source.tmp.flac")
    executer([ffmpeg_exe(ch.cfg), "-y", "-v", "error", "-i", ch.audio, "-vn", "-ac", "2", "-ar", "44100",
              "-c:a", "flac", "-sample_fmt", "s32", tmp])
    tmp.replace(source)
    ch.duree = float(ffprobe(ch.cfg, source)["format"]["duration"])
    if ch.duree < 5:
        raise ValueError(f"audio trop court ({ch.duree:.1f} s)")
    ecrire_json(meta, {"v": V_PREP, "duree": ch.duree, "origine": ch.audio.name})
    return True


def hors_ligne(cfg: dict) -> bool:
    return bool(cfg["general"].get("hors_ligne", True))


def garde_reseau(cfg: dict):
    return interdire_reseau() if hors_ligne(cfg) else nullcontext()


def etape_ressources(ch: Chanson, memo: dict, lot_hors_ligne: bool):
    """Inventaire, AVANT tout calcul, des modèles dont cette chanson aura besoin.

    Hors ligne, une ressource absente ou corrompue fait échouer la chanson ici, avec la
    liste de ce qui manque, au lieu d'une tentative de téléchargement en cours de route.
    Les identités relevées (empreinte des poids, révision des modèles) entrent dans les
    clés de cache : remplacer des poids sous le même nom invalide les résultats.
    """
    from . import ressources
    liste, ch.f["identites"] = ressources.requises(
        ch.cfg, transcription=not (ch.sync_manuel or ch.paroles), alignement=not ch.sync_manuel, memo=memo)
    manquantes = [r for r in liste if not r.presente]
    if manquantes and (lot_hors_ligne or hors_ligne(ch.cfg)):
        raise ressources.RessourcesManquantes(manquantes)
    return None


def identite(ch: Chanson, role: str) -> str:
    return ch.f.get("identites", {}).get(role, "")


def modele_separation(cfg: dict) -> str:
    return cfg["separation"]["modele_instrumental"]


def cle_separateur(cfg: dict, modele: str) -> tuple:
    """Tout ce qui sert à CONSTRUIRE le séparateur (et non seulement le nom du modèle)."""
    sep = cfg["separation"]
    return (modele, sep["segment_size"], bool(sep.get("demi_precision", True)),
            str(Path(cfg["chemins"]["modeles"]) / "separation"))


def obtenir_separateur(separateurs: dict, cfg: dict, modele: str):
    """Un seul séparateur en mémoire à la fois ; chargé au premier besoin.

    Indexé par tous ses paramètres de construction : deux chansons qui demandent le même
    modèle avec un segment_size ou une précision différents n'utilisent pas le même objet.
    """
    k = cle_separateur(cfg, modele)
    for autre, p in separateurs.items():
        if autre != k and p.valeur is not None:
            p.liberer()
    if k not in separateurs:
        separateurs[k] = Paresseux(modele, fabrique_separateur(cfg, modele))
    return separateurs[k].get()


def separer_vers(separateur, entree: Path, dossier: Path, noms: dict[str, str]) -> None:
    """Sépare `entree` et écrit les pistes dans `dossier` (écriture atomique du dossier).

    `noms` : fragment du nom de piste du modèle → nom de fichier (ex. {"vocal": "voix.flac"}).
    """
    import soundfile as sf
    audio, sr = sf.read(str(entree), dtype="float32", always_2d=True)
    pistes = separateur.separate_numpy(audio, sr)
    tmp = dossier.with_name(dossier.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    for fragment, fichier in noms.items():
        piste = next(v for n, v in pistes.items() if fragment in n.lower())
        ecrire_audio(tmp / fichier, piste, separateur.sample_rate)
    tmp.replace(dossier)


def fabrique_separateur(cfg: dict, modele: str):
    def fabriquer():
        from audio_separator.separator import Separator
        dossier = Path(cfg["chemins"]["modeles"]) / "separation"
        if hors_ligne(cfg) and not (dossier / modele).exists():
            raise FileNotFoundError(f"modèle {modele} absent : lance d'abord « karaoke modeles »")
        with garde_reseau(cfg):
            s = Separator(log_level=logging.WARNING, model_file_dir=str(dossier),
                          output_dir=str(Path(cfg["chemins"]["travail"]) / "_separateur"),
                          use_autocast=bool(cfg["separation"].get("demi_precision", True)),
                          mdxc_params={"segment_size": cfg["separation"]["segment_size"],
                                       "override_model_segment_size": False, "batch_size": None,
                                       "overlap": None, "pitch_shift": 0})
            if hors_ligne(cfg):
                # audio-separator télécharge sa liste de modèles et retélécharge tout fichier
                # dont la somme diffère : hors ligne, ces deux cas deviennent un refus explicite.
                from .ressources import separateur_hors_ligne
                separateur_hors_ligne(s, cfg)
            s.load_model(modele)
        return s
    return fabriquer


def etape_separer(ch: Chanson, separateurs: dict) -> bool:
    """Séparation voix / instrumentale par un réseau RoFormer (audio-separator)."""
    import soundfile as sf
    modele = modele_separation(ch.cfg)
    seg = ch.cfg["separation"]["segment_size"]
    ch.f["sep_cle"] = k = cle(ch.f["prep_cle"], modele, seg, bool(ch.cfg["separation"].get("demi_precision", True)),
                              identite(ch, f"sep:{modele}"), V_SEP)
    dossier = ch.dossier / f"sep-{k}"
    ch.f["voix"], ch.f["instrumental"] = dossier / "voix.flac", dossier / "instrumental.flac"
    ch.f["principale"], ch.f["choeurs"], ch.f["kara_cle"] = ch.f["voix"], None, ""
    ch.f["choeurs_coupes"], ch.f["part_choeurs"] = False, None
    if ch.f["voix"].exists() and ch.f["instrumental"].exists():
        return False
    separateur = obtenir_separateur(separateurs, ch.cfg, modele)
    separer_vers(separateur, ch.f["source"], dossier, {"vocal": "voix.flac", "instrument": "instrumental.flac"})
    return True


def etape_separer_choeurs(ch: Chanson, separateurs: dict):
    """2e passe : un modèle « karaoké » coupe la piste voix en voix principale / chœurs.

    Appliqué à la voix déjà isolée, le « reste » du modèle karaoké ne contient plus
    que les chœurs, harmonies, doublages et ad-libs.
    """
    sep = ch.cfg["separation"]
    if not sep.get("choeurs", True):
        return None
    modele = sep["modele_choeurs"]
    ch.f["kara_cle"] = k = cle(ch.f["sep_cle"], modele, sep["segment_size"],
                               bool(sep.get("demi_precision", True)), identite(ch, f"sep:{modele}"), V_SEP)
    dossier = ch.dossier / f"kara-{k}"
    ch.f["principale"], ch.f["choeurs"] = dossier / "voix_principale.flac", dossier / "choeurs.flac"
    if ch.f["principale"].exists() and ch.f["choeurs"].exists():
        verifier_repartition(ch)
        return False
    from . import alignement as al
    import soundfile as sf
    voix, sr = sf.read(str(ch.f["voix"]), dtype="float32")
    mono = voix.mean(axis=1) if voix.ndim == 2 else voix
    if al.part_voix(al.niveaux_db(mono[:: max(1, sr // 16000)])) < 0.03:
        # Morceau (quasi) instrumental : inutile de chercher des chœurs
        ch.f["principale"], ch.f["choeurs"], ch.f["kara_cle"] = ch.f["voix"], None, ""
        return None
    separateur = obtenir_separateur(separateurs, ch.cfg, modele)
    separer_vers(separateur, ch.f["voix"], dossier,
                 {"vocal": "voix_principale.flac", "instrument": "choeurs.flac"})
    verifier_repartition(ch)
    return True


def verifier_repartition(ch: Chanson) -> None:
    """Garde-fou : si le modèle range l'essentiel de la voix dans les « chœurs », il a
    probablement mal reconnu la voix principale ; garder ces chœurs laisserait la voix
    du chanteur dans le karaoké. On les coupe alors par sécurité (sauf forcer_choeurs)."""
    import soundfile as sf
    fichier = ch.f["choeurs"].parent / "repartition.json"
    if fichier.exists():
        part = lire_json(fichier)["part_choeurs"]
    else:
        e = {}
        for nom in ("principale", "choeurs"):
            y, _ = sf.read(str(ch.f[nom]), dtype="float32")
            e[nom] = float(np.sum(y.astype(np.float64) ** 2))
        # Arrondie AVANT tout usage : la valeur entre dans les clés de cache et doit être la
        # même au calcul et à la relecture de ce fichier.
        part = round(e["choeurs"] / (sum(e.values()) or 1.0), 3)
        ecrire_json(fichier, {"part_choeurs": part})
    ch.f["part_choeurs"] = part
    seuil = ch.cfg["separation"].get("seuil_choeurs", 0.5)
    ch.f["choeurs_coupes"] = part > seuil and not ch.cfg["mixage"].get("forcer_choeurs", False)
    if ch.f["choeurs_coupes"]:
        ch.avertissements.append(
            f"séparation chœurs/voix douteuse ({100 * part:.0f} % de la voix classés en chœurs) : chœurs "
            "coupés par sécurité. Écoute puis mets [mixage] forcer_choeurs = true pour les garder.")


def etape_analyser(ch: Chanson):
    if not ch.cfg["analyse"].get("active", True):
        return None
    import soundfile as sf
    cible = ch.f["voix"].parent / f"analyse-v{V_ANA}.json"
    ch.f["analyse"] = cible
    if cible.exists():
        return False
    instru, sr = sf.read(str(ch.f["instrumental"]), dtype="float32")
    voix, _ = sf.read(str(ch.f["voix"]), dtype="float32")
    ecrire_json(cible, musique.analyser(instru, voix, sr))
    return True


def charger_voix_16k(ch: Chanson) -> np.ndarray:
    import soundfile as sf
    import librosa
    # Piste voix COMPLÈTE : mesuré le 13/12, la voix « principale » du modèle karaoké peut
    # être amputée sur certains morceaux (76 % rangés en chœurs), ce qui fausse l'alignement.
    voix, sr = sf.read(str(ch.f["voix"]), dtype="float32")
    mono = voix.mean(axis=1) if voix.ndim == 2 else voix
    return librosa.resample(mono, orig_sr=sr, target_sr=16000).astype(np.float32)


def langue(ch: Chanson) -> str:
    return ch.cfg["general"]["langue"]


def etape_transcrire(ch: Chanson, whisper: dict):
    """Whisper (faster-whisper via WhisperX) : seulement sans paroles ni sync manuel."""
    if ch.sync_manuel or ch.paroles:
        return None
    tc = ch.cfg["transcription"]
    k = cle(ch.f["sep_cle"], tc["modele_whisper"], tc["compute_type"], tc["batch_size"], langue(ch),
            identite(ch, "whisper"), V_TR)
    ch.f["tr_cle"] = k
    cible = ch.dossier / f"transcription-{k}.json"
    ch.f["transcription"] = cible
    if cible.exists():
        return False
    cle_modele = (tc["modele_whisper"], tc["compute_type"], langue(ch))
    if cle_modele not in whisper:
        for p in whisper.values():
            p.liberer()
        whisper.clear()

        def fabriquer(cfg=ch.cfg, lang=langue(ch)):
            with garde_reseau(cfg):
                import whisperx
                calmer_journaux()
                return whisperx.load_model(tc["modele_whisper"], "cuda", compute_type=tc["compute_type"],
                                           language=lang, local_files_only=hors_ligne(cfg))
        whisper[cle_modele] = Paresseux(f"Whisper {tc['modele_whisper']}", fabriquer)
    modele = whisper[cle_modele].get()
    res = modele.transcribe(charger_voix_16k(ch), batch_size=tc["batch_size"], language=langue(ch))
    ecrire_json(cible, {"langue": res.get("language", langue(ch)), "segments": res["segments"]})
    return True


def etape_aligner(ch: Chanson, aligneurs: dict) -> bool:
    """Alignement mot par mot → sync.json (paroles fournies ou transcription)."""
    from . import alignement as al
    sortie_sync = ch.dossier_sortie / f"{ch.nom}.sync.json"
    if ch.sync_manuel:
        doc = sync.charger(ch.sync_manuel, ch.duree or None)      # vérifie la correction manuelle
        ch.f["sync"] = ch.sync_manuel
        ch.avertissements += sync.avertissements(doc)
        return False
    modele_al = ch.cfg["alignement"].get("modele") or "defaut"
    prolong = ch.cfg["alignement"]["prolongation_mot"]
    if ch.paroles:
        mode, source_cle = "paroles", cle(lire_texte(ch.paroles))
    else:
        mode, source_cle = "transcription", ch.f["tr_cle"]
    k = cle(ch.f["sep_cle"], mode, source_cle, langue(ch), modele_al, prolong, identite(ch, "aligneur"), V_AL)
    cible = ch.dossier / f"sync-{k}.json"
    ch.f["sync"] = cible
    if cible.exists():
        doc = sync.charger(cible, ch.duree or None)
        calcule = False
    else:
        lang = langue(ch)
        # Indexé par langue ET modèle demandé : deux chansons de même langue qui demandent
        # des modèles différents n'utilisent pas le même aligneur.
        cle_al = (lang, modele_al)
        if cle_al not in aligneurs:
            for p in aligneurs.values():
                p.liberer()
            aligneurs.clear()

            def fabriquer(cfg=ch.cfg):
                with garde_reseau(cfg):
                    import whisperx
                    calmer_journaux()
                    return whisperx.load_align_model(
                        language_code=lang, device="cuda",
                        model_name=None if modele_al == "defaut" else modele_al,
                        model_cache_only=hors_ligne(cfg))
            aligneurs[cle_al] = Paresseux(f"alignement wav2vec2 ({lang}, {modele_al})", fabriquer)
        audio = charger_voix_16k(ch)
        db = al.niveaux_db(audio)
        if al.part_voix(db) < 0.03:
            raise ValueError(f"aucune voix détectée ({100 * al.part_voix(db):.1f} % du morceau) : "
                             "morceau instrumental ?")
        modele, meta = aligneurs[cle_al].get()
        if mode == "paroles":
            logp = al.emissions(modele, meta, audio, "cuda")
            lignes = al.aligner_paroles(lire_paroles(ch.paroles), logp, meta["dictionary"])
        else:
            import whisperx
            segs = al.filtrer_hallucinations(lire_json(ch.f["transcription"])["segments"], db)
            if not segs:
                raise ValueError("aucune parole fiable transcrite (morceau instrumental ? "
                                 "sinon fournis un fichier .txt de paroles)")
            res = whisperx.align(segs, modele, meta, audio, "cuda", return_char_alignments=False)
            lignes = al.lignes_depuis_whisperx(res["segments"])
        lignes = al.finaliser(lignes, ch.duree, prolong)
        doc = sync.document(ch.nom, lang, ch.duree, mode, lignes)
        sync.valider(doc, duree_audio=ch.duree or None)
        ecrire_json(cible, doc)
        calcule = True
    ch.avertissements += sync.avertissements(doc)
    # Copie modifiable pour la correction manuelle
    if not sortie_sync.exists() or lire_json(sortie_sync) != doc:
        ecrire_json(sortie_sync, doc)
    return calcule


def parametres_mix(ch: Chanson, doc: dict) -> dict:
    """Entrées EFFECTIVES du mélange : volumes après garde-fou des chœurs, état et seuil
    de ce garde-fou, passages d'assistance, identité des pistes séparées.

    Sert à la fois à la clé du mélange et à celle du rendu : une vidéo n'est réutilisée
    que si le son qu'elle contiendrait est exactement celui qu'on demande.
    """
    vol, assist = dict(ch.cfg["mixage"]), ch.cfg["assistance"]
    coupes = bool(ch.f.get("choeurs_coupes"))
    if coupes:
        vol["choeurs"] = 0.0
    passages = mixage.tous_les_passages(doc, assist, ch.cfg["style"]["seuil_decompte"])
    simple = (ch.f.get("choeurs") is None or not vol.get("choeurs", 1.0)) and not vol.get("voix_principale", 0) \
        and not (passages and assist.get("volume")) and vol.get("instrumental", 1.0) == 1.0
    return {"sep_cle": ch.f.get("sep_cle"), "kara_cle": ch.f.get("kara_cle"), "volumes": vol,
            "assistance_volume": assist.get("volume"), "fondu": assist.get("fondu"), "passages": passages,
            "choeurs_coupes": coupes, "part_choeurs": ch.f.get("part_choeurs"),
            "seuil_choeurs": ch.cfg["separation"].get("seuil_choeurs", 0.5), "simple": simple, "v": V_MIX}


def preparer_mix(ch: Chanson, doc: dict) -> Path:
    """Instrumentale + chœurs + assistance vocale, selon les volumes (cache par réglages)."""
    import soundfile as sf
    pm = parametres_mix(ch, doc)
    vol, assist, passages = pm["volumes"], ch.cfg["assistance"], pm["passages"]
    if pm["simple"]:
        return ch.f["instrumental"]
    k = cle(pm)
    cible = ch.dossier / f"mix-{k}.flac"
    if not cible.exists():
        instru, sr = sf.read(str(ch.f["instrumental"]), dtype="float32", always_2d=True)
        choeurs = sf.read(str(ch.f["choeurs"]), dtype="float32", always_2d=True)[0] if ch.f["choeurs"] else None
        principale = sf.read(str(ch.f["principale"]), dtype="float32", always_2d=True)[0] \
            if ch.f["principale"] != ch.f["voix"] or vol.get("voix_principale") or passages else None
        mix, securite = mixage.mixer(instru, choeurs, principale, sr, vol, assist, passages)
        if securite < 1:
            log.info("  mixage abaissé de %.1f dB pour éviter la saturation", -20 * np.log10(securite))
        ecrire_audio(cible, mix, sr)
    if passages:
        log.info("  assistance vocale sur %d passage(s)", len(passages))
    return cible


def preparer_audio_version(ch: Chanson, n: int, doc: dict) -> Path:
    mix = preparer_mix(ch, doc)
    if n == 0:
        return mix
    tr = ch.cfg["transposition"]
    # Identité = CONTENU de la source, pas son nom : deux séparations différentes donnent
    # toutes deux « instrumental.flac » (anomalie H03 de l'audit).
    k = cle(empreinte_fichier(mix), n, tr.get("qualite"), tr.get("formants"), V_TRANSPO)
    cible = ch.dossier / f"transpose{n:+d}-{k}.flac"
    if not cible.exists():
        log.info("  transposition %+d demi-tons…", n)
        musique.transposer(ch.cfg, mix, cible, n)
    return cible


def nom_video(ch: Chanson, etiquettes: list[str], suffixe: str = "") -> str:
    return ch.nom + "".join(f" [{e}]" for e in etiquettes if e) + suffixe + ".mp4"


def ecrire_analyse(ch: Chanson) -> None:
    if ch.f.get("analyse") and ch.f["analyse"].exists():
        ecrire_texte(ch.dossier_sortie / f"{ch.nom}.analyse.txt",
                     musique.rapport_analyse(lire_json(ch.f["analyse"]), ch.versions))


def variantes_paroles(ch: Chanson) -> list[tuple[str, dict]]:
    """Paroles de référence + montages multilingues déclarés dans <chanson>.toml.

    Un montage se corrige à la main comme la référence : copier
    sortie/<chanson>/<chanson> [<montage>].sync.json dans le dossier d'entrée.
    """
    base = sync.charger(ch.f["sync"], ch.duree or None)
    res = [("", base)] if ch.cfg.get("rendre_reference", True) else []
    for nom, sections in ch.cfg.get("montages", {}).items():
        manuel = ch.audio.with_name(f"{ch.nom} [{nom}].sync.json")
        if manuel.exists():
            doc = sync.charger(manuel, ch.duree or None)
        else:
            if base.get("mode") == "transcription":
                raise montage.MontageInvalide("un montage exige des paroles de référence fournies (.txt)")
            doc = montage.construire(base, langue(ch), ch.paroles_alt, sections)
            sync.valider(doc, f"montage {nom}", ch.duree or None)
            copie = ch.dossier_sortie / f"{ch.nom} [{nom}].sync.json"
            if not copie.exists() or lire_json(copie) != doc:
                ecrire_json(copie, doc)
        res.append((nom, doc))
    if not res:
        raise ValueError("rien à rendre : rendre_reference = false et aucun montage")
    return res


def identite_fond(cfg: dict) -> str:
    """Contenu de l'image de fond (une image remplacée sous le même nom change la clé)."""
    fond = str(cfg["style"].get("fond", "#000000"))
    if re.fullmatch(r"#?[0-9A-Fa-f]{6}", fond):
        return fond
    image = Path(fond)
    return empreinte_fichier(image) if image.is_file() else f"absente:{fond}"


def etape_rendre(ch: Chanson) -> bool:
    """Pour chaque variante de paroles × chaque tonalité : ASS + FFmpeg + contrôle."""
    ecrire_analyse(ch)
    registre_f = ch.dossier / "rendus.json"
    registre = lire_json(registre_f) if registre_f.exists() else {}
    calcule = False
    for nom_montage, doc in variantes_paroles(ch):
        for n, nom_preset in ch.versions:
            etiq = musique.etiquette(n, nom_preset)
            k = cle(doc, parametres_mix(ch, doc), ch.cfg["mixage"], ch.cfg["assistance"],
                    n, nom_preset, ch.cfg["style"], identite_fond(ch.cfg), ch.cfg["video"],
                    ch.cfg["transposition"].get("qualite"), ch.cfg["transposition"].get("formants"), V_RENDU)
            video = ch.dossier_sortie / nom_video(ch, [nom_montage, etiq])
            if video.exists() and registre.get(video.name) == k:
                ch.sorties.append(str(video))
                continue
            audio = preparer_audio_version(ch, n, doc)
            ass_f = ch.dossier / f"karaoke-{k}.ass"
            ecrire_texte(ass_f, ass_mod.generer(doc, ch.cfg["style"], ch.cfg["video"], ch.nom, etiq))
            rendu.rendre(ch.cfg, ass_f, audio, video, ch.duree)
            problemes = rendu.controler(ch.cfg, video, ch.duree)
            if problemes:
                raise RuntimeError(f"contrôle qualité de {video.name} : " + " ; ".join(problemes))
            registre[video.name] = k
            ecrire_json(registre_f, registre)
            ch.sorties.append(str(video))
            calcule = True
    return calcule


def etape_apercu(ch: Chanson, debut: float, duree: float) -> bool:
    ecrire_analyse(ch)
    for nom_montage, doc in variantes_paroles(ch):
        d0 = debut
        if d0 < 0:
            d0 = max(0.0, doc["lignes"][0]["mots"][0]["debut"] + float(doc.get("decalage", 0)) - 2.0)
        longueur = min(duree, max(1.0, ch.duree - d0))
        for n, nom_preset in ch.versions:
            etiq = musique.etiquette(n, nom_preset)
            audio = preparer_audio_version(ch, n, doc)
            ass_f = ch.dossier / f"apercu{n:+d}.ass"
            ecrire_texte(ass_f, ass_mod.generer(doc, ch.cfg["style"], ch.cfg["video"], ch.nom, etiq))
            video = ch.dossier_sortie / "apercus" / nom_video(ch, [nom_montage, etiq], f" (aperçu {int(d0)}s)")
            rendu.rendre(ch.cfg, ass_f, audio, video, ch.duree, debut=d0, extrait=longueur)
            ch.sorties.append(str(video))
    return True


# --- Lot complet ---------------------------------------------------------------------------

def traiter(chansons: list[Chanson], cfg: dict, apercu: tuple[float, float] | None = None) -> dict:
    t0 = time.perf_counter()
    stats: dict = {}
    Paresseux.chargements.clear()
    separateurs, whisper, aligneurs = {}, {}, {}
    memo_ressources: dict = {}
    lot_hors_ligne = hors_ligne(cfg)

    def liberer(*groupes):
        for g in groupes:
            for p in g.values():
                p.liberer()

    try:
        # Hors ligne : les appels couverts par le garde lèvent AccesReseauRefuse (pas un pare-feu).
        with garde_reseau(cfg):
            try:
                executer_etape(chansons, "preparation", lambda c: etape_preparer(c, cfg), stats)
                executer_etape(chansons, "ressources",
                               lambda c: etape_ressources(c, memo_ressources, lot_hors_ligne), stats)
                # Regroupe par séparateur pour éviter les rechargements
                chansons_tri = sorted(chansons, key=lambda c: str(cle_separateur(c.cfg, modele_separation(c.cfg)))
                                      if c.statut != "échec" else "")
                executer_etape(chansons_tri, "separation", lambda c: etape_separer(c, separateurs), stats)
                executer_etape(chansons, "separation_choeurs", lambda c: etape_separer_choeurs(c, separateurs), stats)
                liberer(separateurs)
                executer_etape(chansons, "analyse", etape_analyser, stats)
                executer_etape(chansons, "transcription", lambda c: etape_transcrire(c, whisper), stats)
                liberer(whisper)
                executer_etape(chansons, "alignement", lambda c: etape_aligner(c, aligneurs), stats)
                liberer(aligneurs)
                if apercu:
                    executer_etape(chansons, "apercu", lambda c: etape_apercu(c, *apercu), stats)
                else:
                    executer_etape(chansons, "rendu", etape_rendre, stats)
            finally:
                # Aussi en cas d'interruption ou d'erreur inattendue (appel réutilisé dans
                # un même processus) : aucun modèle ne reste référencé par ce lot.
                liberer(separateurs, whisper, aligneurs)
        interrompu = False
    except KeyboardInterrupt:
        interrompu = True
        log.warning("Interrompu. Relance la même commande : les étapes terminées ne seront pas refaites.")
    stats["chargements_modeles_s"] = dict(Paresseux.chargements)
    for c in chansons:
        if c.statut == "en cours":
            c.statut = "interrompu" if interrompu else "ok"
    return rapport(chansons, cfg, time.perf_counter() - t0, stats, interrompu)


def rapport(chansons: list[Chanson], cfg: dict, secondes: float, stats: dict, interrompu: bool) -> dict:
    r = {"date": datetime.now().isoformat(timespec="seconds"), "duree_totale_s": round(secondes, 1),
         "interrompu": interrompu, **stats, "chansons": []}
    for c in chansons:
        r["chansons"].append({"nom": c.nom, "statut": c.statut, "etape_echec": c.etape_echec,
                              "erreur": c.erreur, "duree_audio_s": round(c.duree, 1),
                              "paroles": "manuel" if c.sync_manuel else ("fournies" if c.paroles else "transcrites"),
                              "versions": [musique.etiquette(n, p) or "original" for n, p in c.versions],
                              "etapes": c.mesures, "avertissements": c.avertissements, "sorties": c.sorties})
    dossier = Path(cfg["chemins"]["sortie"]) / "rapports"
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    ecrire_json(dossier / f"rapport-{horodatage}.json", r)
    texte = resume_texte(r)
    ecrire_texte(dossier / f"rapport-{horodatage}.txt", texte)
    r["texte"] = texte
    return r


def resume_texte(r: dict) -> str:
    ok = [c for c in r["chansons"] if c["statut"] == "ok"]
    ko = [c for c in r["chansons"] if c["statut"] != "ok"]
    lignes = [f"Résumé : {len(ok)} réussie(s), {len(ko)} en échec ou interrompue(s) — "
              f"{r['duree_totale_s']:.0f} s au total", ""]
    for c in r["chansons"]:
        temps = " | ".join(f"{e} {m['secondes']:.0f}s{' (cache)' if m.get('cache') else ''}"
                           + (f" {m['vram_pic_mo']}Mo" if m.get("vram_pic_mo") and not m.get("cache") else "")
                           for e, m in c["etapes"].items())
        lignes.append(f"[{c['statut'].upper()}] {c['nom']} ({c['duree_audio_s']:.0f} s, paroles {c['paroles']})")
        if temps:
            lignes.append(f"    {temps}")
        if c["erreur"]:
            lignes.append(f"    erreur à l'étape {c['etape_echec']} : {c['erreur']}")
        for a in c["avertissements"]:
            lignes.append(f"    à vérifier : {a}")
        for s in c["sorties"]:
            lignes.append(f"    -> {s}")
    if r.get("chargements_modeles_s"):
        lignes += ["", "Chargement des modèles : " + ", ".join(
            f"{k} {v:.0f}s" for k, v in r["chargements_modeles_s"].items() if v)]
    return "\n".join(lignes) + "\n"
