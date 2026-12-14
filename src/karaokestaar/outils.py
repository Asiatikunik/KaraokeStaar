"""Petits outils partagés : empreintes, écritures atomiques, FFmpeg, mesure GPU."""
from __future__ import annotations

import gc
import hashlib
import json
import logging
import os
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("karaoke")


# --- Empreintes (cache) ------------------------------------------------------

def empreinte_fichier(chemin: Path, taille_bloc: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        while bloc := f.read(taille_bloc):
            h.update(bloc)
    return h.hexdigest()


def cle(*parties) -> str:
    """Clé de cache courte, stable, calculée sur les entrées et paramètres d'une étape."""
    brut = json.dumps(parties, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(brut.encode("utf-8")).hexdigest()[:12]


_EMPREINTES: dict = {}


def empreinte_memorisee(chemin: Path, registre: Path | None = None) -> str:
    """SHA-256 d'un gros fichier (poids d'un modèle), recalculé seulement si sa taille ou sa
    date de modification change. `registre` : fichier JSON qui garde les empreintes entre
    deux lancements (évite de relire 1,5 Go de poids à chaque commande)."""
    chemin = Path(chemin)
    st = chemin.stat()
    signature = f"{chemin.resolve()}|{st.st_size}|{st.st_mtime_ns}"
    if signature in _EMPREINTES:
        return _EMPREINTES[signature]
    connues = {}
    if registre and registre.exists():
        try:
            connues = lire_json(registre)
        except (OSError, ValueError):
            connues = {}
    if signature not in connues:
        connues[signature] = empreinte_fichier(chemin)
        if registre:
            ecrire_json(registre, connues)
    _EMPREINTES[signature] = connues[signature]
    return connues[signature]


# --- Garde réseau (mode hors ligne) -------------------------------------------
# Les variables HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE ne concernent que Hugging Face :
# audio-separator, torchaudio (torch.hub) et NLTK savent aussi télécharger. En mode hors
# ligne, socket.getaddrinfo, socket.connect et connect_ex vers une cible non locale lèvent
# AccesReseauRefuse avant qu'un paquet ne parte. Non couverts : gethostbyname, UDP sans
# connexion (sendto), proxy local (127.0.0.1) et sockets ouverts par une bibliothèque
# native. Ce n'est pas un pare-feu (voir README, « Offline mode »).

class AccesReseauRefuse(Exception):
    """Accès réseau refusé en mode hors ligne.

    Hérite d'Exception, pas d'OSError ni de RuntimeError : les bibliothèques qui
    rattrapent ces erreurs pour essayer une autre adresse ne peuvent pas l'avaler.
    """


_LOCAUX = {None, "", "localhost", "127.0.0.1", "::1"}


def _est_local(hote) -> bool:
    if isinstance(hote, bytes):
        hote = hote.decode("ascii", "replace")
    return hote in _LOCAUX or (isinstance(hote, str) and hote.startswith("127."))


@contextmanager
def interdire_reseau():
    """Refuse, le temps du bloc, les appels réseau non locaux couverts (réentrant)."""
    import socket
    if getattr(socket.getaddrinfo, "_karaoke_garde", False):
        yield
        return
    orig_gai, orig_connect, orig_connect_ex = socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex

    def refuser(cible):
        raise AccesReseauRefuse(
            f"accès réseau refusé en mode hors ligne ({cible}). Une ressource manque : "
            "lance « karaoke modeles » (en ligne), puis « karaoke verifier ».")

    def gai(hote, *a, **k):
        if not _est_local(hote):
            refuser(hote)
        return orig_gai(hote, *a, **k)

    def adresse_locale(sock, adresse) -> bool:
        return sock.family not in (socket.AF_INET, socket.AF_INET6) or _est_local(adresse[0])

    def connect(sock, adresse):
        if not adresse_locale(sock, adresse):
            refuser(adresse)
        return orig_connect(sock, adresse)

    def connect_ex(sock, adresse):
        if not adresse_locale(sock, adresse):
            refuser(adresse)
        return orig_connect_ex(sock, adresse)

    gai._karaoke_garde = True
    socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = gai, connect, connect_ex
    try:
        yield
    finally:
        socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex = orig_gai, orig_connect, orig_connect_ex


# --- Écritures atomiques -------------------------------------------------------
# On écrit dans un fichier temporaire puis on le renomme : un arrêt brutal ne laisse
# jamais un fichier final à moitié écrit, donc la reprise peut se fier à son existence.

def ecrire_json(chemin: Path, donnees) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(donnees, f, ensure_ascii=False, indent=2)
    os.replace(tmp, chemin)


def lire_json(chemin: Path):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def ecrire_texte(chemin: Path, texte: str) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.name + ".tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)


def ecrire_audio(chemin: Path, donnees, sr: int) -> None:
    import soundfile as sf
    chemin.parent.mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name(chemin.stem + ".tmp" + chemin.suffix)
    sf.write(str(tmp), donnees, sr, subtype="PCM_24")
    os.replace(tmp, chemin)


# --- FFmpeg ------------------------------------------------------------------

class ErreurFFmpeg(RuntimeError):
    pass


def executer(cmd: list[str], cwd: Path | None = None) -> str:
    log.debug("commande : %s", " ".join(map(str, cmd)))
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode != 0:
        fin = "\n".join(p.stderr.strip().splitlines()[-12:])
        raise ErreurFFmpeg(f"{Path(cmd[0]).name} a échoué (code {p.returncode}) :\n{fin}")
    return p.stdout


def _outil(cfg: dict, nom: str) -> Path:
    """Exécutable FFmpeg : dossier [chemins].ffmpeg s'il est renseigné, sinon le PATH."""
    dossier = cfg["chemins"].get("ffmpeg")
    if dossier:
        return Path(dossier) / (nom + (".exe" if os.name == "nt" else ""))
    trouve = shutil.which(nom)
    if not trouve:
        raise FileNotFoundError(f"{nom} introuvable : installe FFmpeg ou renseigne [chemins].ffmpeg")
    return Path(trouve)


def ffprobe(cfg: dict, chemin: Path) -> dict:
    exe = _outil(cfg, "ffprobe")
    sortie = executer([exe, "-v", "error", "-print_format", "json", "-show_format",
                       "-show_streams", chemin])
    return json.loads(sortie)


def ffmpeg_exe(cfg: dict) -> Path:
    return _outil(cfg, "ffmpeg")


# --- GPU ---------------------------------------------------------------------

def liberer_gpu() -> None:
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


class MesureGPU:
    """Échantillonne la mémoire et l'utilisation GPU (NVML) dans un fil séparé.

    NVML voit toute la mémoire du processus (PyTorch, CTranslate2...), contrairement
    à torch.cuda.max_memory_allocated qui ne voit que PyTorch.
    """

    def __init__(self, periode: float = 0.25):
        self.periode = periode
        self.pic_mo = 0.0
        self.base_mo = 0.0
        self.utilisations: list[int] = []
        self._stop = threading.Event()
        self._ok = False
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nv = pynvml
            self._h = pynvml.nvmlDeviceGetHandleByIndex(0)
            self._ok = True
        except Exception:  # pas de GPU NVIDIA : mesures vides
            pass

    def _memoire(self) -> float:
        return self._nv.nvmlDeviceGetMemoryInfo(self._h).used / 2**20

    def _boucle(self):
        while not self._stop.is_set():
            try:
                self.pic_mo = max(self.pic_mo, self._memoire())
                self.utilisations.append(self._nv.nvmlDeviceGetUtilizationRates(self._h).gpu)
            except Exception:
                pass
            self._stop.wait(self.periode)

    def __enter__(self):
        if self._ok:
            self.base_mo = self.pic_mo = self._memoire()
            self._fil = threading.Thread(target=self._boucle, daemon=True)
            self._fil.start()
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.secondes = time.perf_counter() - self.t0
        if self._ok:
            self._stop.set()
            self._fil.join()
        return False

    def resultat(self) -> dict:
        r = {"secondes": round(self.secondes, 2)}
        if self._ok:
            r["vram_pic_mo"] = round(self.pic_mo)
            r["vram_ajout_mo"] = round(self.pic_mo - self.base_mo)
            if self.utilisations:
                r["gpu_util_moy"] = round(sum(self.utilisations) / len(self.utilisations))
        return r


@contextmanager
def chrono():
    d = {}
    t0 = time.perf_counter()
    yield d
    d["secondes"] = round(time.perf_counter() - t0, 2)
