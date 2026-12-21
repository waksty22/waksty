# Chappie — finalisation logicielle avant robot

## Reprise après #666

La prévisualisation Git est en `39f0c588`. La recette décrit les [preuves de perception, de conservation et de reprise](RECETTE_ENFANT.md#lot-de-reprise-après-la-fusion-de-666-en-39f0c588).
Le candidat normal isolé `b23f086f` est distinct de main. Les exécutions, SHA et blocages de publication sont suivis dans [#637](https://github.com/waksty22/waksty/issues/637).
Aucune coche humaine ajoutée. Les totaux historiques de main restent à 42/50 et 74/84 tant que la preuve B3 de #661 reste hors de main.

## Candidat de recette [#666](https://github.com/waksty22/waksty/pull/666)

La [#664](https://github.com/waksty22/waksty/pull/664) est intégrée à la prévisualisation en
`8bed5469`. Le [journal #637](https://github.com/waksty22/waksty/issues/637) rassemble les
essais mobiles et les résultats des contrôles par SHA. Le correctif prolonge `319900d8`.
La [recette détaillée](RECETTE_ENFANT.md) distingue les 22 exercices hors ligne
des résultats humains. Aucun transfert des observations personnelles, des nouveaux
descripteurs ou des validations vers main. Les scores du registre restent inchangés.

## Recette isolée après #663

Les [22 exercices et la matrice de compatibilité](RECETTE_ENFANT.md) de la branche
candidate de [#664](https://github.com/waksty22/waksty/pull/664) restent séparés du registre.
Aucune nouvelle validation humaine ni coche sur Chappie normal. La preuve B3 est incluse ici.
Sur main `be08f43a`, 42/50 et 74/84 restent acquis. L’intégration de #661 porterait
uniquement le second compteur à 75/84. Vérifier la configuration de déploiement avant fusion.

## Reprise du 17 décembre 2026

Le [registre des 50 objectifs](chappie_objectifs.json) est la source des tableaux.
Depuis la racine, lancer `python backend/scripts/chappie_progress.py` après édition,
puis ajouter `--check` pour contrôler la synchronisation.
Un point par objectif accepté. Les écarts comparent les **compteurs** fournis au départ.
La répartition initiale par identifiant était inconnue. Une progression peut donc venir
d’une preuve retrouvée. Les critères de la grille historique sur 84 restent indépendants.
Les nombres mesurent le logiciel testé, sans présumer de la version déployée.

- **auto** indique une preuve automatisée, **simulation** un scénario synthétique ou un fournisseur remplacé.
  Les statuts partiels et en pause ne rapportent aucun point. Les travaux Live ont repris.
  Aucune certification matérielle ne découle des tests synthétiques.
- **validated_commit** désigne l’archive de référence pour les tests associés, même
  lorsqu’ils ne couvrent encore qu’une partie de l’objectif. La PR est la référence
  de l’apport ou du travail connexe. Le statut réel exige une preuve séparée.
### Historique du lot supervisé

- [#617](https://github.com/waksty22/waksty/pull/617) fusionnée sur
  `ba163ac2a6fb1a2ce1aac4b5cb609f0d00e4c23a`. Tête testée `876b32f7` conservée,
  arbre identique `978152e446a9768f56fb0d7a0ab66a2c21e51cdd`.
  [Navigateur](https://github.com/waksty22/waksty/actions/runs/49928491450),
  [qualité](https://github.com/waksty22/waksty/actions/runs/49928491611) et
  [stockage](https://github.com/waksty22/waksty/actions/runs/49928491576) réussis sur la PR.
  Les contrôles [qualité](https://github.com/waksty22/waksty/actions/runs/49928782134)
  et [stockage](https://github.com/waksty22/waksty/actions/runs/49928782176) ont aussi réussi sur main.
- [#618](https://github.com/waksty22/waksty/pull/618) part de cette fusion.
  Archive `470c94f2c68c38f20c79cb8b076e34c381d61eca`, compilation réussie,
  2 223 tests Python, 46 sous-tests et 38 tests JavaScript réussis. Vérifier la tête
  de la PR, son statut et ses contrôles à chaque reprise.
- L’interruption juste avant la relation visuelle laissait le vocabulaire au stade
  « reconnu ». Ce cas a échoué avant correction. Les écritures partagent désormais
  une seule transaction. Une ancienne assertion exigeait un appel explicite à
  `commit`. Le nouveau test vérifie l’annulation réelle et le rejeu, ainsi que
  la compatibilité avec une connexion simulée sans points de sauvegarde.
- E1 couvre des **silhouettes segmentées**. Les routes `POST /api/perception/shapes/teach`
  et `/api/perception/shapes/recognize` prennent un masque `mask` de 4 à 128 lignes
  binaires de même longueur. Exiger un objet déjà reconnu, une preuve et un accord
  explicite. La recherche retourne seulement un candidat. Une preuve visuelle
  altérée, un objet inconnu ou deux contours ambigus ne valident rien.
  Restent à évaluer les scènes naturelles, la segmentation et les angles nouveaux.
- G3 compare deux à dix objectifs actifs avec `POST /api/cognition/priorities`
  et `goal_ids`. Une préférence du domaine `learning_goal` doit correspondre au
  titre exact. En son absence, seule une progression déjà documentée peut départager
  les objectifs. Tout conflit laisse le choix au superviseur. Aucune exécution.
- Chromium et FastAPI locaux, SQLite jetable à 390 et 1 440 pixels. Sélection,
  recommandation, exercice de phrase et effacement sur changement de jeton vérifiés.
  Le premier scénario mobile cherchait le champ de jeton sur une page où il était
  masqué. Le scénario corrigé revient à l’accueil avant de vider le champ.
- Pour poursuivre hors voix, prioriser un corpus lexical indépendant comprenant
  des homonymes, le consentement révocable pour E2 et les essais d’accessibilité.
  Aucune confirmation de déploiement Render. Ne pas déclencher de seconde livraison
  sans vérifier la révision active, les minutes et le retour arrière disponible.

### Historique du premier lot

- Base GitHub `0fd3339ae65ada624fdf2edf36d9854b5df84b2a`, [CI réussie](https://github.com/waksty22/waksty/actions/runs/49924444276).
  #604, #605, #615, #616, #610 et #611 fusionnées. Les PR #601, #606 et #609 ont été
  fermées après comparaison de leur arbre de fusion à celui de main
  `c35bd842a5a981a1c0c8534723c09cf3bc05160f`. Aucune différence.
- [Lot #617](https://github.com/waksty22/waksty/pull/617) sur cette base.
  Les contrôles [quality](https://github.com/waksty22/waksty/actions/runs/49926934689)
  et [storage-tests](https://github.com/waksty22/waksty/actions/runs/49926934728)
  sont verts sur 392112d5. Ils ne valident pas les ajouts ultérieurs.
  Archive `27c2e4db3c7c631f421c8094473f81153ef78494`, compilation réussie,
  2 196 tests Python, 46 sous-tests et 35 tests JS réussis. L’avertissement ZIP
  est produit par le test de rejet d’une entrée dupliquée. Contrôler la tête
  actuelle pour toute nouvelle intervention.
- C4 utilise des relations enseignées ou confirmées et des mots utilisables.
  Les groupes nominaux sont limités à cinq mots, les relations à trois.
  `POST /api/language/sentence` prend un champ `text`, par exemple « Le train bleu passe devant ? ».
  `GET /api/cognition/initiative` renvoie au plus une suggestion, sans exécuter d’action.
- E3 couvre les tonalités stables de 100 à 3 000 Hz. Les routes authentifiées
  `POST /api/perception/tones/teach` et `/api/perception/tones/recognize` prennent
  `sample_rate` et `pcm16_base64` (mono, petit-boutiste, 0,1 à 1 seconde).
  L’enseignement exige aussi `label`, `evidence` et `supervisor_approved` vrai.
  Seule la fréquence est mémorisée avec sa preuve. Un son complexe, inconnu ou
  ambigu ne reçoit aucun nom. La reconnaissance générale de sons reste ouverte.
- I3 sur bd66965d, Chromium local à 390 et 1 440 pixels. Ressources externes bloquées,
  événements de chargement simulés, portrait local réellement décodé, activation et
  désactivation des contrôles vérifiées. Vérification du clavier, du brouillon et
  du démarrage puis de l’arrêt de la caméra synthétique. Aucun essai de matériel réel.
- Sur la base jetable, deux échecs initiaux ont mis en évidence des traces résiduelles et
  une référence incohérente entre comptes. La transaction locale vérifie les propriétaires,
  nettoie les historiques et les traitements en attente, puis accepte un nouvel apprentissage.
  Le chemin Turso reste inchangé. Ne jamais utiliser une remise à zéro de production comme test.
- Les 18 paires de lieux synthétiques comportaient huit fusions indues et trois rapprochements
  manqués avant correction. Les cas de #610 sont évalués séparément. La précision sur
  ces petits jeux ne permet pas de prédire une précision en conditions réelles.
- Versions historiques #595 et #598 en conflit avec le schéma de lecture optimisé sur main.
  Conserver la résolution actuelle. Les ajouts spatiaux et la vérification multimodale
  ont été repris isolément. Ne pas réintégrer les anciennes branches en bloc.
- Render non attesté. Aucun déploiement répertorié dans GitHub Deployments et proxy HTTP 403
  sur la sonde publique. Contrôler dans Render le SHA, les journaux et les minutes restantes,
  conserver le dernier déploiement sain pour le retour arrière. Éviter un déploiement en double.

### Recette isolée après #663

Les [22 exercices et la matrice de compatibilité](RECETTE_ENFANT.md) de la branche
candidate de [#664](https://github.com/waksty22/waksty/pull/664) restent séparés du registre.
Aucune nouvelle validation humaine ni coche sur Chappie normal. La preuve B3 est incluse ici.
Sur main `be08f43a`, 42/50 et 74/84 restent acquis. L’intégration de #661 porterait
uniquement le second compteur à 75/84. Vérifier la configuration de déploiement avant fusion.

## Reprise du 17 décembre 2026 — optimisation et 3D

- [#625](https://github.com/waksty22/waksty/pull/625), fusion `7b60d786` :
  huit régressions reproduites sur SQLite et libSQL natif, correction de la
  réparation des liens et neuvième test de budget SQL. Sur 1 000 tours entièrement
  indexés, environ 5 141 400 → 195 400 instructions VM SQLite, deux SELECT.
- [#626](https://github.com/waksty22/waksty/pull/626), fusion `fc59e1c1` :
  six scénarios ajoutés, trois connexions → une pour la finalisation courte,
  reprise d'une erreur et isolement des propriétaires vérifiés avec les deux
  moteurs locaux. A3 reste partiel : Turso isolé à confirmer.
- [#627](https://github.com/waksty22/waksty/pull/627), archive de recette
  `435e04c8ce70a2dcd47ed96273fbcf681f1b6217`. Chromium 158.0.8127.0,
  WebGL2 SwiftShader : modèle externe chargé (HTTP 302 puis 200),
  aucune demande GLB sur l'accueil, rotation souris 0 → −0,704 rad → 0
  et commandes de rotation réussies. Portrait réellement décodé et commandes
  désactivées à 390 px, ressources externes bloquées. Script optionnel
  `backend/scripts/verify_avatar_browser.py` (Playwright et Chromium requis).
  Python 3.11 : 2 245 tests et 46 sous-tests ; JS : 40 tests.
  I3 est une validation automatisée du navigateur, sans essai de matériel
  physique ni AR. La grille historique reste indépendante.
- Les déploiements Render ne sont pas attestés par ces recettes locales.
  Aucun déploiement manuel déclenché.

### Clôture A3 — recette Turso isolée

- [PR #628](https://github.com/waksty22/waksty/pull/628), archive de recette
  `9baea9050a77fadc7f644eb4f8103063989fd579`.
  [Job isolé réussi](https://github.com/waksty22/waksty/actions/runs/50041629341/job/154264994883)
  et [contrôle qualité réussi](https://github.com/waksty22/waksty/actions/runs/50041629230).
- Recette native locale puis réelle sur la base Turso isolée autorisée, avec
  refus d'une identité inattendue, prévol vide, marqueur de fixture, contrôle
  d'isolement et nettoyage vérifié vide. Aucun accès à la production, aucun
  fournisseur vocal. Seul l'identifiant de la base de production sert à
  refuser une cible égale ; aucun jeton de production disponible dans le job.
- Six sources synthétiques indexées, deux pages de réparation, rejeu à jour en
  deux SELECT sans écriture (470,21 ms observés sur Turso) ; finalisation
  courte en une connexion (1 705,8 ms observés sur Turso), échec de stockage
  injecté puis repris, 85 messages consolidés en deux pages, quatre connexions
  au total et un acquittement, isolation du propriétaire confirmée.
  Les compteurs mesurent les appels adaptateur et connexions, pas les
  allers-retours réseau exacts. Ces mesures uniques ne sont ni un benchmark
  de latence réseau générale ni une garantie de latence en production.
- A3 est accepté automatiquement sur un stockage réel isolé. Ce n'est pas
  une validation humaine simulée : son critère restant exigeait la
  vérification de synchronisation et de consolidation sur cette cible.
  La grille historique reste indépendante.
- Python 3.11 : 2 261 tests et 46 sous-tests verts, dont 16 nouveaux tests de
  garde. Aucun déploiement Render manuel.

### G4 — logiciel de tendance longitudinale et recette humaine préparée

- [PR #629](https://github.com/waksty22/waksty/pull/629), code testé
  `180b2254042235e4833aaa3526d8b029b0e89dc4`. Tendance calculée séparément de
  l'état récent sur 28 jours UTC, un jour = un vote, au moins six jours sur
  quatorze jours révolus ; expiration et désaccord des deux échelles traités.
  Aucun trait permanent ni proposition en cas de divergence. Pas de lecture
  supplémentaire dans les chemins Chat et Gemini Live.
- 18 nouveaux tests synthétiques et de garde ; suite locale Python : 2 279
  tests et 46 sous-tests verts ; navigateur JS : 40 tests verts. Le banc
  hors ligne a été exécuté avec une entrée synthétique et une base jetable.
- [Recette humaine à réaliser](G4_OBSERVATION_LONGITUDINALE.md) avec le moteur
  affectif réel et un SQLite dédié sur PC, aucun appel de fournisseur. Les
  dates de test automatisé ne constituent pas une observation humaine.
  G4 reste **partiel**, le critère officiel 9 et les totaux restent inchangés.

### Reprise Live et mesures du 17 décembre 2026

- [#630](https://github.com/waksty22/waksty/pull/630) a apporté les exercices E2, G4, I1, I2 et I6. La livraison de l’alerte de sauvegarde sur une cible de test est démontrée par le récepteur HTTPS local et le code 202 dans `test_backup_alert_delivery.py`. Le domaine Stockage gagne un critère officiel. Aucun envoi en production.
- [#631](https://github.com/waksty22/waksty/pull/631) donne la [référence serveur antérieure](LIVE_BASELINE_20261217.md). #632 et #633 fournissent le comparateur et la durée du tour complet. La transaction de #634 fait partie des deux versions mesurées ci-dessous. Son bénéfice individuel en production reste inconnu.
- [#635](https://github.com/waksty22/waksty/pull/635) a été fusionnée dans `9f142b6be11e8087d2aa9e2900d5635c78fa3968`, arbre identique à l’archive `bf220d2e6c873b33d633895feb78f05e845d4c23`. 2 329 tests Python, 59 sous-tests et 41 tests JS réussis. CI qualité, stockage et [comparatif D5](https://github.com/waksty22/waksty/actions/runs/50078515349/job/154392572679) réussis. Qualité et stockage verts sur main.
- D5 est accepté automatiquement. Les deux stockages ont passé le même scénario de 20 sessions Chat et Live simultanées depuis des tables vides. Les assertions portent sur 40 cycles, 80 messages, 80 épisodes reliés, 40 finalisations, 40 expositions, 20 transcriptions et 20 traces affectives par canal. Le contrôle final exige une base de test vide. Les quantiles de ce job sont dans la ligne `D5_RESULT` du journal GitHub. Le téléchargement de son archive a renvoyé HTTP 403. Aucune valeur distante déduite du temps de CI.
- Sur SQLite, médianes de trois séries alternées de 20 sessions par version, en ms, fournisseur remplacé. Les p50 et p95 sont calculés dans chaque série avant la médiane. Le démarrage va jusqu’au signal connecté. La mesure PCM s’arrête à la première trame serveur. Les trois grandeurs ne s’additionnent pas.

| Mesure locale | #634 p50 | #634 p95 | #635 p50 | #635 p95 |
|---|---:|---:|---:|---:|
| Démarrage | 67,08 | 75,91 | 57,96 | 68,44 |
| Entrée PCM au premier audio | 16,69 | 20,64 | 17,23 | 24,61 |
| Chat et Live terminés | 97,54 | 107,91 | 88,46 | 104,97 |

- La première sortie PCM ne montre aucun gain local établi. Les appels SQL pour 20 associations nouvelles passent de 42 à 2, puis de 42 à 3 en rejeu. Les contrôles lexicaux et la finalisation par file persistante restent actifs.
- Archive `50fad5628a99a84a9f553d29204ac5ab17951b5b` du second lot, 102 tests Python ciblés et 42 JS réussis. Sur cinq sessions du même banc avec libSQL natif local, 823 appels à `execute` contre 921 sur #635. Ce compteur exclut les validations de transaction et ne mesure pas les paquets réseau. L’identité initialisée vide requiert 27 appels contre 35. Les cinq lectures du monde sont groupées avec leurs limites par source.
- Chromium hors ligne, micro et WebSocket simulés, 1 440 et 390 px, deux lectures mesurées et un blocage exclu dans chaque format. Parcours clavier et brouillon vérifié sur quatre tailles. Trois processus SQLite, quatre messages source et deux sur la restauration indépendante. La [recette regroupée](RECETTE_AVANT_ROBOT.md) précise les essais humains. Aucun SHA Render attesté depuis cet environnement.

### Recette accélérée après les PR #659 et #660

Le [journal de reprise et protocole Android](RECETTE_ENFANT.md) distingue les deux
profils, les exercices hors ligne, les observations humaines et les limites de transfert.
La grille ci-dessous est celle de cette branche. Vérifier la fusion de #661 sur main avant
d’y reprendre le résultat B3. Aucune modification des coches du registre normal.

<!-- début des tableaux générés -->
## Checklist de finalisation

| Étape | Validés | Progression | Évolution |
|---|---:|---:|---:|
| Architecture cognitive | 5/5 | 100,0 % | +3 |
| Mémoire autobiographique | 6/6 | 100,0 % | +2 |
| Apprentissage et langage | 6/6 | 100,0 % | +3 |
| Communication et fluidité | 4/7 | 57,1 % | +1 |
| Vision et audition | 4/5 | 80,0 % | +3 |
| Environnement et raisonnement | 5/5 | 100,0 % | +2 |
| Personnalité et émotions | 4/5 | 80,0 % | +2 |
| Autonomie cognitive | 5/5 | 100,0 % | +1 |
| Interface et préparation robotique | 3/6 | 50,0 % | +2 |
| **GLOBAL CHECKLIST** | **42/50** | **84,0 %** | **+19** |

## Référentiel officiel avant robot

[Preuves du socle de 69 critères](https://github.com/waksty22/waksty/blob/aa3c077dc8c20454a062105e7e87d9ddfe6bbe8e/backend/docs/CHAPPIE_SUIVI_FINALISATION.md). Les compléments ci-dessous sont comptés une seule fois dans ce référentiel.

| Domaine | Validés | Progression | Preuves complémentaires | Reste à valider |
|---|---:|---:|---|---|
| 1 Fluidité Live | 7/8 | 87,5 % | — | Chronométrer démarrage et première parole sur téléphone avec Gemini |
| 2 Architecture centrale | 10/10 | 100,0 % | A4 Parcours sur service isolé, journal actif, 21 événements et deux sessions avec et sans trame. | — |
| 3 Mémoire autobiographique | 12/13 | 92,3 % | B3 [#636, 7252af00](https://github.com/waksty22/waksty/actions/runs/50083531407/job/154410361871), Turso isolé, 2 048 épisodes, 20 recherches par terme. P50 et p95 en ms de 839,05 et 976,98 pour astrolabe, 844,49 et 956,02 pour atelier. Quatre requêtes SQL au maximum. | Confirmer un rappel vocal à plusieurs jours d’intervalle |
| 4 Stockage | 6/6 | 100,0 % | B5 Alerte HTTPS de sauvegarde reçue sur serveur TLS local isolé (202). Redirection, erreur 503 et certificat non approuvé rejetés. Aucun canal de production activé. | — |
| 5 Langage | 4/5 | 80,0 % | — | Vérifier la restitution d’un mot enseigné avec le fournisseur vocal |
| 6 Perception | 5/6 | 83,3 % | — | Évaluer la synchronisation caméra et microphone réels |
| 7 Monde et relations | 6/6 | 100,0 % | F1 Quatre lieux annotés indépendants, 4/4. Dix-huit paires de non-régression, 18/18 sur chaque pilote. | — |
| 8 Raisonnement | 5/6 | 83,3 % | F3 Six scénarios causaux indépendants sur six correctement classés après reprise. | Évaluer la pertinence des réponses vocales réelles |
| 9 Émotions et préférences | 4/5 | 80,0 % | — | Observer la stabilité longitudinale de la personnalité |
| 10 Autonomie cognitive | 6/6 | 100,0 % | — | — |
| 11 Interface | 5/7 | 71,4 % | — | Vérifier navigation clavier et lecteur d’écran · Tester les conversations sur Android et PC avec périphériques réels |
| 12 Portabilité logicielle | 5/6 | 83,3 % | I5 Capteurs et actionneur sur simulateur, séquences, arrêt, rejet et réouverture. | Tester sur la machine cible sans matériel robotique |
| **TOTAL** | **75/84** | **89,3 %** | **+6** | |

## Décisions par objectif

| ID | Objectif | État | Tests du lot ou source | Dépendance restante |
|---|---|---|---|---|
| A1 | Cerveau unifié | auto | [shared_brain.py](../tests/test_shared_brain.py) · [shared_brain_process_restart.py](../tests/test_shared_brain_process_restart.py) | — |
| A2 | Partage entre modules | simulation | [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) · [shared_brain_vocabulary_restart.py](../tests/test_shared_brain_vocabulary_restart.py) | — |
| A3 | Réduire redondances et blocages | auto | [causal_context_recall.py](../tests/test_causal_context_recall.py) · [cognitive_cycle_batch_resume.py](../tests/test_cognitive_cycle_batch_resume.py) · [autobiographical_bounded_link_repair.py](../tests/test_autobiographical_bounded_link_repair.py) · [consolidation_connection_budget.py](../tests/test_consolidation_connection_budget.py) · [verify_a3_isolated_turso.py](../scripts/verify_a3_isolated_turso.py) · [a3_isolated_turso_guard.py](../tests/test_a3_isolated_turso_guard.py) | — |
| A4 | Cycle cognitif complet | simulation | [cognitive_cycle_multimodal_service.py](../tests/test_cognitive_cycle_multimodal_service.py) · [cognitive_cycle_evidence_json_integrity.py](../tests/test_cognitive_cycle_evidence_json_integrity.py) | — |
| A5 | Stabilité et reprise | auto | [cognitive_cycle_stage_failures.py](../tests/test_cognitive_cycle_stage_failures.py) · [cognitive_cycle_concurrency.py](../tests/test_cognitive_cycle_concurrency.py) · [cognitive_cycle_process_restart.py](../tests/test_cognitive_cycle_process_restart.py) · [cognitive_cycle_replay_and_terminal_state.py](../tests/test_cognitive_cycle_replay_and_terminal_state.py) | — |
| B1 | Mémoire courte et longue | auto | [autobiographical_context_recall.py](../tests/test_autobiographical_context_recall.py) · [autobiographical_full_history_recall.py](../tests/test_autobiographical_full_history_recall.py) | — |
| B2 | Enregistrer et consolider les expériences | auto | [conversation_save_atomicity.py](../tests/test_conversation_save_atomicity.py) · [conversation_summary_idempotency.py](../tests/test_conversation_summary_idempotency.py) · [outbox_summary_commit_recovery.py](../tests/test_outbox_summary_commit_recovery.py) | — |
| B3 | Recherche pertinente | auto | [autobiographical_full_history_recall.py](../tests/test_autobiographical_full_history_recall.py) · [autobiographical_recall_integrity.py](../tests/test_autobiographical_recall_integrity.py) · [autobiographical_source_provenance.py](../tests/test_autobiographical_source_provenance.py) | — |
| B4 | Mémoire commune des modalités | simulation | [cognitive_cycle_multimodal_service.py](../tests/test_cognitive_cycle_multimodal_service.py) · [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) · [simulated_sensory_ingestion.py](../tests/test_simulated_sensory_ingestion.py) | — |
| B5 | Sauvegarde et restauration | auto | [daily_encrypted_backup_recovery.py](../tests/test_daily_encrypted_backup_recovery.py) · [logical_restore_atomic_failure.py](../tests/test_logical_restore_atomic_failure.py) · [chappie_schema_logical_backup_restore.py](../tests/test_chappie_schema_logical_backup_restore.py) · [backup_alert_delivery.py](../tests/test_backup_alert_delivery.py) · [memory_http_concurrency.py](../tests/test_memory_http_concurrency.py) · [backup_turso.py](../scripts/backup_turso.py) | — |
| B6 | Repartir de zéro en sécurité | simulation | [new_life_isolation.py](../tests/test_new_life_isolation.py) · [v50_60_hardening.py](../tests/test_v50_60_hardening.py) · [server_storage_selection.py](../tests/test_server_storage_selection.py) | — |
| C1 | Apprentissage progressif depuis zéro | auto | [language.py](../tests/test_language.py) · [language_api.py](../tests/test_language_api.py) | — |
| C2 | Mots et significations | auto | [language.py](../tests/test_language.py) · [language_corrections.py](../tests/test_language_corrections.py) | — |
| C3 | Objets et concepts par expérience | simulation | [object_learning.py](../tests/test_object_learning.py) · [multimodal_object_memory_retrieval.py](../tests/test_multimodal_object_memory_retrieval.py) · [perception_promotion.py](../tests/test_perception_promotion.py) | — |
| C4 | Comprendre et construire des phrases | simulation | [sentence_practice.py](../tests/test_sentence_practice.py) · [goal-priorities.test.mjs](../tests-js/goal-priorities.test.mjs) | — |
| C5 | Savoir personnel et savoir externe | auto | [v50_12_knowledge_acquisition.py](../tests/test_v50_12_knowledge_acquisition.py) · [knowledge_evidence_strict_validation.py](../tests/test_knowledge_evidence_strict_validation.py) · [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) | — |
| C6 | Persistance, correction et généralisation | simulation | [language_corrections.py](../tests/test_language_corrections.py) · [shared_brain_vocabulary_restart.py](../tests/test_shared_brain_vocabulary_restart.py) · [sentence_practice.py](../tests/test_sentence_practice.py) · [independent_lexical_homonyms.py](../tests/test_independent_lexical_homonyms.py) | — |
| D1 | Mesurer les latences | simulation | [benchmark_live_recall.py](../scripts/benchmark_live_recall.py) · [live-audio-vad.test.mjs](../tests-js/live-audio-vad.test.mjs) | — |
| D2 | Optimiser le fournisseur vocal | partiel | [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) · [live_timing_summary.py](../tests/test_live_timing_summary.py) · [live-audio-vad.test.mjs](../tests-js/live-audio-vad.test.mjs) · [media-lifecycle.test.mjs](../tests-js/media-lifecycle.test.mjs) · [LIVE_BASELINE_20261217.md](../docs/LIVE_BASELINE_20261217.md) · [verify_live_playback.py](../scripts/verify_live_playback.py) · [summarize_live_timing.py](../scripts/summarize_live_timing.py) · [RECETTE_AVANT_ROBOT.md](../docs/RECETTE_AVANT_ROBOT.md) | Comparer les mêmes entrées avec le fournisseur réel, version et durée de parole connues. |
| D3 | Découpler audio et cognition | simulation | [live_websocket_bridge_integration.py](../tests/test_live_websocket_bridge_integration.py) · [live_persistence_failure_gate.py](../tests/test_live_persistence_failure_gate.py) | — |
| D4 | Optimiser les accès au stockage | auto | [live_phase.py](../tests/test_live_phase.py) · [causal_context_recall.py](../tests/test_causal_context_recall.py) | — |
| D5 | Comparer local et distant | auto | [benchmark_live_recall.py](../scripts/benchmark_live_recall.py) · [d5_isolated.py](../tests/test_d5_isolated.py) · [compare_live_benchmarks.py](../tests/test_compare_live_benchmarks.py) · [live_read_budget.py](../tests/test_live_read_budget.py) · [verify_d5_isolated.py](../scripts/verify_d5_isolated.py) · [compare_live_benchmarks.py](../scripts/compare_live_benchmarks.py) | — |
| D6 | Conversations prolongées | partiel | [websocket.test.mjs](../tests-js/websocket.test.mjs) · [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) · [live_timing_summary.py](../tests/test_live_timing_summary.py) · [live-audio-vad.test.mjs](../tests-js/live-audio-vad.test.mjs) · [media-lifecycle.test.mjs](../tests-js/media-lifecycle.test.mjs) · [LIVE_BASELINE_20261217.md](../docs/LIVE_BASELINE_20261217.md) · [verify_live_playback.py](../scripts/verify_live_playback.py) · [summarize_live_timing.py](../scripts/summarize_live_timing.py) · [RECETTE_AVANT_ROBOT.md](../docs/RECETTE_AVANT_ROBOT.md) | Confirmer sur appareil la stabilité prolongée avec coupure, reconnexion et contrôle de l’historique. |
| D7 | Communication naturelle | partiel | [chat_live_shared_learning_e2e.py](../tests/test_chat_live_shared_learning_e2e.py) · [live_timing_summary.py](../tests/test_live_timing_summary.py) · [live-audio-vad.test.mjs](../tests-js/live-audio-vad.test.mjs) · [media-lifecycle.test.mjs](../tests-js/media-lifecycle.test.mjs) · [LIVE_BASELINE_20261217.md](../docs/LIVE_BASELINE_20261217.md) · [verify_live_playback.py](../scripts/verify_live_playback.py) · [summarize_live_timing.py](../scripts/summarize_live_timing.py) · [RECETTE_AVANT_ROBOT.md](../docs/RECETTE_AVANT_ROBOT.md) | Évaluer sur téléphone le premier son audible, l’intelligibilité et la reprise après interruption. |
| E1 | Reconnaître et apprendre des objets | simulation | [multimodal_object_memory_retrieval.py](../tests/test_multimodal_object_memory_retrieval.py) · [visual_association_shared_learning.py](../tests/test_visual_association_shared_learning.py) · [shape_memory.py](../tests/test_shape_memory.py) | — |
| E2 | Reconnaissance supervisée de personnes | partiel | [e2_person_badges.py](../tests/test_e2_person_badges.py) · [person_badges.py](../cognition/person_badges.py) · [observe_e2.py](../scripts/observe_e2.py) | Recette avec participant volontaire et superviseur, inconnu, correction et révocation après redémarrage. |
| E3 | Percevoir et apprendre des sons | simulation | [sensory.py](../tests/test_sensory.py) · [simulated_sensory_ingestion.py](../tests/test_simulated_sensory_ingestion.py) · [tone_memory.py](../tests/test_tone_memory.py) | — |
| E4 | Relier les modalités | simulation | [perception_fusion.py](../tests/test_perception_fusion.py) · [perception_promotion.py](../tests/test_perception_promotion.py) · [multimodal_learning.py](../tests/test_multimodal_learning.py) | — |
| E5 | Persistance sensorielle partagée | simulation | [simulated_peripheral_contract.py](../tests/test_simulated_peripheral_contract.py) · [simulated_sensory_ingestion.py](../tests/test_simulated_sensory_ingestion.py) · [cognitive_cycle_multimodal_service.py](../tests/test_cognitive_cycle_multimodal_service.py) | — |
| F1 | Lieux et environnement | simulation | [independent_place_scenarios.py](../tests/test_independent_place_scenarios.py) · [spatial_match_quality.py](../tests/test_spatial_match_quality.py) · [spatial_consent_shared_brain.py](../tests/test_spatial_consent_shared_brain.py) | — |
| F2 | Objets, propriétés et relations | auto | [world_model_provenance.py](../tests/test_world_model_provenance.py) · [world_model_shared_context.py](../tests/test_world_model_shared_context.py) · [object_learning.py](../tests/test_object_learning.py) | — |
| F3 | Causes et conséquences | simulation | [independent_causal_scenarios.py](../tests/test_independent_causal_scenarios.py) · [causal_learning.py](../tests/test_causal_learning.py) · [shared_brain_causal_restart.py](../tests/test_shared_brain_causal_restart.py) | — |
| F4 | Raisonner dans le doute | auto | [reasoning_confidence_validation.py](../tests/test_reasoning_confidence_validation.py) · [v50_7_correction_guided_reasoning.py](../tests/test_v50_7_correction_guided_reasoning.py) · [causal_context_recall.py](../tests/test_causal_context_recall.py) | — |
| F5 | Réutiliser et évaluer les décisions | auto | [development.py](../tests/test_development.py) · [shared_brain_decision_restart.py](../tests/test_shared_brain_decision_restart.py) | — |
| G1 | États émotionnels simulés | auto | [emotional_state_concurrency_restart.py](../tests/test_emotional_state_concurrency_restart.py) · [affective_preference_evidence.py](../tests/test_affective_preference_evidence.py) · [maintenance_policy.py](../tests/test_maintenance_policy.py) | — |
| G2 | Curiosité et intérêt | simulation | [simulated_initiative.py](../tests/test_simulated_initiative.py) · [v50_8_supervised_learning_agenda.py](../tests/test_v50_8_supervised_learning_agenda.py) | — |
| G3 | Motivations et préférences | simulation | [affective_preference_evidence.py](../tests/test_affective_preference_evidence.py) · [v50_10_personal_learning_goals.py](../tests/test_v50_10_personal_learning_goals.py) · [motivation_arbitration.py](../tests/test_motivation_arbitration.py) · [goal-priorities.test.mjs](../tests-js/goal-priorities.test.mjs) | — |
| G4 | Personnalité évolutive | partiel | [simulated_initiative.py](../tests/test_simulated_initiative.py) · [longitudinal_disposition_replay.py](../tests/test_longitudinal_disposition_replay.py) · [longitudinal_personality.py](../tests/test_longitudinal_personality.py) · [g4_offline_observation.py](../tests/test_g4_offline_observation.py) · [observe_g4_longitudinal.py](../scripts/observe_g4_longitudinal.py) · [G4_OBSERVATION_LONGITUDINALE.md](../docs/G4_OBSERVATION_LONGITUDINALE.md) | Recette humaine réelle sur plusieurs jours : au moins 6 jours sur 14 jours révolus, puis observation du changement et de la reprise. Aucun essai humain validé par simulation. |
| G5 | Cohérence après reprise | simulation | [simulated_initiative.py](../tests/test_simulated_initiative.py) · [emotional_state_concurrency_restart.py](../tests/test_emotional_state_concurrency_restart.py) | — |
| H1 | Réflexions spontanées | simulation | [maintenance_policy.py](../tests/test_maintenance_policy.py) | — |
| H2 | Questions et initiatives pertinentes | simulation | [simulated_initiative.py](../tests/test_simulated_initiative.py) · [v50_8_supervised_learning_agenda.py](../tests/test_v50_8_supervised_learning_agenda.py) | — |
| H3 | Détecter les manques | auto | [metacognition_audit_api.py](../tests/test_metacognition_audit_api.py) · [v50_8_supervised_learning_agenda.py](../tests/test_v50_8_supervised_learning_agenda.py) | — |
| H4 | Consolidation autonome | auto | [conversation_finalization_outbox.py](../tests/test_conversation_finalization_outbox.py) · [outbox_concurrent_consolidation_progress.py](../tests/test_outbox_concurrent_consolidation_progress.py) · [outbox_summary_commit_recovery.py](../tests/test_outbox_summary_commit_recovery.py) | — |
| H5 | Objectifs personnels encadrés | simulation | [v50_10_personal_learning_goals.py](../tests/test_v50_10_personal_learning_goals.py) · [v50_11_goal_skill_linking.py](../tests/test_v50_11_goal_skill_linking.py) | — |
| I1 | Interface mobile et ordinateur | partiel | [chat-interaction.test.mjs](../tests-js/chat-interaction.test.mjs) · [media-lifecycle.test.mjs](../tests-js/media-lifecycle.test.mjs) · [verify_chat_accessibility.py](../scripts/verify_chat_accessibility.py) | Confirmer sur Android et PC réels. |
| I2 | Simplicité et accessibilité | partiel | [chat-interaction.test.mjs](../tests-js/chat-interaction.test.mjs) · [frontend_privacy.py](../tests/test_frontend_privacy.py) · [goal-priorities.test.mjs](../tests-js/goal-priorities.test.mjs) · [verify_chat_accessibility.py](../scripts/verify_chat_accessibility.py) | Vérifier les annonces au lecteur d’écran. |
| I3 | Représentation virtuelle 3D | auto | [index.html](../static/index.html) · [model-fallback.test.mjs](../tests-js/model-fallback.test.mjs) · [verify_avatar_browser.py](../scripts/verify_avatar_browser.py) | — |
| I4 | Contrats des capteurs | simulation | [simulated_peripheral_contract.py](../tests/test_simulated_peripheral_contract.py) · [simulated_sensory_ingestion.py](../tests/test_simulated_sensory_ingestion.py) | — |
| I5 | Contrat des moteurs et simulateurs | simulation | [simulated_peripheral_contract.py](../tests/test_simulated_peripheral_contract.py) | — |
| I6 | Portabilité et version finale | partiel | [sqlite_process_restart.py](../tests/test_sqlite_process_restart.py) · [storage_connection_factory.py](../tests/test_storage_connection_factory.py) · [simulated_peripheral_contract.py](../tests/test_simulated_peripheral_contract.py) · [local_portability.py](../tests/test_local_portability.py) · [verify_local_portability.py](../scripts/verify_local_portability.py) · [requirements-recipe.txt](../requirements-recipe.txt) | Machine cible, intégration des autres critères et recette finale. |
<!-- fin des tableaux générés -->

## Protocole de reprise

1. Vérifier la tête de main, les branches concurrentes, les PR, les contrôles et les revues. Tester le SHA proposé sur une archive avec données synthétiques et secrets absents.
2. Suivre la [recette regroupée](RECETTE_AVANT_ROBOT.md) en commençant par G4, puis les essais sur appareils. Conserver les mesures du navigateur séparées des traces du serveur.
3. Vérifier le SHA déployé avant toute comparaison. Aucun appel Gemini payant automatique. Garder Turso de production hors de la recette.
