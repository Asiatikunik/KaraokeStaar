# Composants tiers, modèles et contenus : ce qui peut être publié

Ce document accompagne la publication du **code source** sous licence MIT. Pour chaque point :
**[V]** = vérifié (métadonnées du paquet installé ou page de la source, le 13/12/2026) ; **[H]** = hypothèse à confirmer.

**En bref.** La licence MIT (fichier `LICENSE`) couvre uniquement le code original de ce dépôt. Elle ne s'étend ni aux dépendances, ni aux outils, ni aux poids des modèles, qui gardent leurs propres conditions. **La pile complète installée par `uv sync` n'est pas MIT et n'est pas utilisable commercialement en l'état** (voir sections 2 et 4). Ce document n'est pas un avis juridique.

## 1. Séparation stricte en trois zones

| Zone | Emplacement | Publiable ? |
|---|---|---|
| **Code source** du projet | dépôt Git (src, tests, config/default.toml, docs) | Oui, sous licence MIT (Duy DANG) |
| **Modèles IA tiers** (poids) | dossier `modeles` configuré (hors dépôt) | **Non** : chaque utilisateur les télécharge lui-même (`karaoke modeles`) |
| **Contenus musicaux** (audio, paroles, vidéos, sync.json) | dossiers `entree`, `sortie`, `travail` (hors dépôt) | **Jamais** sans autorisation des ayants droit |
| Outils binaires (FFmpeg, uv, Python) | installés à part (hors dépôt) | Non : on documente leur installation, on ne les redistribue pas |

Le dépôt de code ne contient aucun fichier audio, modèle ou vidéo. Le `.gitignore` les exclut en double sécurité. Les fichiers de test sous licence libre restent hors du dépôt ; leurs sources sont listées dans `docs/DECISIONS-ET-MESURES.md`.

## 2. Bibliothèques Python [V]

| Composant | Licence |
|---|---|
| WhisperX | BSD-2-Clause |
| audio-separator | MIT |
| faster-whisper, CTranslate2 | MIT |
| pyannote-audio | MIT |
| PyTorch, torchaudio, soundfile, nvidia-ml-py | BSD |
| librosa | ISC |
| transformers | Apache 2.0 |
| **diffq-fixed 0.2.4** (Windows), dépendance d'audio-separator | **CC BY-NC 4.0, non commercial** [V : métadonnées du paquet installé] |
| **diffq 0.2.4** (Linux), dépendance d'audio-separator | **CC BY-NC 4.0, non commercial** [V par l'audit indépendant du 13/12 sur la licence amont facebookresearch/diffq ; non installé sur la machine de développement] |

Ce tableau liste les dépendances principales, pas les 136 paquets du verrou `uv.lock`. Le projet utilise ces bibliothèques comme dépendances et ne les recopie ni ne les redistribue.

- Publier **le code original** sous MIT est compatible avec ces dépendances : le dépôt ne contient aucun de leurs fichiers.
- **DiffQ est du code, pas seulement des poids** : toute installation de KaraokeStaar (via audio-separator) inclut un composant sous licence non commerciale. Un usage commercial de la pile complète exigerait de remplacer cette dépendance ou d'obtenir une autre licence. Ce remplacement n'est pas prévu dans la v0.1.

## 3. Outils externes

- **FFmpeg** (build BtbN « gpl ») : GPL, car il inclut x264 et Rubber Band. [V : nom du build] Le projet l'appelle comme programme externe et ne le redistribue pas, ce qui ne contamine pas la licence du code [H : lecture usuelle de la GPL, à confirmer si le projet devait un jour embarquer FFmpeg].
- **Rubber Band** : GPL, ou licence commerciale payante pour un produit fermé [H : modèle de licence annoncé par Breakfast Quay]. Point à revoir avant toute offre commerciale.

## 4. Poids des modèles (vérifié le 13/12/2026 sur les métadonnées publiques)

