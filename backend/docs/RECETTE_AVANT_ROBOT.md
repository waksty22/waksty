# Recette avant robot

Travailler sur une copie du SHA testé, hors production. Ne communiquer que le SHA, le système, le navigateur, les compteurs, les durées, les anomalies et les décisions. Garder les journaux bruts, jetons, badges, transcriptions, voix et images privés. Un essai en échec ou interrompu reste ouvert.

## Commencer par G4

Sur PC, depuis la racine du dépôt, initialiser une seule fois un répertoire privé neuf.

```sh
python backend/scripts/observe_g4_longitudinal.py init ../g4-recette
python backend/scripts/observe_g4_longitudinal.py observe ../g4-recette
python backend/scripts/observe_g4_longitudinal.py progress ../g4-recette
python backend/scripts/observe_g4_longitudinal.py report ../g4-recette
```

Répéter les observations sur au moins six jours distincts couvrant quatorze jours révolus. Distinguer réaction immédiate, tendance et décision. Observer un changement puis la reprise selon la [recette G4](G4_OBSERVATION_LONGITUDINALE.md). Ne jamais antidater les observations. La durée seule ne valide aucune adaptation.

## Installation et reprise sur la machine cible, I6

Créer un environnement virtuel Python 3.11 neuf, l’activer et exécuter les commandes suivantes sans identifiants. Le fichier de recette couvre le parcours local SQLite.

```sh
python -m pip install -r backend/requirements-recipe.txt
python -m pip check
python backend/scripts/verify_local_portability.py
```

Attendre trois processus réussis, quatre messages sur la copie source et deux sur la restauration indépendante. Vérifier la réouverture après redémarrage du PC. Refaire la recette sur la version finale après les autres validations. En cas d’échec, conserver le SHA précédent et l’environnement qui fonctionne. Ne restaurer aucune base personnelle.

## E2 avec deux personnes volontaires

Dans un terminal privé, exécuter `python backend/scripts/observe_e2.py init ../e2-recette` une seule fois. Remplacer ensuite `init` dans la commande par chaque action. Le badge représente une présentation volontaire sous pseudonyme. Ce protocole ne valide aucune reconnaissance faciale.

1. Refuser `enroll` puis vérifier l’absence de création. Avec accord du participant et du superviseur, recommencer avec un pseudonyme fictif. Garder le badge hors des journaux.
2. Essayer `identify` sans accord puis avec un badge inconnu. Attendre une abstention. Présenter le bon badge avec double accord et confirmer la proposition.
3. Utiliser `correct` puis `identify` dans un nouveau processus. Vérifier le pseudonyme corrigé. Dans un second répertoire de recette indépendant, le même badge doit rester inconnu.
4. Le participant peut lancer `revoke` à tout moment. Relancer `identify` après redémarrage. Vérifier l’abstention. Consigner uniquement les nombres de propositions correctes, erreurs et refus.

## Android, ordinateur et accessibilité, I1 et I2

Sur PC, lancer `python backend/scripts/verify_chat_accessibility.py --manual`. Ouvrir l’adresse locale affichée et saisir un jeton fictif. Tester au clavier et avec le lecteur d’écran habituel. Ouvrir Chat, saisir deux lignes, envoyer, vérifier l’annonce de l’erreur simulée, le focus et le brouillon, puis renvoyer. Vérifier l’unique réponse et le retour du focus. Arrêter le serveur local après l’exercice.

Sur Android et PC réels, ouvrir la même version dans un environnement de recette isolé accessible en HTTPS. Contrôler navigation, lecteur d’écran, zoom, rotation et retour après mise en veille. Tester le refus puis l’autorisation des périphériques avec accord, la synchronisation caméra et micro, puis leur arrêt effectif. Utiliser un décor synthétique. Le serveur local d’accessibilité interdit les capteurs et ne couvre pas ce second parcours.

## Essai vocal unique pour D2, D6, D7 et les critères vocaux associés

Avant toute session réelle, vérifier la version déployée et fixer un plafond de coût et de durée. Interrompre dès que l’un des deux est atteint. Aucun appel Gemini automatisé. Utiliser le même modèle, le même appareil, la même connexion et les mêmes entrées pour les deux versions. La [référence historique](LIVE_BASELINE_20261217.md) ne comporte pas de SHA de déploiement vérifié.

- Démarrer à froid, répéter des phrases de durée comparable, garder les refus lexicaux séparés. En mode Live, ouvrir **Délais de réponse sur cet appareil**. Noter le nombre de tours mesurables, p50, p95 et les tours sans mesure. Les durées partent de la dernière trame vocale détectée et s’arrêtent à la programmation Web Audio. Mesurer séparément le délai audible à l’écoute. Les cibles sont une préparation cognitive sous 1 s et un premier son sous 2 s après la fin de parole.
- Continuer pendant la durée convenue. Interrompre une réponse, couper puis rétablir le réseau, arrêter et rouvrir Live. Contrôler la reprise du micro, la stabilité de l’interface et l’absence de réponse répétée. Comparer les tours confirmés et le journal. Une transcription partielle ne doit pas enseigner un mot.
- Enseigner un mot fictif, le faire rappeler dans l’autre mode et vérifier sa provenance. Revenir plusieurs jours après pour retrouver un événement précis. Vérifier la pertinence d’une réponse causale et l’abstention quand les preuves manquent.
- Sur la machine qui détient déjà les traces autorisées, isoler une version et une séance puis lancer `python backend/scripts/summarize_live_timing.py < extrait-local.log`. Ne partager que les agrégats. Comparer le premier PCM reçu, la fin fournisseur, la décision incluant les écritures et le premier envoi WebSocket. Un écart PCM négatif indique une réception avant le marqueur de fin. Les phases ont des populations différentes et se recouvrent. Ne pas additionner leurs quantiles. Un tour sans marqueur de fin ne contribue pas aux mesures après ce marqueur.

## Décision de livraison

Pour chaque objectif, conserver le résultat observé, les anomalies et le verdict humain séparément de la CI. Vérifier le SHA déployé, le démarrage, la santé et les minutes de build disponibles avant tout redéploiement. En cas de régression, revenir à la dernière version validée du service sans modifier les données ni les secrets.
