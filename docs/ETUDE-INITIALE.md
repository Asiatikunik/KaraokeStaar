# KARAOKE AI — Étude initiale et plan MVP

Date : 13 décembre 2026. Statut : proposition, rien n'est installé ni implémenté.
Légende : **[V]** vérifié (machine ou source lue), **[H]** hypothèse à confirmer en phase 0.

---

## 1. Environnement constaté (lecture seule)

| Élément | Constat | Conséquence |
|---|---|---|
| CPU | i7-10700K, 8 cœurs / 16 threads [V] | Rendu FFmpeg CPU correct |
| RAM | 32 Go [V] | Largement suffisant |
| GPU | RTX 2070, 8 Go VRAM, compute 7.5, pilote 610.88 [V] | CUDA OK ; FP16 OK ; pas de BF16 natif ; NVENC (Turing) disponible |
| CUDA toolkit | `nvcc` absent [V] | Pas nécessaire : les roues PyTorch embarquent CUDA |
| Disques | C: 211 Go libres, F: 1,7 To libres [V] | Mettre caches de modèles et dossiers de travail sur F: (à décider) |
| Python | 3.13 système ; un CPython 3.11 géré par uv dans un autre projet local [V] | Créer un environnement **dédié** (3.11 ou 3.12) ; ne pas réutiliser celui d'un autre projet |
| Bibliothèques existantes | `outils/voix/.venv` : torch 2.6.0+cu124, torchaudio, librosa, transformers [V] | Preuve que torch CUDA fonctionne sur cette machine ; ne pas le modifier |
| FFmpeg | absent du PATH ; un binaire embarqué par Remotion dans un autre projet local [V] | Ce binaire est probablement compilé sans libass [H] → prévoir un FFmpeg complet (build gyan.dev « full ») |
| Node / Remotion | Node 26 ; Remotion utilisé dans un autre projet local [V] | Savoir-faire réutilisable plus tard, pas nécessaire au MVP |
| Docker / WSL | présents [V] | Non nécessaires ; le natif Windows suffit |
| `uv` | absent du PATH [V] | Gestionnaire d'environnement recommandé (léger) |

---

## 2. Solutions existantes

### 2.1 Outils « tout-en-un »

