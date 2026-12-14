# Décisions techniques et mesures (13/12/2026)

Machine : RTX 2070 8 Go, i7-10700K, 32 Go de RAM. Les mesures portent sur des morceaux de test sous licence libre de Wikimedia Commons : *Lost in a Dream* (Eternity Arcade, CC BY 4.0), *I Will Remember* (Syntharia, CC BY 3.0), *Sur le bord* (Maydoo) et *Wesh tone* (Realaze), ces deux derniers sous licence Art Libre. Ces fichiers ne sont pas dans le dépôt.

## Chaîne de traitement

```
audio ─► préparation (FLAC 44,1 kHz) ─► séparation passe 1 (BS-RoFormer) ─► instrumentale + voix
                                         séparation passe 2 (Mel-RoFormer karaoké, sur la voix) ─► voix principale + chœurs
voix ─► [paroles .txt ? alignement forcé CTC global : Whisper ─► filtre anti-hallucinations ─► alignement WhisperX]
     ─► sync.json (corrigeable) ─► montages multilingues éventuels
mélange (volumes, assistance vocale) ─► transposition éventuelle (Rubber Band) ─► ASS + FFmpeg/libass + NVENC ─► MP4 + contrôle
```

## Mécanismes IA, expliqués simplement

- **Séparation (RoFormer)** : le réseau reçoit le spectrogramme, c'est-à-dire la carte temps × fréquences du son. Il prédit pour chaque case la part qui appartient à la voix (un « masque »). Les couches Transformer utilisées regardent à la fois le temps et les bandes de fréquences, d'où leur avance sur Demucs.
- **Deuxième passe karaoké** : un modèle entraîné à isoler la voix principale du reste. On l'applique à la piste voix déjà isolée, et ce « reste » correspond alors aux chœurs.
- **Whisper** : un modèle qui écoute 30 s d'audio et écrit le texte, mot après mot, comme un traducteur audio vers texte. Il a appris sur des vidéos sous-titrées, d'où ses hallucinations du type « Sous-titrage FR » face au silence.
- **wav2vec2 + CTC** : un modèle qui donne, toutes les 20 ms, la probabilité de chaque lettre. Quand on connaît le texte, l'algorithme de Viterbi trouve le placement des lettres le plus probable dans l'ordre. Le modèle localise, il ne devine pas : c'est pour cela que fournir les paroles fiabilise le rap.
- **Hors IA** : la transposition (Rubber Band), l'analyse de la tonalité (profils de Krumhansl), la hauteur de la voix (YIN), le mixage et le rendu sont des traitements déterministes, donc reproductibles et rapides.

## Décisions et compromis

| Décision | Pourquoi | Compromis |
|---|---|---|
| Ordre « par étape » sur tout le lot | chaque modèle est chargé une seule fois et un seul occupe la VRAM | la première vidéo arrive à la fin du lot |
| Cache par clé (empreinte + paramètres) | rien n'est recalculé sans raison ; reprise automatique | fichiers intermédiaires dans le dossier de travail (environ 100 Mo par chanson) |
| Alignement global maison (Viterbi numpy) | une erreur de découpage de Whisper ne déplace pas les paroles fournies | les paroles doivent être celles réellement chantées |
| Alignement sur la voix **complète** | mesuré : la « voix principale » karaoké peut être amputée (76 % rangés en chœurs sur un morceau), ce qui décalait l'alignement de 4,6 s | des ad-libs très présents peuvent gêner, à surveiller sur le rap |
| Garde-fou des chœurs (plus de 50 % de la voix) | ne jamais laisser la voix du chanteur dans un karaoké par erreur | chœurs coupés par prudence ; `forcer_choeurs` après écoute |
| Demi-précision (fp16) pour la séparation | 2,2 fois plus rapide (32,6 s au lieu de 73,1 s par minute de son) | écart mesuré de 76 dB, inaudible |
| ASS + FFmpeg plutôt que Remotion | léger, natif pour le karaoké (`\kf`), NVENC | animations plus limitées |
| Rubber Band R2 via FFmpeg | aucune dépendance de plus ; tempo et durée conservés | R3, de meilleure qualité, reste disponible si besoin |
| Montage multilingue par lignes | simple et fiable pour une adaptation qui suit la même mélodie | répartition approximative par syllabes, à corriger au besoin |

