# Point 1 — Matrice d'acceptation des fondations cognitives

**Référence :** 29 novembre 2026  
**Périmètre :** code de la branche `main` inspecté en lecture seule.  
**But :** remplacer le pourcentage historique par des critères de fin vérifiables.  
**Sécurité :** cet audit ne lit ni n'écrit les données de production, n'appelle pas Gemini et ne déclenche aucun déploiement.

## Légende

- **Présent** : mécanisme repéré dans le code.
- **Partiel** : mécanisme présent, mais la propriété complète n'est pas démontrée.
- **À construire / démontrer** : capacité ou preuve d'acceptation absente du parcours vérifié.

## État observé

| Domaine | État | Éléments vérifiés | Condition de clôture |
|---|---|---|---|
| Cerveau partagé Chat / Live | Présent, borné et testé bout-en-bout | `backend/cognition/shared_brain.py` construit un snapshot versionné V35, limité par utilisateur et par volume. `backend/tests/test_chat_live_shared_learning_e2e.py` exerce le vrai handler Chat et le vrai WebSocket Live sur une base SQLite isolée : apprentissage Chat → Live → Chat, reconnexion avec rappel, isolation d'un autre utilisateur et absence de promotion d'un tour Live interrompu. | Ajouter une vraie reprise après redémarrage du processus et étendre la preuve aux décisions, causalité et perception visuelle réelle. |
| Contexte Chat | Présent, reprise inter-processus testée | Le contexte cognitif partagé est chargé côté serveur pour les requêtes Chat. PR #425 exécute le vrai handler `/api/chat` dans un second processus après apprentissage dans un premier processus indépendant ; le test vérifie que le mot persistant et le snapshot partagé atteignent le payload fournisseur simulé. | Étendre la preuve aux parcours multi-tours complets, à l'isolation et aux scénarios de restauration après panne de stockage. |
| Contexte Live initial | Présent, reprise inter-processus testée | `websocket_endpoint` envoie l'identité, le vocabulaire validé et un snapshot initial après `setupComplete`. PR #426 exécute le vrai WebSocket dans un second processus après apprentissage dans un premier processus indépendant ; le test vérifie que le mot persistant et le cerveau partagé atteignent l'historique initial envoyé au fournisseur simulé. | Étendre la preuve à l'isolation multi-utilisateur, aux tours multi-session et à la restauration après panne de stockage. |
| Actualisation Live après un tour | Présent, ciblée | Après `turnComplete`, le serveur relit le snapshot et le vocabulaire ; les entrées sont suspendues jusqu'à la fin du rafraîchissement. PR #379 transmet aussi le texte confirmé comme requête au rappel post-tour ; le test vérifie l'appel initial sans requête puis le rafraîchissement ciblé (`Merci`). | Ajouter des tests de concurrence, d'échec de rafraîchissement et de reprise sans contexte périmé. Le rappel ciblé ne peut pas précéder la transcription audio que le fournisseur n'a pas encore transmise. |
| Rappel Live avant texte | Présent | Pour l'action `text`, le serveur construit un rappel pertinent à partir du texte fusionné avant de transmettre le texte au modèle. | Tests de non-régression multi-tour et de cohérence avec le snapshot complet. |
| Rappel Live avant audio | Partiel | Les trames audio sont transmises directement ; leur transcription n'est connue du serveur qu'après traitement fournisseur. Le snapshot initial et le rafraîchissement après tour existent, mais le rappel lexical ciblé ne précède pas l'audio courant. | Définir et tester une stratégie compatible avec le streaming audio, sans bloquer le flux ni envoyer un snapshot à chaque chunk. |
| Persistance audio confirmée | Présent | À la fin du tour Live, la transcription confirmée est enregistrée comme observation sensorielle et reliée temporellement. | Essai réel micro + redémarrage + rappel exact ; les tests automatisés ne remplacent pas l'essai matériel. |
| Réception vidéo Live | Partiel, garde runtime testée | `live_visual_observation.py` et `server.py` enregistrent une preuve de réception, session et séquence ; l'image brute n'est pas persistée et la réception n'est pas une compréhension. PR #419 vérifie sur le vrai WebSocket que les trames périmées (>15 s) ne deviennent pas des analyses sémantiques. | Politique explicite de rétention/consentement avant toute persistance d'image ; test caméra réel. |
| Analyse visuelle Live | Partiel, provenance et reprise testées | Une réponse à une question visuelle explicite peut être persistée comme observation générée par modèle, non vérifiée, avec provenance session/trame et revue humaine requise. PR #419 vérifie le rejet des trames périmées ; PR #420 couvre l'échec de sauvegarde ; PR #422 prouve la reprise inter-processus avec provenance et isolation utilisateur ; PR #423 vérifie que la recherche Live conserve les marqueurs de revue humaine et n'expose jamais cette description comme un fait appris. | Essais caméra réels, rattachement fiable à la trame analysée et validation humaine avant promotion en connaissance. |
| Rapprochement audio / vision | Présent, supervisé | Les observations peuvent être rapprochées temporellement ; la promotion sémantique exige une confirmation humaine. PR #377 rend la promotion atomique. | Tests bout-en-bout multi-session et vérification qu'une coïncidence temporelle ne devient jamais une identité sans validation. |
| Vocabulaire progressif | Présent, supervisé | Les états lexicaux et les preuves sont séparés ; la progression est contrôlée par l'API d'enseignement et les règles de validation. | Parcours complet Chat + Live + redémarrage, avec preuve que l'exposition seule ne signifie ni compréhension ni maîtrise. |
| Raisonnement causal | Présent, expérimental/supervisé | Observations, hypothèses, expériences approuvées et résultats sont stockés séparément ; les résultats contradictoires ou non concluants conservent l'incertitude. | Tests multi-expériences et multi-sessions ; aucune expérience réelle ou action physique automatique. |
| Décisions et résultats | Présent, protégé | Le journal de décision est partagé ; les évaluations sont protégées contre l'écrasement et les mises à jour concurrentes. | Parcours décision → résultat → réutilisation dans une réponse ultérieure, après redémarrage. |
| Garde de diffusion après persistance | Présent, testé | PR #380 ajoute un test d'intégration où la sauvegarde du tour Live échoue : aucun audio ni texte assistant terminé n'est envoyé ; la tentative de sauvegarde interrompue est vérifiée. Le test ne modifie pas le code de production. | Étendre la même preuve à chaque type d'échec de persistance et vérifier la reprise après restauration du stockage. |
| Métacognition | Partiel | Les doutes mémoire Chat/Live sont tracés après un tour terminé ; un audit périodique est déclenché sur quatre traces ciblées et ses recommandations sont exposées comme hypothèses. | Démontrer que l'audit améliore effectivement le contrôle des réponses, mesurer faux positifs/négatifs et tester le cycle complet sans fabriquer de traces. |
| Cycle cognitif unifié explicite | Présent, opt-in et intégré | `backend/cognition/cycle.py` fournit un cycle persistant à sept étapes avec états et événements. PR #394 relie Chat après sauvegarde du tour et apprentissage lexical réussi ; PR #395 relie Live après rafraîchissement réussi, persistance du tour et transcript confirmé. Le stockage reste désactivé par défaut (`CHAPPIE_COGNITIVE_CYCLE_STORAGE=1` requis). PR #404 prouve la reprise du cycle entre trois processus indépendants ; PR #405 ajoute les tests de garde Chat/Live et d'opt-in du schéma ; PR #407 vérifie les transitions concurrentes distinctes ; PR #409 couvre l'échec et la reprise de chacune des sept étapes ; PR #410 distingue conflit concurrent et répétition idempotente ; PR #411 vérifie la répétition exacte, le rejet d'une preuve différente et l'état terminal. | Les PR #407, #409, #410 et #411 couvrent désormais concurrence, rollback/reprise sur les sept étapes, répétition idempotente, rejet d'une preuve différente et état terminal après échec. Le stockage reste opt-in ; la validation de bout en bout sur stockage de production reste interdite. |
| Continuité après redémarrage | Présent sur plusieurs parcours réels, partiel globalement | PR #404 vérifie le cycle cognitif entre trois processus indépendants. Les PR #399 à #403 couvrent vocabulaire, décisions, causalité, mémoire autobiographique, préférences et historique affectif. PR #422 vérifie la reprise des analyses visuelles et leur provenance ; PR #423 leur recherche Live sans promotion en fait. PR #425 vérifie le contexte du vrai handler Chat dans un nouveau processus ; PR #426 vérifie le contexte initial du vrai WebSocket Live dans un nouveau processus. | Couvrir la restauration après panne de stockage et les parcours combinés multi-tours Chat/Live. |
| Essais matériels et exploitation | À démontrer | Les tests automatisés ne prouvent pas le comportement réel micro/caméra, la charge, les coûts ou la reprise après interruption. | Procès-verbal d'essais réels, mesures de latence/coût/ressources et scénario de reprise. |

