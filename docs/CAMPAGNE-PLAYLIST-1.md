# Campagne de tests « Playlist 1 »

Objectif : obtenir des karaokés **réellement utilisables** sur de vraies chansons, en privilégiant la qualité et la simplicité. Aucune nouvelle fonctionnalité pendant la campagne : on note les problèmes, on corrige, on re-teste.

Réglage de campagne, dans `config/local.toml` : `[separation] choeurs = false`. On obtient un instrumental pur, sans risque de laisser passer la voix principale, et environ 2 min gagnées par chanson. Pour réactiver les chœurs plus tard, il suffit de supprimer cette ligne.

## La playlist

| # | Chanson | Langue | Points d'attention |
|---|---|---|---|
| 1 | Feu rouge — La Fouine | `fr` (défaut) | rap rapide, ad-libs : c'est LE test de précision de l'alignement |
| 2 | Skyfall — Maître Gims | `fr` (défaut) | à confirmer : s'agit-il bien du titre de Maître Gims, et non de la chanson d'Adele ? |
| 3 | Closer — The Chainsmokers | `en` | choisir la version : l'original avec Halsey (2016) est conseillé ; éviter remix, live et version radio différente |
| 4 | Le Géant de papier / Lạc Mất Mùa Xuân | `fr` + montage `vi` | la référence est l'enregistrement français ; les paroles vietnamiennes sont écrites ligne pour ligne en face |
| 5 | Chansons choisies par un proche | `vi` probable | modèle d'alignement vietnamien déjà téléchargé et prêt |

## Procédure (la plus simple possible)

### 1. Obtenir les fichiers légalement
- Sources possibles : achat en téléchargement (FLAC de préférence, sinon MP3 320 kb/s), ou copie privée de tes propres CD.
- Les fichiers hors ligne de Spotify, Deezer ou YouTube Music sont chiffrés et inutilisables. Les extraire n'est pas légal : ne pas le faire.

### 2. Déposer dans le dossier d'entrée
Nomme chaque fichier `Artiste - Titre.ext`, par exemple `La Fouine - Feu rouge.flac`.

### 3. Ajouter les paroles (fortement conseillé)
Crée un fichier `Artiste - Titre.txt` à côté du fichier audio, en texte brut UTF-8, contenant les paroles **telles qu'elles sont chantées** :
- refrains répétés écrits en entier (pas de « x2 ») ;
- en-têtes comme `[Refrain]` autorisés, ils sont ignorés ;
- ad-libs : supprime les passages entre parenthèses que la voix principale ne chante pas.

Les paroles sont protégées : elles restent dans ton dossier d'entrée et ne sont jamais versionnées (le `.gitignore` exclut les `.txt`).

### 4. Réglages par chanson (uniquement si nécessaire)
- **Closer** : `The Chainsmokers - Closer.toml` contenant `langue = "en"`.
- **Chansons en vietnamien** : `langue = "vi"`.
- **Le Géant de papier** :
  - `….txt` : paroles françaises ;
  - `….vi.txt` : *Lạc Mất Mùa Xuân*, **avec le même nombre de lignes** que le texte français ;
  - `….toml` :
    ```toml
    [montages]
    "FR-VI" = ["vi:9-16"]   # numéros des lignes à chanter en vietnamien (à adapter)
    ```
  Si l'adaptation vietnamienne ne suit pas exactement le découpage français, aligne les lignes à la main avant de lancer.

### 5. Lancer
Double-clique sur `Convertir le dossier entree.cmd` ; la durée varie fortement selon la machine et la chanson.

### 6. Vérifier et corriger
1. Lis le résumé : les échecs et les « à vérifier » y figurent, avec des horaires.
2. Regarde chaque vidéo dans `sortie/<chanson>/`.
3. Corrige :
   - paroles fausses : modifie le `.txt` puis relance (environ 30 s par chanson) ;
   - tout en avance ou en retard : copie le `.sync.json` de `sortie/<chanson>/` dans le dossier d'entrée, change `"decalage"`, puis relance ;
   - quelques mots mal placés : corrige leurs `debut` et `fin` dans ce même `.sync.json`.
4. Note chaque problème dans le tableau ci-dessous.

## Critères d'acceptation (par chanson)

| Critère | Seuil |
|---|---|
| Voix principale audible dans l'instrumental | non, ou à peine (note d'écoute ≥ 4/5) |
| Synchronisation : mots colorés au bon moment | ressenti « juste » sur au moins 90 % des lignes, sans décalage gênant |
| Paroles affichées | exactes, lisibles, aucune ligne coupée de façon gênante |
| Correction nécessaire | moins de 10 min de corrections par chanson |
| Durée totale de traitement | 10 min au plus par chanson |

## Journal des problèmes

| Date | Chanson | Étape | Problème observé | Gravité (bloquant / gênant / mineur) | Correction ou contournement | Statut |
|---|---|---|---|---|---|---|
| | | | | | | |

## Problèmes déjà connus avant la campagne

| Problème | Effet | Contournement |
|---|---|---|
| Rap rapide non testé (aucun morceau libre trouvé) | précision inconnue sur *Feu rouge* | fournir les paroles exactes ; corriger dans `sync.json` |
| Whisper invente du texte sur les passages sans voix | transcription fausse | filtre en place ; fournir les paroles reste la meilleure solution |
| Séparation des chœurs fiable sur certaines chansons seulement | voix principale qui fuit dans les « chœurs » | chœurs désactivés pour la campagne |
| Montage multilingue : répartition des mots par syllabes approximative | mots vietnamiens un peu décalés | correction dans `… [FR-VI].sync.json` |
| GPU qui ralentit en chauffant (80 °C) | traitement parfois nettement plus long | aucun |