## Mesures

Observations de l'auteur sur une seule machine, **sans engagement de durée**. Des passages ultérieurs ont été nettement plus lents (séparation d'environ 200 à 1 440 s par morceau), sans cause établie.

| Mesure | Résultat |
|---|---|
| Séparation passe 1 (fp16) | environ 0,6 à 0,75 × la durée du morceau (bridage thermique du GPU à 80 °C observé) |
| Séparation passe 2 (chœurs) | environ 0,5 à 0,65 × la durée |
| Transcription Whisper large-v3 | 17 à 70 s par morceau |
| Alignement | 2 à 15 s |
| Rendu 1080p NVENC | environ 25 à 35 s par vidéo de 3 à 4 min |
| Chanson de 3 min 30 (deux passes, transcription, rendu) | environ 5 à 6 min observées le 13/12, non garanties |
| Changement de volume, correction des horaires ou d'un réglage | rendu seul, environ 30 s |
| Aperçu (2 tonalités × 20 s) | 18 s |
| Pic de mémoire GPU (tout le système, dont environ 2 Go pour Windows et les applications) | 5,3 à 8,1 Go ; Whisper est le plus gourmand |
| Transposition | décalage mesuré exactement -2 demi-tons pour -2 demandés ; durée identique à la milliseconde |
| Accord alignement / WhisperX standard (mots communs) | écart médian 21 ms |

## Tests réalisés

| Test | Résultat |
|---|---|
| Chanson seule (paroles fournies) | réussi |
| Lot de 5 fichiers avec un fichier invalide au milieu | l'invalide échoue proprement, les autres continuent |
| Coupure brutale en pleine séparation (arbre de processus tué), puis relance | aucune étape terminée refaite, aucun fichier partiel réutilisé |
| Correction du texte | seuls l'alignement (14 s) et le rendu sont refaits |
| Correction manuelle des horaires (`decalage`) + changement de volume | rendu seul |
| Morceaux instrumentaux | hallucinations de Whisper filtrées, échec explicite « aucune voix détectée » |
| Montage EN-VI | diacritiques vietnamiens affichés correctement |
| Tests unitaires (Viterbi, ASS, montages, mixage, versions, validation) | 22, tous réussis |

**Non vérifié** :
- rap français rapide, faute de morceau libre de droits avec paroles ;
- qualité perçue de la séparation et de la transposition, qui demande une écoute humaine.

## Durcissement avant publication (13/12/2026)

Corrections faites après l'audit indépendant du candidat `7b14cd7` ; chaque point a un test dans `tests/test_durcissement.py`.

| Point | Changement |
|---|---|
| Hors ligne | Inventaire des modèles requis avant tout calcul (étape « ressources ») ; pendant le lot, les résolutions DNS (`getaddrinfo`) et les connexions non locales (`connect`) faites depuis Python sont refusées (`AccesReseauRefuse`) ; limites listées dans le README. audio-separator ne peut plus retélécharger sa liste de modèles ni un poids dont la somme diffère. |
| Caches | Clés complétées : contenu de la source pour la transposition ; mélange effectif (garde-fou des chœurs, seuil, volumes) et contenu de l'image de fond pour le rendu ; empreinte SHA-256 des poids de séparation, révision des modèles Whisper et d'alignement, `compute_type` et `batch_size` de la transcription ; version de la préparation propagée aux étapes en aval ; part des chœurs arrondie avant usage, pour que la clé soit la même au calcul et à la relecture. Les caches créés par la v0.1 initiale sont donc recalculés une fois. |
| Modèles en mémoire | Séparateur indexé par modèle, `segment_size`, précision et dossier ; aligneur par langue et modèle demandé. Libération garantie (`finally`) même après interruption. |
| Entrées | Deux fichiers audio de même nom sont refusés ; les horaires d'un sync.json doivent être des nombres finis, dans les bornes de l'audio. |
| Diagnostic | `karaoke verifier` contrôle chaque modèle requis et la somme publiée des poids de séparation. |

Statut des mesures de ce document : relevés de l'auteur sur sa machine, sans journaux bruts joints ; l'audit indépendant ne les a pas reproduits dans leur protocole d'origine.