## Preuves d'intégration ajoutées depuis la première version

- `backend/tests/test_chat_live_shared_learning_e2e.py` : parcours Chat → Live → Chat, reconnexion, séparation utilisateur et non-apprentissage des tours interrompus, sur stockage local isolé avec fournisseur simulé.
- PR #404 : cycle cognitif repris entre trois processus indépendants, avec vérification des sept étapes, des événements et preuves persistés et de l'isolation utilisateur.
- PR #405 : tests automatisés des conditions d'enregistrement du cycle dans Chat et Live et de l'opt-in strict de création du schéma ; CI complète réussie sur le SHA `c68d4056fe257a55bbea1ed192bd27f03673e771`.
- PR #407 : huit connexions concurrentes au démarrage partagent un seul cycle ; huit tentatives concurrentes d'avancer une étape avec preuves distinctes produisent une seule transition et sept conflits ; CI complète réussie.
- PR #409 : injection d'une panne SQLite sur chacune des sept étapes ; le curseur et les événements restent inchangés, puis la même étape peut être reprise ; CI complète réussie.
- PR #410 : correction du scénario de concurrence pour différencier les preuves par appel ; la CI complète confirme une transition gagnante et sept conflits.
- PR #411 : répétition exacte sans doublon, rejet d'une preuve divergente et interdiction de poursuivre un cycle en état `failed` ; CI complète réussie.
- PR #415 à #418 : tests runtime des handlers Chat/Live pour la persistance du cycle cognitif et le comportement best-effort lorsque l'instrumentation échoue ; fournisseurs simulés et SQLite isolée.
- PR #419 : vrai WebSocket Live, rejet d'une trame caméra périmée comme analyse sémantique ; CI complète réussie.
- PR #420 : vrai WebSocket Live, panne simulée de persistance de l'analyse visuelle ; aucune réponse assistant ni `turn_complete` n'est diffusé, et aucune observation d'analyse n'est créée ; CI complète réussie.
- PR #422 : une analyse visuelle Live générée par modèle est rechargée depuis un processus indépendant avec sa session, sa séquence de trame, `human_review_required=true`, `semantic_understanding_confirmed=false` et `is_learned_fact=false` ; l'observation d'un autre utilisateur reste isolée.
- PR #423 : l'outil Live `search_sensory_observations` retrouve une analyse visuelle réelle issue du constructeur, conserve les métadonnées de provenance et les garde-fous de revue humaine, sans promouvoir l'observation en fait ; CI complète réussie.
- PR #424 : matrice mise à jour pour référencer les preuves de continuité visuelle #422 et de recherche Live #423 ; CI complète réussie.
- PR #425 : le vrai endpoint Chat est exécuté après redémarrage dans un processus OS distinct ; un mot appris précédemment et le snapshot cognitif partagé sont vérifiés dans le payload envoyé au fournisseur simulé ; CI complète réussie sur le SHA `67fa9926a2e25191f2a6ca56e5dee6ad95ae06cc`.
- PR #426 : le vrai endpoint WebSocket Live est exécuté après redémarrage dans un processus OS distinct ; un mot appris précédemment et le snapshot cognitif partagé sont vérifiés dans l'historique initial envoyé au fournisseur simulé ; CI complète réussie sur le SHA `3ebc82a20ba401dfc5651eaa3ae8a31b6180cd5f`.
- PR #379 : rappel contextuel Live post-tour ciblé par la transcription confirmée.
- PR #380 : blocage de la diffusion d'une réponse Live terminée lorsque sa sauvegarde échoue.

