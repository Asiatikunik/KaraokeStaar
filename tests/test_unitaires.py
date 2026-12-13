"""Tests rapides (sans GPU ni modèle) des parties déterministes."""
import re

import numpy as np
import pytest

from karaokestaar import alignement as al
from karaokestaar import ass, musique, sync
from karaokestaar.paroles import jetons_mot, lire_paroles

DICO = {"<pad>": 0, "|": 1, "a": 2, "b": 3, "c": 4, "e": 5, "'": 6}


def emission_synthetique(sequence: list[tuple[int, int]], taille=7) -> np.ndarray:
    """sequence = [(jeton, nb_trames)] ; renvoie des log-probas nettes."""
    trames = []
    for jeton, n in sequence:
        for _ in range(n):
            p = np.full(taille, 0.01)
            p[jeton] = 0.94
            trames.append(np.log(p / p.sum()))
    return np.array(trames)


def test_viterbi_retrouve_les_positions():
    # blanc x10, a x3, blanc x5, b x2, blanc x10
    logp = emission_synthetique([(0, 10), (2, 3), (0, 5), (3, 2), (0, 10)])
    chemin = al.viterbi_ctc(logp, [2, 3], blanc=0)
    assert list(np.where(chemin == 0)[0]) == [10, 11, 12]
    assert list(np.where(chemin == 1)[0]) == [18, 19]


def test_viterbi_sequence_longue():
    # > 127 jetons : vérifie l'absence de débordement des indices d'état
    seq = [(0, 3)]
    jetons = []
    for i in range(300):
        j = 2 + i % 3
        seq += [(j, 2), (0, 1)]
        jetons.append(j)
    chemin = al.viterbi_ctc(emission_synthetique(seq), jetons, blanc=0)
    assert chemin.max() == 299 and chemin[3] == 0


def test_viterbi_lettres_doublees():
    # « aa » exige un blanc entre les deux a
    logp = emission_synthetique([(0, 4), (2, 2), (0, 2), (2, 2), (0, 4)])
    chemin = al.viterbi_ctc(logp, [2, 2], blanc=0)
    assert set(chemin[4:6]) == {0} and set(chemin[8:10]) == {1}


def test_aligner_paroles_horaires_et_interpolation():
    # mots : « ab » « 2 » « ce » ; séparateur | entre mots alignables
    logp = emission_synthetique([(0, 50), (2, 5), (3, 5), (1, 10), (4, 5), (5, 5), (0, 20)])
    lignes = al.aligner_paroles([["ab", "2", "ce"]], logp, DICO)
    mots = lignes[0]["mots"]
    assert mots[0]["debut"] == pytest.approx(50 * al.TRAME)
    assert mots[1]["debut"] is None                       # « 2 » : aucun caractère connu
    assert mots[2]["debut"] == pytest.approx(70 * al.TRAME)
    fin = al.finaliser(lignes, duree=10.0, prolongation=0.35)
    m = fin[0]["mots"]
    assert m[1].get("interpole") and m[0]["fin"] <= m[1]["debut"] <= m[2]["debut"]
    assert all(a["debut"] <= b["debut"] for a, b in zip(m, m[1:]))
    assert all(x["fin"] > x["debut"] for x in m)


def test_jetons_accents_et_apostrophes():
    assert jetons_mot("Abé’c!", DICO) == [2, 3, 5, 6, 4]


def test_lire_paroles_ignore_sections(tmp_path):
    f = tmp_path / "p.txt"
    f.write_text("[Refrain]\nFeu rouge  au carrefour\n\n{Couplet 2}\nJ’arrive\n", encoding="utf-8")
    assert lire_paroles(f) == [["Feu", "rouge", "au", "carrefour"], ["J'arrive"]]


def test_lignes_depuis_whisperx_coupe_aux_pauses():
    segs = [{"words": [{"word": "un", "start": 0.0, "end": 0.3}, {"word": "deux.", "start": 0.4, "end": 0.7},
                       {"word": "trois", "start": 0.8, "end": 1.0}, {"word": "quatre", "start": 3.0, "end": 3.4}]}]
    lignes = al.lignes_depuis_whisperx(segs)
    assert [[m["texte"] for m in l["mots"]] for l in lignes] == [["un", "deux."], ["trois"], ["quatre"]]


