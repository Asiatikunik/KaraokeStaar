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