Ces preuves ferment des sous-critères précis. Elles ne démontrent pas encore la robustesse aux pannes et à la concurrence, la compréhension visuelle réelle ni les essais matériels micro/caméra.

## Prochaines étapes restantes

1. **Robustesse du cycle** : étendre les preuves déjà acquises aux interruptions de transaction/stockage et aux handlers Chat/Live réels sous concurrence ; conserver le stockage opt-in et les tours interrompus hors des faits confirmés.
2. **Perception multimodale** : renforcer le rattachement session/trame et la provenance ; maintenir la séparation observation, interprétation, validation humaine et connaissance.
3. **Continuité complète** : les contextes initiaux Chat et Live sont désormais prouvés après redémarrage sur leurs vrais endpoints ; étendre aux parcours multi-tours combinés et couvrir restauration et interruption du stockage.
4. **Métacognition** : mesurer les faux positifs/négatifs des audits et vérifier que leurs recommandations améliorent effectivement les réponses sans promouvoir des hypothèses en faits.
5. **Essais matériels et exploitation** : documenter micro/caméra réels, latence, ressources, coûts et reprise opérationnelle avant toute validation finale.

## Règles de clôture du point 1

Le point 1 ne passe à 100 % que si chaque ligne est soit validée par un test automatisé pertinent, soit couverte par un essai réel documenté lorsque le matériel ou le fournisseur est indispensable. Les mécanismes « présents » ne suffisent pas à eux seuls. Les éléments « partiels » ou « à construire » restent bloquants.

Aucun pourcentage n'est recalculé par ce document. Aucun changement de schéma, de mémoire de production, de configuration Render ou de service externe n'est autorisé par cette matrice.
