# Dossier pour audit indépendant (Codex)

**Projet** : KaraokeStaar v0.1 — auteur Duy DANG. Générateur local de vidéos karaoké.
**État** : commits locaux uniquement, **aucun push**. Le dépôt distant `Asiatikunik/KaraokeStaar` est privé et vide.
**Demande** : audit indépendant avant le premier push. Le dépôt ne doit rien laisser fuiter, le code doit être correct et robuste, et la documentation honnête.

## 1. Périmètre

| Élément | Emplacement |
|---|---|
| Orchestrateur, cache, étapes | `src/karaokestaar/pipeline.py` |
| Alignement forcé CTC (Viterbi maison), garde-fous Whisper | `src/karaokestaar/alignement.py` |
| Sous-titres ASS, mise en page, décompte | `src/karaokestaar/ass.py` |
| Rendu FFmpeg, contrôle qualité | `src/karaokestaar/rendu.py` |
| Mixage, assistance vocale | `src/karaokestaar/mixage.py` |
| Transposition, analyse tonalité / tessiture | `src/karaokestaar/musique.py` |
| Montages multilingues | `src/karaokestaar/montage.py` |
| Format pivot et validation | `src/karaokestaar/sync.py` |
| Configuration et environnement (hors ligne, télémétrie) | `src/karaokestaar/config.py`, `config/default.toml` |
| CLI | `src/karaokestaar/cli.py` |
| Tests unitaires (22) | `tests/test_unitaires.py` |

## 2. Points à contrôler en priorité

1. **Fuites dans le dépôt** :
   - aucun audio, paroles (`.txt`), vidéo, `sync.json`, poids de modèle, `config/local.toml`, journal ;
   - aucun chemin personnel, secret, ni mention de projets privés.
   Commandes : `git ls-files` ; recherche de `F:/`, `Users`, `token`, `@gmail`.
2. **Garantie hors ligne** : `preparer_environnement` (`HF_HUB_OFFLINE`, `PYANNOTE_METRICS_ENABLED=false`). Seule `karaoke modeles` doit accéder au réseau. À vérifier : aucune autre bibliothèque n'appelle le réseau pendant `run`.
3. **Cache et reprise** :
   - chaque clé (`cle(...)`) doit contenir toutes les entrées qui influencent le résultat ;
   - les écritures doivent être atomiques (fichier ou dossier `.tmp` renommé) ;
   - risque d'utiliser un résultat périmé.
4. **Viterbi CTC** (`viterbi_ctc`) : exactitude des transitions (saut du blanc seulement entre jetons différents), cas limites (audio plus court que les jetons), mémoire (trames × états en int8).
5. **Appels FFmpeg** : construction des arguments (liste, sans shell), échappement du filtre `subtitles`, chemins contenant crochets, espaces ou accents.
6. **Garde-fous qualité** :
   - détection d'absence de voix (seuil -35 dB, 3 %) ;
   - filtre des hallucinations ;
   - garde-fou des chœurs (plus de 50 %).
   Les seuils sont-ils raisonnables ? Y a-t-il des faux positifs plausibles ?
7. **Isolation des erreurs** : une exception dans une étape ne doit jamais bloquer les autres chansons, ni laisser la mémoire GPU occupée.

## 3. Comment vérifier

```powershell
uv sync
.venv\Scripts\python -m pytest -q          # 22 tests, sans GPU ni modèle
.venv\Scripts\karaoke verifier             # installation
.venv\Scripts\karaoke run <dossier de test> # intégration (GPU + modèles requis)
```

Les tests d'intégration manuels déjà réalisés (lot avec fichier invalide, coupure brutale puis reprise, corrections sans recalcul, transposition mesurée, montage EN-VI) sont décrits dans `docs/DECISIONS-ET-MESURES.md`.

## 4. Limites et risques connus (déclarés)

- Pas encore testé sur du rap rapide réel : la campagne en cours le fera (`docs/CAMPAGNE-PLAYLIST-1.md`).
- Testé seulement sous Windows avec un GPU NVIDIA. La résolution Linux aboutit, mais l'installation n'y a pas été essayée.
- Licences des modèles : alignement français et vietnamien en CC BY-NC 4.0, modèles de séparation sans licence déclarée. Sans conséquence pour l'usage personnel, bloquant pour tout usage commercial (`docs/TIERS-ET-DROITS.md`).
- Pas de licence de code choisie : à décider avant publication. Proposition : MIT.
- Estimation des syllabes approximative (hiatus français).
- La qualité perçue (séparation, transposition) n'a pas été évaluée par une écoute humaine.

## 5. Hors périmètre de l'audit

Données de l'utilisateur, modèles téléchargés, outils binaires (FFmpeg, uv) : tous hors dépôt.
