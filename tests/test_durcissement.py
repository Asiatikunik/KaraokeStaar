"""Non-régression des anomalies de l'audit indépendant du 13/12/2026 (H01-H06, M01-M05).

Sans GPU, sans modèle réel et sans réseau : les modèles IA sont substitués ; la garde
réseau est vérifiée avec un enregistreur placé SOUS elle (au niveau du module socket),
qui noterait toute tentative ayant franchi la garde.
"""
import copy
import os
import shutil
import socket
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
import soundfile as sf

from karaokestaar import config, outils, pipeline as p, rendu, ressources, sync
from karaokestaar.outils import AccesReseauRefuse, interdire_reseau

RACINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def cfg(tmp_path):
    c = config.lire_toml(config.CONFIG_DEFAUT)      # sans config/local.toml personnel
    for k in ("entree", "sortie", "travail", "modeles"):
        c["chemins"][k] = str(tmp_path / k)
    return c


@pytest.fixture
def enregistreur(monkeypatch):
    """Remplace le réseau réel : toute cible qui l'atteint est notée puis refusée."""
    tentatives = []

    def gai(hote, *a, **k):
        tentatives.append(hote)
        raise OSError(f"test : {hote} intercepté")

    def connect(sock, adresse):
        tentatives.append(adresse)
        raise OSError(f"test : {adresse} intercepté")

    monkeypatch.setattr(socket, "getaddrinfo", gai)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect)
    return tentatives


def chanson(cfg, tmp_path, nom="essai") -> p.Chanson:
    ch = p.Chanson(nom, tmp_path / f"{nom}.wav", cfg=copy.deepcopy(cfg), dossier=tmp_path / "travail" / "x")
    ch.dossier.mkdir(parents=True, exist_ok=True)
    ch.versions = [(0, "")]
    return ch


DOC = sync.document("t", "fr", 6.0, "paroles", [{"mots": [{"texte": "la", "debut": 1.0, "fin": 2.0}]}])


# --- H01 : licence ---------------------------------------------------------------------

def test_h01_licence_mit_declaree():
    texte = (RACINE / "LICENSE").read_text(encoding="utf-8")
    assert texte.startswith("MIT License") and "Duy DANG" in texte
    projet = tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert projet["license"] == "MIT" and projet["license-files"] == ["LICENSE"]
    assert "to be decided" not in (RACINE / "README.md").read_text(encoding="utf-8")


# --- H03 : transposition --------------------------------------------------------------------

def test_h03_transposition_suit_le_contenu_de_la_source(cfg, tmp_path):
    ch = chanson(cfg, tmp_path)
    ch.f.update(choeurs=None, voix=Path("v"), principale=Path("v"), kara_cle="")
    cibles = []
    with patch("karaokestaar.musique.transposer", lambda c, s, t, n: t.write_bytes(s.read_bytes())):
        for contenu in ("A", "B"):
            source = tmp_path / contenu / "instrumental.flac"      # même nom de fichier
            source.parent.mkdir()
            source.write_text(contenu)
            ch.f.update(instrumental=source, sep_cle=contenu)
            cibles.append(p.preparer_audio_version(ch, 2, DOC))
    assert cibles[0] != cibles[1]
    assert cibles[1].read_text() == "B"


# --- H04 : rendu ------------------------------------------------------------------------

def test_h04_rendu_suit_garde_fou_choeurs_et_image_de_fond(cfg, tmp_path):
    ch = chanson(cfg, tmp_path)
    ch.f.update(choeurs=Path("c"), voix=Path("v"), principale=Path("pr"), sep_cle="S", kara_cle="K",
                choeurs_coupes=False, part_choeurs=0.4)
    image = tmp_path / "fond.png"
    image.write_bytes(b"premiere")
    ch.cfg["style"]["fond"] = str(image)
    rendus = []

    def faux_rendu(c, ass, audio, cible, duree):
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(b"video")
        rendus.append(cible)

    with patch.object(p, "variantes_paroles", return_value=[("", DOC)]), \
            patch.object(p, "preparer_audio_version", return_value=Path("audio")), \
            patch.object(rendu, "rendre", faux_rendu), patch.object(rendu, "controler", return_value=[]):
        assert p.etape_rendre(ch) is True
        assert p.etape_rendre(ch) is False                   # rien n'a changé : cache
        ch.cfg["separation"]["seuil_choeurs"] = 0.1          # le garde-fou coupe maintenant
        ch.f["choeurs_coupes"] = True
        assert p.etape_rendre(ch) is True
        image.write_bytes(b"seconde")                        # même chemin, autre contenu
        assert p.etape_rendre(ch) is True
    assert len(rendus) == 3