| Modèle | Usage | Licence | Source de la vérification |
|---|---|---|---|
| Whisper large-v3 (OpenAI) | transcription | Apache-2.0 [V] | carte Hugging Face openai/whisper-large-v3 |
| faster-whisper-large-v3 (conversion Systran) | transcription | MIT [V] | carte Hugging Face Systran/faster-whisper-large-v3 |
| wav2vec2 VoxPopuli FR (torchaudio) | alignement français | **CC BY-NC 4.0, non commercial** [V] | docstring torchaudio `VOXPOPULI_ASR_BASE_10K_FR` |
| wav2vec2 base 960h (torchaudio) | alignement anglais | MIT [V] | docstring torchaudio `WAV2VEC2_ASR_BASE_960H` |
| wav2vec2-base-vi-vlsp2020 | alignement vietnamien | **CC BY-NC 4.0, non commercial** [V] | carte Hugging Face nguyenvulebinh/wav2vec2-base-vi-vlsp2020 |
| pyannote segmentation (fournie avec WhisperX) | détection de voix | MIT [V] | carte Hugging Face pyannote/segmentation |
| BS-RoFormer viperx ep_317 | séparation voix / instrumentale | **aucune licence déclarée** [V] | dépôt GitHub TRvlvr/model_repo (licence nulle) |
| Mel-RoFormer karaoké gabox | voix principale / chœurs | **aucune licence déclarée** [V] | carte Hugging Face GaboxR67/MelBandRoformers |

Conséquences :
- **Code open source** : possible. Le dépôt ne contient aucun poids de modèle ; chaque utilisateur les télécharge lui-même (`karaoke modeles`) depuis leurs sources.
- **Poids sans licence déclarée** (modèles de séparation) : l'absence de licence ne permet de présumer **aucun** droit d'utilisation, y compris pour un usage personnel ; elle ne prouve pas non plus qu'il n'existe aucune autorisation ailleurs. Télécharger soi-même un modèle n'établit pas à lui seul un droit de l'utiliser. Chaque utilisateur doit apprécier ce point. [H : statut juridique exact à confirmer]
- **Usage non commercial** des modèles CC BY-NC (alignement français et vietnamien) : permis selon leurs conditions, avec attribution.
- **Usage commercial** : bloqué en l'état, pour trois raisons cumulées : DiffQ (code, CC BY-NC), modèles d'alignement français et vietnamien (CC BY-NC), modèles de séparation sans licence. Il faudrait les remplacer ou obtenir des autorisations.

## 5. Contenus musicaux

- Une chanson du commerce, ses paroles, l'instrumentale extraite et la vidéo karaoké sont des œuvres protégées, ou des œuvres dérivées d'œuvres protégées.
- Usage privé : relève du droit applicable dans le pays de l'utilisateur (exception de copie privée, source licite…) ; KaraokeStaar n'en juge pas.
- Publication (YouTube, site, partage public) : il faut l'accord de l'éditeur pour les paroles (SACEM pour le répertoire géré) et du producteur pour l'enregistrement. Les adaptations, par exemple une version vietnamienne, ont leurs propres ayants droit.
- L'outil ne publie jamais rien automatiquement.

## 6. Avant une publication open source (liste de contrôle)

1. ~~Choisir la licence du code~~ : MIT, décidé le 13/12/2026.
2. ~~Ajouter le fichier LICENSE, signé Duy DANG~~ : fait ; `pyproject.toml` déclare `license = "MIT"`.
3. ~~Remplacer les chemins personnels~~ : fait. `config/default.toml` est neutre, et les chemins de la machine sont dans `config/local.toml`, non versionné.
4. ~~Passer un scanner de secrets et vérifier qu'aucun audio, modèle ou paroles n'est suivi par git~~ : fait avec Gitleaks 8.30.1 sur tout l'historique le 14/12/2026, aucune détection.
5. Relire ce document et lever les [H] utiles.