def test_filtre_hallucinations_whisper():
    db = np.full(100, -120.0)          # 10 s de silence…
    db[20:40] = -20.0                  # … sauf une voix de 2 s à 4 s
    segs = [{"start": 2.0, "end": 4.0, "text": "Vraie phrase chantée"},
            {"start": 6.0, "end": 8.0, "text": "Phrase sur du silence"},
            {"start": 2.5, "end": 3.5, "text": "Sous-titrage FR 2021"},
            {"start": 2.0, "end": 3.0, "text": "..."}]
    assert [s["text"] for s in al.filtrer_hallucinations(segs, db)] == ["Vraie phrase chantée"]
    assert al.part_voix(db) == pytest.approx(0.2)


def doc_exemple(n_lignes=6, pause_apres=None):
    lignes, t = [], 10.0
    for i in range(n_lignes):
        if pause_apres is not None and i == pause_apres:
            t += 8.0
        mots = []
        for w in range(4):
            mots.append({"texte": f"mot{i}{w}", "debut": round(t, 2), "fin": round(t + 0.4, 2)})
            t += 0.5
        lignes.append({"mots": mots})
        t += 0.3
    return sync.document("Test", "fr", t + 10, "paroles", lignes)


STYLE = {"police": "Arial", "taille": 78, "gras": True, "couleur_texte": "#FFFFFF",
         "couleur_chantee": "#FFD400", "couleur_contour": "#000000", "contour": 4, "ombre": 2,
         "max_caracteres": 42, "anticipation_max": 8.0, "maintien": 0.6, "seuil_decompte": 4.0,
         "afficher_titre": True, "afficher_ton": True}
VIDEO = {"largeur": 1920, "hauteur": 1080}


def test_calendrier_affiche_la_suivante_et_sans_chevauchement():
    doc = doc_exemple(6, pause_apres=3)
    lignes = ass.lignes_affichage(doc, 42)
    plan = ass.calendrier(lignes, STYLE, titre_affiche=True)
    for i, p in enumerate(plan):
        assert p["app"] <= p["debut"] and p["disp"] >= p["fin"]
        if i + 1 < len(plan) and not plan[i + 1]["nouveau_bloc"]:
            # la ligne suivante est visible pendant que la ligne i est chantée
            assert plan[i + 1]["app"] <= p["debut"] + 0.01 or plan[i + 1]["app"] <= p["fin"]
        for j in range(i + 1, len(plan)):
            if plan[j]["slot"] == p["slot"]:
                assert plan[j]["app"] >= p["disp"] - 1e-6     # jamais deux lignes au même endroit
                break
    assert plan[3]["nouveau_bloc"] and plan[3]["slot"] == ass.HAUT


def test_karaoke_durees_coherentes():
    mots = [{"texte": "a", "debut": 1.0, "fin": 1.5}, {"texte": "b", "debut": 2.0, "fin": 2.2}]
    txt = ass.texte_karaoke(mots, app=0.5)
    durees = [int(x) for x in re.findall(r"\\kf?(\d+)", txt)]
    assert txt.startswith("{\\k50}") and sum(durees) == 170     # 0.5 → 2.2 s


def test_generer_ass_contient_decompte_et_etiquette():
    txt = ass.generer(doc_exemple(6, pause_apres=3), STYLE, VIDEO, "Titre", "Tông Nữ +5")
    assert "● ● ●" in txt and "Tông Nữ +5" in txt and "\\kf" in txt and "Style: Paroles" in txt


def test_couper_ligne_longue():
    mots = [{"texte": "x" * 10, "debut": i, "fin": i + 0.5} for i in range(6)]
    morceaux = ass.couper(mots, 42)
    assert len(morceaux) == 2 and all(ass._longueur(m) <= 42 for m in morceaux)


def test_versions_et_presets():
    v = musique.resoudre_versions(["original", "Tông Nữ", -2, "+3"], {"Tông Nữ": 5})
    assert v == [(0, ""), (5, "Tông Nữ"), (-2, ""), (3, "")]
    assert musique.etiquette(5, "Tông Nữ") == "Tông Nữ +5" and musique.etiquette(0, "") == ""
    with pytest.raises(musique.VersionInvalide):
        musique.resoudre_versions([7], {})
    with pytest.raises(musique.VersionInvalide):
        musique.resoudre_versions(["Tông Nam"], {})       # aucun preset universel implicite


def test_tonalite_la_majeur_synthetique():
    sr = 22050
    t = np.arange(sr * 4) / sr
    # accord de La majeur (La, Do#, Mi) + gamme
    y = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 277.18, 329.63, 440.0))
    r = musique.tonalite(y.astype(np.float32), sr)
    assert r["nom"] in ("La majeur", "Fa# mineur")       # relatives : ambiguïté connue