def test_h04_le_mix_coupe_les_choeurs_quand_le_garde_fou_le_demande(cfg, tmp_path):
    ch = chanson(cfg, tmp_path)
    ch.f.update(choeurs=Path("c"), sep_cle="S", kara_cle="K", choeurs_coupes=True)
    pm = p.parametres_mix(ch, DOC)
    assert pm["volumes"]["choeurs"] == 0.0 and pm["choeurs_coupes"]
    ch.f["choeurs_coupes"] = False
    assert p.cle(p.parametres_mix(ch, DOC)) != p.cle(pm)


def test_h04_cles_identiques_entre_premier_calcul_et_relecture(cfg, tmp_path):
    """La part des chœurs ne doit pas différer entre le calcul et la relecture du fichier :
    sinon le second passage refait le mélange et la vidéo alors que rien n'a changé."""
    pistes = tmp_path / "kara"
    pistes.mkdir()
    for nom, niveau in (("voix_principale", 0.5), ("choeurs", 0.055)):     # part ≈ 0,011955…
        sf.write(pistes / f"{nom}.flac", np.full(4000, niveau, dtype=np.float32), 8000)
    parts, cles = [], []
    for _ in range(2):                                       # calcul, puis relecture
        ch = chanson(cfg, tmp_path)
        ch.f.update(choeurs=pistes / "choeurs.flac", principale=pistes / "voix_principale.flac",
                    sep_cle="S", kara_cle="K")
        p.verifier_repartition(ch)
        parts.append(ch.f["part_choeurs"])
        cles.append(p.cle(p.parametres_mix(ch, DOC)))
    assert parts[0] == parts[1] and cles[0] == cles[1]


# --- H05 : hors ligne -----------------------------------------------------------------------

def test_h05_garde_refuse_avant_tout_paquet(enregistreur):
    import requests
    with interdire_reseau():
        with pytest.raises(AccesReseauRefuse):
            requests.get("https://raw.githubusercontent.com/x/y", timeout=5)
        with pytest.raises(AccesReseauRefuse):
            socket.create_connection(("93.184.216.34", 443), timeout=5)   # IP littérale
    assert enregistreur == []


def test_h05_garde_laisse_passer_le_local_et_se_retire(enregistreur):
    with interdire_reseau():
        with pytest.raises(OSError):                 # atteint l'enregistreur : local autorisé
            socket.getaddrinfo("localhost", 80)
    assert enregistreur == ["localhost"]
    with pytest.raises(OSError):
        socket.getaddrinfo("example.org", 80)        # garde retirée à la sortie du bloc
    assert enregistreur[-1] == "example.org"


def ecrire_separation(cfg, liste_publique=True, yaml=True):
    """Dossier de séparation : poids FACTICE (somme publiée fausse), liste et YAML au choix."""
    d = Path(cfg["chemins"]["modeles"]) / "separation"
    d.mkdir(parents=True, exist_ok=True)
    m = cfg["separation"]["modele_instrumental"]
    (d / m).write_bytes(b"factice")
    reel = os.environ.get("KARAOKE_SEPARATION_PUBLIQUE")       # dossier de modèles réel (facultatif)
    if liste_publique:
        if not reel:
            pytest.skip("KARAOKE_SEPARATION_PUBLIQUE non défini (download_checks.json réel requis)")
        shutil.copy(Path(reel) / "download_checks.json", d)
    if yaml and reel:
        shutil.copy(Path(reel) / m.replace(".ckpt", ".yaml"), d)
    return d / m


@pytest.mark.parametrize("liste_publique", [False, True])
def test_h05_audio_separator_refuse_sans_telecharger(cfg, enregistreur, liste_publique):
    poids = ecrire_separation(cfg, liste_publique=liste_publique)
    import requests
    appels = []
    with patch.object(requests, "get", lambda url, *a, **k: appels.append(url)):
        with pytest.raises(AccesReseauRefuse) as e:
            p.fabrique_separateur(cfg, poids.name)()
    assert appels == [] and enregistreur == []
    attendu = "somme de contrôle" if liste_publique else "download_checks.json"
    assert attendu in str(e.value)
    assert poids.read_bytes() == b"factice"          # fichier corrompu NON supprimé hors ligne


def test_h05_torchaudio_refuse_sans_telecharger(enregistreur, tmp_path, monkeypatch):
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    import whisperx
    with interdire_reseau():
        with pytest.raises(AccesReseauRefuse):
            whisperx.load_align_model(language_code="fr", device="cpu", model_cache_only=True)
    assert enregistreur == []