| Projet | Ce qu'il fait | Licence | Maturité | Verdict |
|---|---|---|---|---|
| [nomadkaraoke/karaoke-gen](https://github.com/nomadkaraoke/karaoke-gen) | Pipeline complet : séparation (MDX/Demucs), synchro Whisper, revue des paroles, rendu MP4/CDG, upload YouTube | MIT | Très actif (≈2 000 commits) [V] | Le plus proche du besoin, mais lourd, orienté cloud (backend Google Cloud, AudioShake, RunPod, Modal, upload YouTube), interface de revue hébergée par défaut, Windows non documenté. **Source d'inspiration, pas socle** |
| [python-lyrics-transcriber](https://github.com/nomadkaraoke/python-lyrics-transcriber) | ASS/LRC mot par mot, correction par LLM | MIT | **Archivé le 19/01/2026** [V] | Écarté |
| [gabrielxcom/ELYSY](https://github.com/gabrielxcom/elysy) | Appli Flask locale : Demucs + WhisperX, **cale les timestamps sur les paroles fournies**, éditeur mot par mot (±0,1 s, undo), export LRC enrichi/SRT/JSON | MIT | 5 commits, 11 étoiles [V] ; Windows supporté (install.bat) [V] | Pas de vidéo, pas d'ASS, maturité faible. **Bonne idée à reprendre** (paroles fournies + appariement) ; son éditeur peut servir d'outil de correction transitoire via import/export LRC [H] |
| [karaokenerds/karaoke-generator](https://github.com/karaokenerds/karaoke-generator) | Ancêtre de karaoke-gen | — | Archivé | Écarté |
| [UltraStarKaraokeMaker](https://raw.githubusercontent.com/walterfr/UltraStarKaraokeMaker/main/README.en.md) | htdemucs + WhisperX, appli Tauri | — | — | Format UltraStar, pas vidéo. Écarté |
| Nightingale ([article](https://gigazine.net/gsc_news/en/20260319-nightingale)) | Lecteur karaoké (UVR + WhisperX) | GPL-3.0 | 2026 | Application de jeu, GPL contaminante. Écarté |
| [auto-karaoke](https://pypi.org/project/auto-karaoke) | ASS à partir d'audio + texte (whisper-timestamped) | — | Ancien (0.0.6) | Écarté |

**Conclusion** : aucun projet ne couvre l'ensemble du besoin localement, simplement, sous Windows, avec un rendu maîtrisé. Les briques, elles, existent et sont mûres. Recommandation : **assembler des briques éprouvées dans un orchestrateur fin**, en reprenant l'idée clé d'ELYSY et les choix de modèles de karaoke-gen.

### 2.2 Séparation voix / instrumentale

| Solution | Points forts | Limites | Licence |
|---|---|---|---|
| Demucs v4 (htdemucs, htdemucs_ft) | Référence historique, 4 stems | Voix ≈10–10,8 dB SDR (exemple audio-separator) [V] ; dépôt Meta peu maintenu [H] | MIT |
| Ultimate Vocal Remover (GUI) | Énorme catalogue de modèles | Application graphique, pas scriptable proprement | MIT |
| MDX-Net (ONNX) | Rapide, léger | Inférieur aux RoFormer en qualité | Modèles UVR |
| **BS-RoFormer / Mel-RoFormer** | État de l'art : voix ≈12,4–13 dB SDR dans les exemples [V] ; Mel-RoFormer > BS-RoFormer sur la voix dans l'article ([arXiv 2310.01809](https://arxiv.org/pdf/2310.01809)) | Plus lent, plus de VRAM | Modèles communautaires, licences variables [H] |
| **[python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator)** | Bibliothèque/CLI qui exécute **tous** les modèles UVR (MDX, VR, Demucs, RoFormer), sommes SHA-256 des modèles, découpage `--chunk_duration`, ensembles (`vocal_balanced`, `karaoke`) | CUDA documenté 11.8/12.2 [V] ; à valider avec torch récent [H] | MIT |

**Choix** : `audio-separator` avec un BS-RoFormer viperx-1297 par défaut, comparé en phase 0 à un Mel-RoFormer Kim et à htdemucs_ft. Spécificité karaoké : on veut retirer la **voix principale** ; les modèles « karaoke » (lead vs chœurs) gardent les chœurs dans l'instru. À tester sur les ad-libs.

### 2.3 Transcription et alignement

| Solution | Rôle | Points forts | Limites |
|---|---|---|---|
| Whisper (OpenAI) | Transcription | Référence | Lent, timestamps de mots imprécis |
| faster-whisper (CTranslate2) | Transcription | 2–4× plus rapide, int8/fp16, large-v3 tient sur 8 Go [H] | Timestamps mots ≈ approximatifs |
| **WhisperX** | Transcription + **alignement forcé** wav2vec2 par langue | Timestamps mot par mot, modèle FR disponible [H à confirmer : modèle par défaut] | Dépendances lourdes, version torch imposée (ELYSY : torch 2.8) [V] |
| stable-ts | Transcription + `align(audio, texte)` | Aligne un texte **fourni**, simple | Qualité sur chant à mesurer |
| torchaudio MMS_FA | Alignement forcé CTC multilingue | Aligne un texte fourni, léger | Poids MMS sous licence CC-BY-NC [H] → gênant si publication monétisée |
| Montreal Forced Aligner | Alignement phonétique | Meilleur que WhisperX sur la parole ([étude 2024](https://arxiv.org/pdf/2406.19363)) [V] | Installation conda, dictionnaire FR, mauvais sur l'argot et les mots inventés |

**Point clé pour le rap français** : la transcription automatique d'un rap rapide (argot, verlan, ad-libs, voix doublées) sera imparfaite. Il faut donc **aligner des paroles fournies** (tapées ou obtenues légalement par l'utilisateur) plutôt que de faire confiance à la transcription. La transcription sert à : (a) produire un brouillon quand aucun texte n'est fourni, (b) apparier le texte fourni sur la timeline (méthode ELYSY).

### 2.4 Rendu vidéo

| Solution | Points forts | Limites |
|---|---|---|
| **FFmpeg + ASS (libass)** | Balises `\kf` = **remplissage progressif natif** blanc→jaune, mot par mot ; rendu en une commande ; NVENC possible ; aucun runtime JS | Animations limitées (suffisant pour le style demandé) ; nécessite un FFmpeg avec libass |
| Remotion | Animations libres en React, déjà maîtrisé dans un autre projet | Lourd (Chromium), lent en 1080p long, **licence payante pour entreprises > 3 personnes** [V à reconfirmer] |

**Choix** : ASS + FFmpeg pour le MVP. Remotion seulement si un besoin visuel le justifie plus tard.

---

## 3. Architecture proposée

Orchestrateur Python **déterministe**, sans LLM ni agent : une suite d'étapes, chacune lit des fichiers et en écrit, avec cache par empreinte. Les modèles IA n'interviennent qu'aux étapes 2 à 4.

```mermaid
flowchart TD
    A[Audio MP3/WAV/FLAC] --> P[1. Analyse ffprobe<br/>durée, SR, loudness, hash]
    P --> N[Normalisation WAV 44,1 kHz]
    N --> S[2. Séparation<br/>audio-separator RoFormer]
    S --> V[vocals.wav]
    S --> I[instrumental.wav]
    L[(Paroles fournies .txt<br/>optionnel)] --> M
    V --> T[3. Transcription<br/>faster-whisper / WhisperX]
    T --> M[4a. Appariement texte fourni<br/>↔ transcription]
    M --> AL[4b. Alignement forcé mot à mot<br/>WhisperX align / stable-ts]
    AL --> J[5. sync.json<br/>lignes, mots, début/fin, confiance]
    J --> VAL[Validation timestamps<br/>ordre, chevauchements, durées]
    VAL --> E{6. Correction manuelle ?}
    E -->|édition JSON / éditeur| J
    E -->|validé| ASS[7a. Génération karaoke.ass<br/>\kf, ligne suivante, décompte]
    ASS --> R[7b. FFmpeg : fond + ASS + instrumentale]
    I --> R
    R --> Q[8. Contrôle qualité<br/>durée, sync A/V, mots faible confiance]
    Q --> O[9. MP4 1920×1080]
    Q --> H{{Validation humaine + droits<br/>avant toute publication}}
```

### Principes
- **Cache** : chaque étape écrit dans `work/<hash-audio>/` avec un manifeste (empreinte entrée + configuration + version du modèle). Si rien n'a changé, l'étape est sautée. Changer de modèle d'alignement ne relance pas la séparation.
- **Reprise** : écriture atomique (fichier temporaire puis renommage) ; une étape interrompue est simplement relancée.
- **Mémoire GPU** : étapes séquentielles, modèle déchargé après chaque étape (8 Go ne permettent pas de tout garder).
- **Configuration** : un fichier TOML (modèles, langue, style, chemins des caches).
- **Mesures** : `metrics.json` par exécution (durée par étape, pic VRAM/RAM, modèle utilisé).
- **Journaux** : `run.log` par morceau.
- **Format pivot** : `sync.json` est la seule vérité ; ASS, LRC et vidéo en sont dérivés. Toute correction se fait là.

### Rendu (ASS)
- Paroles blanches, `\kf` remplit en jaune au rythme du mot.
- Deux lignes : la ligne courante et la suivante en gris (affichage anticipé).
- Décompte (3 points ou barre) si un silence vocal dépasse ≈4 s avant une ligne.
- Police lisible (sans-serif grasse), contour fin, fond noir ou image fournie.

---

## 4. Risques

| Risque | Probabilité | Impact | Atténuation |
|---|---|---|---|
| **Droits** : paroles et instrumentale dérivée sont protégées ; publier « Feu rouge » sur YouTube sans licence (éditeur/SACEM, label) expose à Content ID, retrait ou avertissement | Certaine si publication | Élevé | Usage strictement local pour l'expérimentation ; aucune publication ; vérification des droits par l'utilisateur avant toute diffusion |
| Rap rapide mal transcrit | Élevée | Élevé | Paroles fournies + alignement forcé ; correction manuelle |
| Ad-libs et doublages restant dans l'instru ou perturbant l'alignement | Élevée | Moyen | Tester modèles « karaoke » ; marquer les ad-libs `(…)` dans le texte, non alignés ou alignés en option |
| Conflits de versions torch (WhisperX impose sa version) | Moyenne | Moyen | Environnement isolé ; WhisperX et audio-separator éventuellement dans deux environnements |
| 8 Go VRAM insuffisants pour large-v3 + alignement large | Faible–moyenne | Moyen | int8_float16, déchargement entre étapes, découpage |
| FFmpeg sans libass | Moyenne | Faible | Build FFmpeg complet dédié |
| Licences des poids (MMS CC-BY-NC, modèles UVR communautaires) | Moyenne | Moyen si publication | Registre des modèles avec leur licence |
| Téléchargements de modèles volumineux (≈5–10 Go) | Certaine | Faible | Cache sur F:, une seule fois |

---

## 5. Ressources estimées (pour un morceau de 4 min) [H, à mesurer]

| Étape | Temps RTX 2070 | VRAM | Disque |
|---|---|---|---|
| Séparation BS-RoFormer | 1–3 min | 4–6 Go | ≈90 Mo de WAV |
| Transcription faster-whisper large-v3 | 0,5–1,5 min | 3–5 Go | — |
| Alignement wav2vec2 | < 30 s | 1–3 Go | — |
| Rendu 1080p ASS (NVENC) | 1–2 min | < 1 Go | ≈100–200 Mo |
| **Total** | **≈4–8 min** | pic ≈6 Go | Modèles : 5–10 Go une fois |

---

## 6. Plan d'implémentation

**Phase 0 — Banc d'essai (½–1 journée, après accord sur les installations)**
1. Installer `uv`, un FFmpeg complet, un environnement Python dédié avec torch CUDA.
2. Séparation de *Feu rouge* (fichier que tu fournis) avec 3 modèles ; écoute comparative.
3. Transcription + alignement : WhisperX vs stable-ts sur la piste vocale, avec et sans paroles fournies.
4. Annoter à la main 60 s de référence (début/fin de chaque mot) pour mesurer l'erreur.
5. Décision écrite des modèles par défaut.

**Phase 1 — MVP en ligne de commande**
- `karaoke run chanson.mp3 --lyrics paroles.txt` → MP4.
- Étapes, cache, reprise, journaux, mesures, `sync.json`, validation, ASS, rendu, contrôle qualité.
- Tests unitaires (génération ASS, validation, appariement texte) + test bout-en-bout sur un morceau libre de droits.

**Phase 2 — Correction confortable**
- `karaoke preview --from 1:20 --to 1:40` pour revoir un passage.
- Import/export LRC enrichi (compatible ELYSY) ; éditeur web local si besoin.

**Phase 3 — Optionnel** : fond personnalisé, thèmes, Remotion, lots de morceaux.

---

## 7. Structure du dépôt proposée

```
KaraokeAI/
  pyproject.toml            # uv, dépendances verrouillées
  config/default.toml       # modèles, langue, style, chemins
  src/karaoke/
    cli.py                  # commandes run / preview / render
    pipeline.py             # enchaînement, cache, reprise, mesures
    schema.py               # format sync.json + validation
    stages/
      probe.py  separate.py  transcribe.py  align.py
      match_lyrics.py  validate.py  ass.py  render.py  qc.py
  tests/
    fixtures/               # audio libre de droits + paroles + référence annotée
  docs/                     # cette étude, décisions (ADR)
  work/                     # ignoré par git : fichiers intermédiaires
  models/                   # ignoré par git (ou cache sur F:)
```

Fichiers de test : acapellas et pistes sous Creative Commons (ccMixter par exemple), dont on peut annoter la référence ; jamais de musique téléchargée sans autorisation.

---

## 8. Critères de réussite mesurables

| Critère | Seuil MVP |
|---|---|
| Alignement : mots dont le début est à ±150 ms de la référence annotée | ≥ 85 % sur l'extrait de rap, ≥ 95 % sur un chant lent |
| Mots signalés faible confiance | tous listés dans le rapport QC |
| Voix principale résiduelle dans l'instru | inaudible au casque sur les couplets (écoute humaine notée /5 ≥ 4) |
| Temps total, morceau de 4 min, à froid | ≤ 10 min |
| Relance après changement de style seul | rendu seul relancé, ≤ 2 min |
| Reprise après interruption | aucune étape terminée recalculée |
| Vidéo | 1920×1080, durée = audio ±0,1 s, décalage A/V < 40 ms |
| Coûts | 0 € ; aucun appel réseau à l'exécution hors premier téléchargement des modèles |
| Publication | aucune automatique ; liste de contrôle droits signée par l'utilisateur |
