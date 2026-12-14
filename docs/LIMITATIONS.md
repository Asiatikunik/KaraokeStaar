# Limites connues de l'alpha v0.1.0-alpha.1

*English summary: see [Alpha limitations](../README.md#alpha-limitations) in the README.*

## Ce que cette alpha distribue

Cette alpha publie **uniquement le code original, sous licence MIT**. Les modèles, les données musicales, les dépendances et les outils binaires ne sont pas redistribués.

La pile complète installée par `uv sync` comprend du code et des modèles **non commerciaux**, et les poids de séparation **n'ont pas de licence déclarée**. Aucun usage commercial de la pile complète n'est validé. Détails : [TIERS-ET-DROITS.md](TIERS-ET-DROITS.md).

## Ce qui a été validé, et ce qui ne l'a pas été

Un audit indépendant du code du candidat `ca6f148` (14/12/2026) a constaté : 50 tests réussis, aucun ignoré ; sondes de cache et de chargement rejouées ; cinq vidéos existantes intégralement décodées. Les changements faits ensuite pour cette alpha portent sur la documentation, les commentaires et le numéro de version.

**Non validés** :
- l'installation complète sur une machine vierge ;
- Linux (les dépendances se résolvent, rien n'a été exécuté) ;
- un traitement complet depuis zéro sur ce code ;
- la qualité musicale à l'écoute (séparation, mixage, transposition, synchronisation).

## Limites connues

### Mode hors ligne

Le garde hors ligne bloque certains appels réseau faits par Python, mais **pas tous les moyens de communiquer** : autres fonctions DNS (`gethostbyname`), UDP sans connexion, proxy à l'écoute sur la machine, bibliothèques natives et sous-processus échappent à sa portée. Ce n'est pas un pare-feu. Pour un silence réseau strict, employer une isolation au niveau du système, couvrant le processus et ses enfants.

### Modèles

- Les empreintes des poids sont mémorisées selon la taille et la date de modification, et le registre d'empreintes est considéré de confiance. Elles ne constituent pas un contrôle d'intégrité résistant à une altération locale.
- Le diagnostic (`karaoke verifier`, contrôle avant lot) peut accepter un cache Hugging Face incomplet. Un modèle « présent » n'est pas la preuve qu'il se charge.
- Employer **un seul dossier de modèles pour tout le lot**. Ne pas redéfinir `[chemins].modeles` dans le `.toml` d'une chanson : ce cas n'est pas fiable.

### Mémoire GPU

Diminuer `segment_size` **ne garantit pas** une réduction de la mémoire utilisée : la bibliothèque de séparation peut garder la dimension définie par le modèle.

### Durées

Les durées de traitement varient fortement d'un passage à l'autre. Les mesures publiées sont des observations de l'auteur sur une seule machine, **sans engagement de délai**. Un passage qui réutilise le cache ne mesure pas un traitement complet.

### Installation

Seul le parcours « clone du dépôt puis `uv sync` » est pris en charge. Une wheel installée seule ne trouve pas la configuration livrée avec les sources.

### Fichiers et cache

- Le cache fait confiance au dossier de travail : **ne pas lancer deux lots en même temps** sur le même dossier de travail. Les écritures sont atomiques, mais pas synchronisées sur le disque : une coupure de courant n'est pas couverte.
- Les fichiers de configuration (`.toml`) sont considérés de confiance : ils choisissent des chemins et le programme FFmpeg lancé. Ne pas utiliser un `.toml` de provenance inconnue.
- Deux fichiers audio de même nom (`chanson.mp3` et `chanson.wav`) sont refusés tous les deux : en renommer un.
- Changer les polices installées sur le système ne provoque pas de nouveau rendu.

### Résultat

Les vidéos produites sont techniquement lisibles. Leur qualité à l'écoute, les horaires des paroles et la facilité à chanter sont à juger par l'utilisateur.

La liste des anomalies à traiter est dans [BACKLOG-ALPHA.md](BACKLOG-ALPHA.md).