def test_validation_sync_correction_manuelle():
    doc = doc_exemple(2)
    sync.valider(doc)
    doc["lignes"][1]["mots"][0]["debut"] = 0.0                # retour en arrière
    with pytest.raises(sync.SyncInvalide):
        sync.valider(doc)


# --- Montages multilingues ---------------------------------------------------------
from karaokestaar import montage


def test_syllabes_francais_vietnamien():
    assert montage.syllabes("papier") == 2 and montage.syllabes("Xuân") == 1
    assert montage.syllabes("đường") == 1 and montage.syllabes("người") == 1
    # Limite connue : les hiatus français (« gé-ant ») comptent pour une syllabe.
    assert montage.syllabes("géant") == 1


def test_repartir_conserve_la_fenetre():
    ref = [{"texte": "Le", "debut": 10.0, "fin": 10.4}, {"texte": "géant", "debut": 10.5, "fin": 11.0},
           {"texte": "de", "debut": 11.1, "fin": 11.3}, {"texte": "papier", "debut": 11.4, "fin": 12.0}]
    alt = montage.repartir(ref, ["Lạc", "mất", "mùa", "xuân", "rồi"])
    assert alt[0]["debut"] == pytest.approx(10.0) and alt[-1]["fin"] <= 12.0 + 1e-6
    assert all(a["debut"] < b["debut"] for a, b in zip(alt, alt[1:]))


def test_construire_montage(tmp_path):
    doc = doc_exemple(4)
    vi = tmp_path / "c.vi.txt"
    vi.write_text("[Đoạn 1]\nmột hai ba bốn\nnăm sáu bảy tám\nchín mười\nmười một\n", encoding="utf-8")
    m = montage.construire(doc, "fr", {"vi": vi}, ["vi:2-3"])
    assert [l["langue"] for l in m["lignes"]] == ["fr", "vi", "vi", "fr"]
    assert m["lignes"][1]["mots"][0]["texte"] == "năm"
    assert m["lignes"][1]["mots"][0]["debut"] == doc["lignes"][1]["mots"][0]["debut"]
    sync.valider(m)
    with pytest.raises(montage.MontageInvalide):
        montage.construire(doc, "fr", {"vi": vi}, ["en:1-2"])
    court = tmp_path / "c.en.txt"
    court.write_text("one\n", encoding="utf-8")
    with pytest.raises(montage.MontageInvalide):
        montage.construire(doc, "fr", {"en": court}, ["en:1"])


# --- Mixage et assistance vocale -------------------------------------------------------
from karaokestaar import mixage


def test_lire_temps_et_passages():
    assert mixage.lire_temps("1:02.5") == 62.5 and mixage.lire_temps("75") == 75
    assert mixage.passages_manuels(["1:02-1:06"]) == [(62.0, 66.0)]
    with pytest.raises(ValueError):
        mixage.passages_manuels(["1:06-1:02"])


def test_enveloppe_fondus_progressifs():
    env = mixage.enveloppe(1000, 100, [(3.0, 5.0)], fondu=0.5)
    assert env[350:500].min() == 1.0 and env[:240].max() == 0.0
    assert 0 < env[270] < 1 and np.all(np.diff(env[250:300]) >= 0)    # montée sans saut


def test_mixer_volumes_et_assistance():
    n, sr = 1000, 100
    instru, ch, voix = (np.full((n, 2), v, dtype=np.float32) for v in (0.2, 0.1, 0.4))
    mix, s = mixage.mixer(instru, ch, voix, sr, {"instrumental": 1, "choeurs": 1, "voix_principale": 0},
                          {"volume": 0.5, "fondu": 0.1}, [(4.0, 6.0)])
    assert s == 1.0 and mix[100, 0] == pytest.approx(0.3) and mix[500, 0] == pytest.approx(0.5)
    fort, s = mixage.mixer(instru * 4, ch * 4, None, sr, {}, {}, [])
    assert s < 1 and np.abs(fort).max() <= 0.98 + 1e-6               # pas de saturation


def test_passages_auto_depuis_horaires():
    doc = doc_exemple(6, pause_apres=3)
    p = mixage.passages_auto(doc, ["entrees"], seuil_pause=4.0)
    assert len(p) == 2                                                # début + reprise après la pause
    with pytest.raises(ValueError):
        mixage.passages_auto(doc, ["aigus"], 4.0)
