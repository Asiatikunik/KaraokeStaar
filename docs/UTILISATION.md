# KaraokeStaar — Utilisation

Version alpha : lis d'abord les [limites connues](LIMITATIONS.md).

## En bref

`<données>` désigne ton dossier de données, défini dans `config/local.toml` (par défaut `~/KaraokeStaar`).

1. Dépose tes chansons (obtenues légalement) dans `<données>\entree\`.
2. Facultatif mais recommandé : pour chaque chanson, ajoute un fichier `.txt` du **même nom** avec les paroles.
3. Double-clique sur `Convertir le dossier entree.cmd`, ou lance `karaoke run` dans un terminal ouvert dans `le dossier du projet`.
4. Récupère les vidéos dans `<données>\sortie\<chanson>\`.

Exemple de dossier d'entrée :

```
<données>\entree\
  La Fouine - Feu rouge.mp3
  La Fouine - Feu rouge.txt     ← paroles (une ligne affichée = une ligne du fichier)
  La Fouine - Feu rouge.toml    ← réglages propres à la chanson (facultatif)
  Autre chanson.flac            ← sans paroles : transcription automatique
```

## Commandes

Lance-les depuis `le dossier du projet`, avec `karaoke.cmd` ou `.venv\Scripts\karaoke.exe`.

| Commande | Effet |
|---|---|
| `karaoke run` | convertit tout le dossier d'entrée |
| `karaoke run "chemin\chanson.mp3"` | convertit une seule chanson |
| `karaoke run "dossier" --versions "original,-2,+3"` | produit plusieurs tonalités |
| `karaoke apercu "chanson.mp3" --versions "original,-3"` | extraits de 20 s pour choisir une tonalité |
| `karaoke apercu ... --debut 75 --duree 15` | extrait à partir de 1 min 15 s |
| `karaoke modeles` | télécharge les modèles (à faire une fois ; seule commande prévue pour accéder à Internet) |
| `karaoke verifier` | vérifie, sans rien télécharger, FFmpeg, le GPU, les dossiers, la présence de chaque modèle requis (option `--langues fr,vi`) et l'intégrité des poids de séparation ; ne charge aucun modèle |

**Reprise :** si un traitement est interrompu (Ctrl+C, coupure), relance la même commande. Les étapes déjà terminées ne sont pas refaites.

**Erreurs :** une chanson en échec n'arrête pas les autres. Le résumé final, aussi enregistré dans `sortie\rapports\`, indique l'étape et la cause de chaque échec.

## Paroles : conseils

- Écris les paroles **telles qu'elles sont chantées**, refrains répétés compris. N'utilise pas « x2 ».
- Les en-têtes entre crochets ou accolades, comme `[Refrain]`, sont ignorés.
- Une ligne trop longue (plus de 42 caractères) est coupée en deux à l'écran.
- Ad-libs : si un passage entre parenthèses n'est pas chanté par la voix principale, mieux vaut le retirer.

## Corriger un karaoké sans recalculer l'audio

**Corriger le texte :** modifie `entree\<chanson>.txt` puis relance `karaoke run`. Seuls l'alignement (quelques secondes) et le rendu sont refaits ; la séparation reste en cache.

**Corriger des horaires :**
1. Copie `sortie\<chanson>\<chanson>.sync.json` dans `entree\` (même nom).
2. Ouvre-le dans un éditeur de texte. Chaque mot a un `debut` et une `fin` en secondes.
3. Si tout est en avance ou en retard, il suffit de changer `"decalage"` : par exemple `0.2` retarde tout de 0,2 s.
4. Relance `karaoke run`. Ce fichier remplace alors l'alignement automatique, et seul le rendu est refait.

Si le fichier corrigé est incohérent (un mot qui finit avant de commencer, ou qui commence avant le mot précédent), le résumé indique la ligne fautive.

## Transposition (Tông Nam / Tông Nữ)

La transposition change la hauteur de l'instrumentale sans modifier le tempo ni la durée. Les horaires restent donc valables, et aucun modèle IA n'est relancé.

1. Après un premier `run`, ouvre `sortie\<chanson>\<chanson>.analyse.txt`. Il donne une estimation de la tonalité et de la tessiture de la voix originale, avec l'effet de chaque décalage de -6 à +6.
2. Écoute des extraits : `karaoke apercu "entree\<chanson>.mp3" --versions "original,-2,+3,+5"`.
3. Fixe tes presets **pour cette chanson** dans `entree\<chanson>.toml` :

```toml
langue = "fr"
versions = ["original", "Tông Nam", "Tông Nữ"]

