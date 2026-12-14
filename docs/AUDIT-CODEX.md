# Dossier pour audit indépendant (Codex)

**Projet** : KaraokeStaar v0.1, auteur Duy DANG. Générateur local de vidéos karaoké.
**Document historique** : brief de contre-vérification du candidat `ca6f148`, rédigé avant l'alpha. État actuel : [limites connues](LIMITATIONS.md) et [backlog](BACKLOG-ALPHA.md).
**Demande** : contre-vérification. Le premier audit (13/12/2026) a rendu un NO-GO sur `7b14cd7f04df39fb86bd31cad448593c05717b38`. Le candidat contrôlé était `ca6f148`.

## 1. Corrections à contrôler (`git diff 7b14cd7..HEAD`)

| Constat | Correction | Test dans `tests/test_durcissement.py` |
|---|---|---|
| H01 licence | `LICENSE` (MIT), métadonnées `pyproject.toml`, README | `test_h01_*` |
| H02 notices de tiers | `docs/TIERS-ET-DROITS.md` : DiffQ CC BY-NC, poids sans licence, pile complète non MIT | revue de lecture |
| H03 transposition périmée | clé fondée sur l'empreinte du fichier source | `test_h03_*` |
| H04 cache de rendu | paramètres effectifs du mix et contenu du fond dans la clé ; part des chœurs arrondie avant usage | `test_h04_*` |
| H05 hors ligne | garde `socket`, étape « ressources », refus explicite des téléchargements | `test_h05_*` |
| H06 réutilisation des modèles | séparateurs et aligneurs indexés par leurs paramètres de construction | `test_h06_*` |
| M01 collisions de noms | lot refusé avec message | `test_m01_*` |
| M02 identité des caches | poids, préparation, `compute_type`, `batch_size` | `test_m02_*` |
| M03 validation des sync | nombres finis, types, bornes | `test_m03_*` |
| M04 libération des modèles | `try/finally` | `test_m04_*` |
| M05 `karaoke verifier` | contrôle de tous les modèles, `--langues` | `test_m05_*` |

## 2. Points à contrôler en priorité

1. **Fuites dans le dépôt** : aucun audio, paroles, vidéo, `sync.json`, poids, `config/local.toml`, journal, chemin personnel ou secret.
2. **Hors ligne** : la portée exacte est celle décrite dans le README. Toute affirmation plus large ailleurs est un défaut.
3. **Cache** : chaque clé contient toutes les entrées qui influencent le résultat, et reste identique entre le premier calcul et la relecture.
4. **Licences** : la publication porte sur le code original sous MIT, pas sur la pile installée ni sur les poids.

## 3. Comment vérifier

```powershell
uv sync --locked
.venv\Scripts\python -m pytest -q          # 50 tests
.venv\Scripts\karaoke verifier             # installation
.venv\Scripts\karaoke run <dossier de test> # intégration (GPU + modèles requis)
```

Sans `KARAOKE_SEPARATION_PUBLIQUE` (dossier contenant les fichiers publics de séparation) et `KARAOKE_FFMPEG` (dossier de FFmpeg), une partie des tests peut être ignorée : vérifier le nombre de tests ignorés.

## 4. Limites et risques connus (déclarés)

- **Garde hors ligne** : intercepte `socket.getaddrinfo`, `socket.connect` et `connect_ex`. Ne couvre pas `gethostbyname`, l'UDP sans connexion, un proxy local ni les sockets de bibliothèques natives ou de sous-processus. Une garantie stricte demande un pare-feu.
- **Caches** : en mode connecté, un modèle absent au début d'un lot provoque un recalcul au lancement suivant. La mémorisation des empreintes de poids repose sur la taille et la date de modification ; un fichier sans somme publiée est accepté tel quel.
- **Licences** : `diffq-fixed` et `diffq` sont en CC BY-NC, comme les aligneurs français et vietnamien ; les poids de séparation n'ont pas de licence déclarée. Aucun usage commercial de la pile complète.
- **Installation** : parcours prévu = clone du dépôt puis `uv sync`. Une wheel installée seule n'embarque pas `config/default.toml`.
- **Non vérifié** : installation sur une machine vierge, Linux, qualité musicale à l'écoute, rap rapide réel (`docs/CAMPAGNE-PLAYLIST-1.md`).
- Estimation des syllabes approximative (hiatus français).

## 5. Hors périmètre de l'audit

Données de l'utilisateur, modèles téléchargés, outils binaires (FFmpeg, uv) : tous hors dépôt.
