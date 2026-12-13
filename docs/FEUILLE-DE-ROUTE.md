# Feuille de route

**Vision.** Créer le meilleur outil de karaoké personnalisé, pour un usage personnel, familial et entre amis. Pas de commercialisation pour l'instant. Une publication open source, signée Duy DANG, est envisageable une fois le produit validé ; une V2 commerciale sera étudiée plus tard.

Les transformations musicales servent des objectifs artistiques et d'adaptation vocale, jamais le contournement de Content ID ou des droits.

## Priorités

| Priorité | Objectif | État |
|---|---|---|
| **P0** | Premier karaoké réellement utilisable | **Moteur fait le 13/12**, reste l'essai sur tes chansons |
| **P1** | Personnalisation audio et expérience de chant | En partie fait (voir ci-dessous) |
| P2 | Éditeur avancé, multilingue, arrangements musicaux | Non commencé, volontairement |
| P3 | Publication open source | Préparée (`TIERS-ET-DROITS.md`), non lancée |
| P4 | Étude d'une éventuelle commercialisation | Plus tard |

## Fait (13/12/2026)
- **P0** :
  - commande unique et traitement par lot ;
  - reprise après interruption et cache par empreinte ;
  - isolation des erreurs ;
  - résumé avec durées et mémoire GPU ;
  - rendu 1080p : remplissage progressif, ligne suivante affichée à l'avance, décompte après les silences, titre ;
  - paroles fournies alignées mot par mot, ou transcription protégée contre les hallucinations de Whisper ;
  - correction du texte ou des horaires sans recalcul de l'audio.
- **P1** :
  - séparation en trois pistes (instrumentale, chœurs, voix principale) avec volumes indépendants et garde-fou si la séparation des chœurs est douteuse ;
  - guide vocal réglable ;
  - assistance vocale (passages manuels ; automatique sur les entrées, fins de phrase et notes longues), avec fondus ;
  - détection indicative de la tonalité et de la tessiture ;
  - presets Tông Nam / Tông Nữ par chanson et transposition de -6 à +6 ;
  - aperçus courts avant le rendu complet.
- **Anticipé sur P2, version minimale** : montages multilingues ligne par ligne (ex. FR + VI) avec synchronisation assistée.

## Points de contrôle humains (Human in the Loop)

| Étape | Comment intervenir aujourd'hui | À venir |
|---|---|---|
| Séparation audio | écouter les pistes dans `travail\` ; volumes `[mixage]` ; garde-fou des chœurs | aperçu audio dédié par piste |
| Paroles | `<chanson>.txt`, avertissements du résumé | — |
| Horaires | `<chanson>.sync.json` + `decalage`, `karaoke apercu` | correction plus confortable (LRC, aperçu d'une ligne) |
| Tonalité | `.analyse.txt` + `karaoke apercu --versions` + presets | — |
| Passages d'assistance | `[assistance] passages` | proposition automatique « aigus / difficiles » à valider |
| Accords, arrangement | — | P2 |
| Validation finale | rapport + vidéos ; jamais de publication automatique | — |

Ces points de contrôle sont facultatifs : un lot tourne sans intervention, et chaque correction ne refait que les étapes concernées. Un mode « pause pour validation », désactivable en batch, pourra être ajouté si le besoin se confirme à l'usage.

## Prochaines étapes

### P0
1. Essai réel sur tes chansons (*Feu rouge*, *Le Géant de papier* / *Lạc Mất Mùa Xuân*). Il faudra mesurer l'alignement sur du rap rapide et écouter la séparation.

### P1, dans cet ordre
2. Assistance vocale avancée : détecter les montées dans les aigus et les passages mélodiquement difficiles, en suivant la hauteur de la voix (F0) et les sauts d'intervalle. Le résultat sera une proposition à valider, pas une décision automatique.
3. Tempo indépendant de la tonalité (Rubber Band le permet déjà). Les horaires des paroles seront mis à l'échelle automatiquement.
4. Mode entraînement : boucle sur un passage, éventuellement ralenti, avec voix guide.
5. Mode duo : couleurs différentes par chanteur, avec un champ `chanteur` par ligne dans `sync.json`.
6. Compte à rebours plus intelligent : durée adaptée au tempo, annonce des entrées difficiles.
7. Rubber Band R3 (« finer ») si l'écoute des transpositions révèle des artefacts.

### P2 (ne pas commencer avant la validation de P0 et P1)
- Détection des accords, avec édition manuelle et export (texte, MIDI). Aucune hypothèse du type « quatre accords » : la détection suivra la chanson réelle. Les progressions courantes comme I-V-vi-IV serviront seulement d'aide à la correction.
- Arrangements et variantes instrumentales (piano, acoustique, ballade).
- **Arrangement Lab** (backlog). Chaîne : import (fichier local, ou yt-dlp sur une source autorisée), séparation, tempo, tonalité et accords, MIDI, accompagnement par instruments virtuels gratuits (FluidSynth + SoundFont sous licence compatible), puis réutilisation des paroles synchronisées.
  - Variantes visées : piano, guitare acoustique, piano + cordes, lo-fi, EDM, personnalisée.
  - Toujours sur des extraits de 30 s avant un rendu complet, avec notation humaine (fidélité, qualité sonore, facilité à chanter, plaisir, originalité). On ne garde que les variantes validées à l'écoute.
  - Les POC piano et guitare (13/12) et yt-dlp tournent dans un labo séparé, hors de ce dépôt. Résultats : les accords et le tempo sont fiables sur l'extrait testé ; le MIDI brut et l'arrangement sont encore mécaniques. Rien ne sera étendu avant la validation à l'écoute.
- Éditeur graphique des paroles, horaires et accords ; gestion avancée du multilingue par section.

### P3 et P4
- Publication open source : voir la liste de contrôle dans `TIERS-ET-DROITS.md`.
- Commercialisation : revoir au préalable les licences des modèles et de Rubber Band.

Étude de la concurrence : voir `CONCURRENCE.md`.