[presets]
"Tông Nam" = 0
"Tông Nữ" = 5
```

Il n'existe pas de valeur universelle. Selon la chanson et la voix de chacun, le bon décalage varie, souvent entre -7 et +7 ; l'outil le limite à -6..+6 pour préserver la qualité. Plus le décalage est grand, plus l'instrumentale perd en naturel.

Chaque version produit sa propre vidéo, par exemple `<chanson> [Tông Nữ +5].mp4`, avec un rappel discret de la tonalité en haut à droite.

## Chœurs, volumes et voix guide

La séparation produit trois pistes indépendantes, en cache dans `travail\` :

| Piste | Contenu |
|---|---|
| instrumentale | la musique sans aucune voix |
| chœurs | harmonies, doublages, ad-libs, backing vocals |
| voix principale | la voix lead seule |

Par défaut, la vidéo contient **l'instrumentale et les chœurs**, sans la voix principale. Les volumes se règlent dans `[mixage]`, globalement ou dans `<chanson>.toml`. Changer un volume ne relance aucun modèle IA : seuls le mélange et le rendu sont refaits.

```toml
[mixage]
instrumental = 1.0
choeurs = 0.7          # chœurs un peu plus discrets
voix_principale = 0.0  # 0.15 = voix guide très discrète tout du long
```

**Voix guide sur certains passages.** L'assistance fait revenir doucement la voix d'origine, avec des fondus, pour aider à trouver la note sans chanter à ta place :

```toml
[assistance]
volume = 0.35
passages = ["1:02-1:06", "2:10.5-2:14"]   # choisis à l'oreille
auto = ["entrees"]                         # et/ou "fins_de_phrase", "notes_longues"
```

`auto` s'appuie sur les horaires des paroles. Les montées dans les aigus et les passages mélodiquement difficiles seront détectés dans une étape ultérieure, à partir de l'analyse de la hauteur de la voix.

Garde-fou : si le modèle classe plus de la moitié de la voix en « chœurs », c'est souvent qu'il n'a pas reconnu la voix principale. Les chœurs sont alors coupés automatiquement, et le résumé le signale. Après écoute, `forcer_choeurs = true` dans `[mixage]` les rétablit.

Remarque : si la séparation chœurs / voix principale n'est pas assez propre sur une chanson, mets `choeurs = false` dans `[separation]`. Toutes les voix sont alors retirées.

## Paroles multilingues (ex. français + vietnamien)

Pour chanter une partie dans une autre langue sur la même instrumentale :

1. `<chanson>.txt` contient les paroles **réellement chantées** sur l'enregistrement. Elles sont alignées automatiquement.
2. `<chanson>.vi.txt` contient l'autre version, **ligne pour ligne** en face de la première (même nombre de lignes ; en-têtes `[..]` et lignes vides ignorés). Tu peux ajouter d'autres langues : `.en.txt`, etc.
3. Dans `<chanson>.toml`, déclare un ou plusieurs montages en indiquant les numéros de lignes :

```toml
langue = "fr"

[montages]
"FR-VI" = ["vi:9-16", "vi:25-32"]   # lignes 9 à 16 et 25 à 32 en vietnamien, le reste en français
```

Chaque montage produit sa vidéo, `<chanson> [FR-VI].mp4`, en plus de la version de référence. Pour ne produire que les montages, ajoute `rendre_reference = false`.

Synchronisation : une ligne vietnamienne reprend la fenêtre temporelle de la ligne française correspondante, avec ses mots répartis selon leur nombre de syllabes. Une adaptation chantée suit la même mélodie, donc le résultat est en général proche. On ne peut pas aligner automatiquement le vietnamien sur une voix qui chante en français. Pour affiner, copie `sortie\<chanson>\<chanson> [FR-VI].sync.json` dans `entree\` et corrige les horaires.

## Réglages fréquents

Les valeurs par défaut sont dans `config\default.toml` ; tes réglages personnels vont dans `config\local.toml`. On peut aussi les placer dans `<chanson>.toml` pour une seule chanson.

- Fond : `[style] fond = "#101030"` pour une couleur, ou `fond = "D:/images/fond.jpg"` pour une image.
- Couleurs et police : `couleur_texte`, `couleur_chantee`, `police`, `taille`.
- Langue : `langue = "en"` dans `<chanson>.toml`. Pour une nouvelle langue, lance d'abord `karaoke modeles --langues en`.

## Où sont les fichiers

| Dossier | Contenu |
|---|---|
| `<données>\entree` | tes chansons, paroles et réglages |
| `<données>\sortie\<chanson>` | vidéos MP4, `sync.json` modifiable, analyse, aperçus |
| `<données>\sortie\rapports` | résumés de chaque traitement (texte + JSON) |
| `<données>\travail` | cache intermédiaire (voix, instrumentale…) et `journal.log` ; peut être vidé pour libérer de la place |
| `<données>\modeles` | modèles IA (environ 6 Go) |

## Droits

Les vidéos produites contiennent des œuvres protégées : l'instrumentale et les paroles. Elles sont destinées à un usage privé. Avant toute publication, il faut vérifier les droits : éditeur ou SACEM pour les paroles, label pour l'enregistrement. L'outil ne publie jamais rien.