def test_h05_nltk_refuse_sans_telecharger(enregistreur, tmp_path):
    import nltk
    with interdire_reseau():
        with pytest.raises(Exception):
            nltk.download("punkt_tab", download_dir=str(tmp_path), quiet=True, raise_on_error=True)
    assert enregistreur == []


def test_h05_inventaire_signale_tout_ce_qui_manque(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    ecrire_separation(cfg, liste_publique=False)
    # Whisper (cache Hugging Face de la machine) n'est pas testé ici : il dépend du poste.
    liste, _ = ressources.requises(cfg, transcription=False, alignement=True)
    absents = [r.nom for r in liste if not r.presente]
    assert any(n.startswith("séparation") for n in absents)
    assert any(n.startswith("alignement") for n in absents)


def test_h05_lot_hors_ligne_echoue_a_l_etape_ressources(cfg, tmp_path, enregistreur):
    ch = chanson(cfg, tmp_path)
    ch.sync_manuel = tmp_path / "x.sync.json"           # pas besoin d'alignement
    ecrire_separation(cfg, liste_publique=False)
    with pytest.raises(ressources.RessourcesManquantes) as e:
        p.etape_ressources(ch, {}, True)
    assert "download_checks.json" in str(e.value) and enregistreur == []


# --- H06 : réutilisation des modèles --------------------------------------------------------

def test_h06_separateur_selon_parametres_de_construction(cfg):
    cfg2 = copy.deepcopy(cfg)
    cfg2["separation"]["segment_size"] = 128
    seps = {}
    fabrique = lambda c, m: lambda: SimpleNamespace(segment_size=c["separation"]["segment_size"])
    with patch.object(p, "fabrique_separateur", fabrique):
        a = p.obtenir_separateur(seps, cfg, "m")
        b = p.obtenir_separateur(seps, cfg2, "m")
        c = p.obtenir_separateur(seps, cfg2, "m")
    assert a is not b and b is c and b.segment_size == 128


def test_h06_aligneur_selon_modele_demande(cfg, tmp_path):
    paroles = tmp_path / "p.txt"
    paroles.write_text("a", encoding="utf-8")
    charges, utilises = [], []

    def load_align_model(**kw):
        charges.append(kw["model_name"])
        return kw["model_name"], {"dictionary": {"[pad]": 0, "a": 1}, "type": "test"}

    def emissions(modele, *a):
        utilises.append(modele)
        r = np.full((300, 2), -10.0)
        r[:, 0] = 0
        r[50:100, 1] = 1
        return r

    aligneurs = {}
    with patch.dict(sys.modules, {"whisperx": SimpleNamespace(load_align_model=load_align_model)}), \
            patch.object(p, "charger_voix_16k", return_value=np.ones(96000, dtype=np.float32) * 0.1), \
            patch("karaokestaar.alignement.emissions", emissions):
        for m in ("modele-A", "modele-B"):
            c = copy.deepcopy(cfg)
            c["alignement"]["modele"] = m
            ch = p.Chanson(m, tmp_path / "f.wav", paroles=paroles, cfg=c, dossier=tmp_path / m, duree=6)
            ch.f["sep_cle"] = "S"
            p.etape_aligner(ch, aligneurs)
    assert charges == ["modele-A", "modele-B"] and utilises == ["modele-A", "modele-B"]


# --- M01 : collisions ---------------------------------------------------------------------------

def test_m01_noms_identiques_refuses(cfg, tmp_path):
    entree = tmp_path / "entree"
    entree.mkdir()
    for nom in ("same.mp3", "Same.wav", "autre.flac"):
        (entree / nom).write_bytes(b"x")
    ch = {c.audio.name: c for c in p.decouvrir(entree, cfg)}
    assert ch["same.mp3"].statut == ch["Same.wav"].statut == "échec"
    assert "même nom" in ch["same.mp3"].erreur
    assert ch["autre.flac"].statut == "en cours"


# --- M02 : identité des caches -------------------------------------------------------------------

def test_m02_cle_separation_suit_poids_et_preparation(cfg, tmp_path):
    ch = chanson(cfg, tmp_path)
    ch.id, ch.f["prep_cle"], ch.f["source"] = "abc", "P1", tmp_path / "s.flac"
    cles = []
    with patch.object(p, "obtenir_separateur", return_value=None), \
            patch.object(p, "separer_vers", lambda *a: None):
        for prep, poids in (("P1", "w1"), ("P1", "w2"), ("P2", "w2")):
            ch.f["prep_cle"] = prep
            ch.f["identites"] = {f"sep:{cfg['separation']['modele_instrumental']}": poids}
            p.etape_separer(ch, {})
            cles.append(ch.f["sep_cle"])
    assert len(set(cles)) == 3


def test_m02_cle_transcription_suit_compute_type_et_batch(cfg, tmp_path):
    ch = chanson(cfg, tmp_path)
    ch.f["sep_cle"] = "S"
    modele = SimpleNamespace(transcribe=lambda *a, **k: {"language": "fr", "segments": []})
    cles = []
    with patch.dict(sys.modules, {"whisperx": SimpleNamespace(load_model=lambda *a, **k: modele)}), \
            patch.object(p, "charger_voix_16k", return_value=np.zeros(16000, dtype=np.float32)):
        for ct, bs in (("float16", 8), ("int8", 8), ("int8", 4)):
            ch.cfg["transcription"].update(compute_type=ct, batch_size=bs)
            p.etape_transcrire(ch, {})
            cles.append(ch.f["tr_cle"])
    assert len(set(cles)) == 3


# --- M03 : validation des sync ---------------------------------------------------------------------

@pytest.mark.parametrize("valeur", [float("nan"), float("inf"), "1.0", True, None])
def test_m03_horaires_non_numeriques_refuses(valeur):
    doc = copy.deepcopy(DOC)
    doc["lignes"][0]["mots"][0]["debut"] = valeur
    with pytest.raises(sync.SyncInvalide):
        sync.valider(doc)


def test_m03_bornes_et_decalage():
    doc = copy.deepcopy(DOC)
    sync.valider(doc, duree_audio=6.0)
    with pytest.raises(sync.SyncInvalide):
        sync.valider(doc, duree_audio=1.0)                  # finit après l'audio (marge 0,5 s)
    doc["decalage"] = -1.5
    with pytest.raises(sync.SyncInvalide):
        sync.valider(doc)                                   # commence avant 0 avec le décalage
    doc["decalage"] = float("nan")
    with pytest.raises(sync.SyncInvalide):
        sync.valider(doc)


def test_m03_confiance_nan_toleree():
    doc = copy.deepcopy(DOC)
    doc["lignes"][0]["mots"][0]["confiance"] = float("nan")   # score possible de WhisperX
    sync.valider(doc, duree_audio=6.0)


# --- M04 : libération des modèles -----------------------------------------------------------------

def test_m04_modeles_liberes_apres_interruption(cfg, tmp_path):
    cfg["general"]["hors_ligne"] = False
    ch = chanson(cfg, tmp_path)
    vus = {}

    def separer(c, seps):
        p.obtenir_separateur(seps, c.cfg, "m")
        vus.update(seps)
        return True

    def interrompre(c, seps):
        raise KeyboardInterrupt

    with patch.object(p, "etape_preparer", return_value=True), \
            patch.object(p, "etape_ressources", return_value=None), \
            patch.object(p, "fabrique_separateur", lambda c, m: lambda: object()), \
            patch.object(p, "etape_separer", separer), patch.object(p, "etape_separer_choeurs", interrompre):
        r = p.traiter([ch], cfg)
    assert r["interrompu"] and vus and all(x.valeur is None for x in vus.values())


# --- M05 : diagnostic d'installation ---------------------------------------------------------------

def test_m05_poids_factice_non_conforme(cfg):
    d = Path(cfg["chemins"]["modeles"]) / "separation"
    d.mkdir(parents=True)
    poids = d / cfg["separation"]["modele_instrumental"]
    poids.write_bytes(b"factice")
    ok, detail, _ = ressources.controler_fichier(poids, d / "registre.json", ressources.sommes_publiees())
    assert not ok and "somme" in detail


def test_m05_verifier_echoue_avec_un_poids_factice(tmp_path):
    ffmpeg = os.environ.get("KARAOKE_FFMPEG") or (str(Path(shutil.which("ffmpeg")).parent) if shutil.which("ffmpeg") else "")
    if not ffmpeg:
        pytest.skip("FFmpeg introuvable (définir KARAOKE_FFMPEG)")
    modeles = tmp_path / "modeles" / "separation"
    modeles.mkdir(parents=True)
    (modeles / "model_bs_roformer_ep_317_sdr_12.9755.ckpt").write_bytes(b"factice")
    toml = tmp_path / "c.toml"
    toml.write_text("[chemins]\n" + "".join(f'{k} = "{(tmp_path / k).as_posix()}"\n'
                                            for k in ("entree", "sortie", "travail", "modeles"))
                    + f'ffmpeg = "{Path(ffmpeg).as_posix()}"\n', encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(RACINE / "src"), "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "-m", "karaokestaar.cli", "--config", str(toml), "verifier"],
                       capture_output=True, text=True, encoding="utf-8", env=env, timeout=600)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "ÉCHEC" in r.stdout and "download_checks.json" in r.stdout
