# Backlog après l'alpha v0.1.0-alpha.1

Anomalies et réserves R01 à R10 relevées par l'audit indépendant du 14/12/2026. Aucune n'est classée critique ou haute pour la publication du seul code source. Une offre commerciale, une garantie réseau stricte ou une distribution binaire demanderaient un nouvel examen.

Aucune n'est corrigée dans cette alpha ; les contournements sont ceux de [LIMITATIONS.md](LIMITATIONS.md).

| ID | Gravité | Anomalie | Contournement dans l'alpha | Piste de correction |
|---|---|---|---|---|
| R01 | moyenne | Le garde hors ligne ne couvre pas `gethostbyname`, l'UDP sans connexion, un proxy local, les bibliothèques natives ni les sous-processus. | Limite annoncée ; isolation système si besoin. | Étendre le garde aux appels Python manquants et ignorer les proxys locaux ; documenter une règle de pare-feu. Ne pas promettre « zéro trafic » sans isolation système. |
| R02 | moyenne | Empreinte mémorisée réutilisée si un poids change en gardant sa taille et sa date ; le registre d'empreintes est cru sur parole. | Modèles et registre considérés de confiance. | Option de recalcul complet dans `karaoke verifier` ; comparer aux sommes publiées sans passer par le mémo. |
| R03 | moyenne | Avec `[chemins].modeles` différent selon la chanson, le mémo des ressources et l'aligneur en mémoire ignorent le dossier. | Un seul dossier de modèles par lot. | Ajouter le dossier aux clés, ou refuser la surcharge par chanson ; test avec deux dossiers. |
| R04 | moyenne | Un snapshot Hugging Face incomplet (par exemple `config.json` seul) est déclaré présent. | L'erreur apparaît au chargement ; relancer `karaoke modeles`. | Contrôler les fichiers de poids et de tokenizer attendus. |
| R05 | moyenne | Baisser `segment_size` ne change pas la dimension réellement utilisée (`override_model_segment_size = False`). | Ne pas compter sur ce réglage pour la mémoire GPU. | Décider entre activer l'override (avec mesures) et retirer le réglage. |
| R06 | moyenne | Aucune installation complète sur machine vierge ; Linux construit `diffq` depuis les sources ; version du backend de build non fixée. | Alpha Windows expérimentale, sans promesse d'installation reproductible. | Essai sur machine vierge (Windows puis Linux) ; fixer la version de hatchling. |
| R07 | faible | La wheel seule n'embarque pas `config/default.toml` ; sa construction n'a pas été reproduite par l'audit. | Parcours « clone + `uv sync` » uniquement. | Embarquer la configuration dans le paquet. |
| R08 | moyenne (performance) | Durées de séparation très variables (environ 200 à 1 440 s par morceau dans les journaux), cause non établie. | Aucune promesse de durée. | Profilage : température du GPU, concurrence d'autres applications, réglages. |
| R09 | faible (audiovisuel) | Qualité non jugée à l'écoute ; forte part de voix classée en chœurs (76 % et 100 %) sur deux morceaux de test. | Écoute par l'utilisateur ; `forcer_choeurs` ou `choeurs = false`. | Campagne d'écoute et mesure de l'alignement sur de vraies chansons. |
| R10 | faible | En mode connecté, ressources relevées avant téléchargement ; liste auxiliaire d'audio-separator, versions des outils et polices hors des clés de cache ; pas de protection contre deux lots sur le même dossier de travail. | Recalcul possible au lancement suivant ; un seul lot à la fois. | Relever les ressources après téléchargement ; compléter les clés ; verrou sur le dossier de travail. |
