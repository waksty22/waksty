# Chappie — suivi des validations logicielles

## Tableau de reprise — intégration locale du 16 décembre 2026

**69/84 (82,1 %) critères d’acceptation vérifiés** sur les versions candidates ci-dessous.
Les 12 étapes sont pondérées par leur nombre de critères. Une entrée distincte de
chaque colonne de validation vaut un point, quel que soit le nombre de tests ou
de commits. Une preuve locale clôt uniquement le cas défini. Les essais réels ou
externes restent dans le dénominateur avec zéro point tant qu’ils manquent.
Chaque lien renvoie à la suite qui démontre le critère, avec plusieurs références
lorsque le fichier résulte de plusieurs branches. Les pourcentages sont arrondis
après division. Ce périmètre de recette peut évoluer. Il ne mesure ni la part
déployée sur Render ni une probabilité de réussite sur téléphone. Les estimations
historiques en fin de document ne servent plus au calcul.

| Étape | Validés / définis | Couverture | Critères démontrés et preuves | Prochaines validations ouvertes |
|---|---:|---:|---|---|
| 1 Fluidité Live | 7/8 | 87,5 % | [Fin de parole unique](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests-js/live-audio-vad.test.mjs) · [Reconnexion avec ticket neuf](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests-js/websocket.test.mjs) · [Audio retenu en cas d’échec](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_live_persistence_failure_gate.py) · [Écritures hors boucle et annulation](https://github.com/waksty22/waksty/blob/559888edf018654bc3bd95c4f05d1829b0be1a89/backend/tests/test_live_websocket_bridge_integration.py) · [Réutilisation de connexion par phase](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_live_phase.py) · Rafraîchissement entre tours ([db34a1f](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_chat_live_shared_learning_e2e.py) + [47652c4](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_chat_live_shared_learning_e2e.py)) · [Mesure p50 et p95 en concurrence locale](../scripts/benchmark_live_recall.py) | Chronométrer démarrage et première parole sur téléphone avec Gemini |
| 2 Architecture centrale | 9/10 | 90,0 % | Sept étapes Chat et Live ([db34a1f](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_chat_live_shared_learning_e2e.py) + [47652c4](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_chat_live_shared_learning_e2e.py)) · [Preuve JSON stricte](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_cognitive_cycle_evidence_json_integrity.py) · [Verrouillage concurrent](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_cognitive_cycle_concurrency.py) · [Reprise après panne à chaque étape](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_cognitive_cycle_stage_failures.py) · [Reprise interprocessus](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_cognitive_cycle_process_restart.py) · [Rejeu idempotent](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_cognitive_cycle_replay_and_terminal_state.py) · [Garde de version](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_cognitive_cycle_version_guard.py) · [Transaction libSQL et relecture](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_cognitive_cycle_libsql.py) · [Activation explicite et ordre de sauvegarde](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_cognitive_cycle_integration_gates.py) | Valider un parcours multimodal sur service isolé avec le journal activé |
| 3 Mémoire autobiographique | 11/13 | 84,6 % | [Rappel ancien](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_autobiographical_full_history_recall.py) · [Sources et attribution des rôles](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_autobiographical_source_provenance.py) · [Rappel apparenté sur 6 100 messages](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_live_storage_round_trips.py) · Partage Chat et voix ([db34a1f](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_chat_live_shared_learning_e2e.py) + [47652c4](https://github.com/waksty22/waksty/blob/47652c46d2e4d7515162e9a5763db1a2a5f55fbd/backend/tests/test_chat_live_shared_learning_e2e.py)) · [Réponses du modèle distinctes des acquis](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_v50_12_knowledge_acquisition.py) · [Preuve supervisée cohérente](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_knowledge_evidence_strict_validation.py) · [Contradictions conservées](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_memory_integration.py) · [Consolidation sans doublons](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_conversation_summary_idempotency.py) · [Reprise des travaux différés](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_conversation_finalization_outbox.py) · [Isolation après redémarrage](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_live_context_user_isolation_restart.py) · [Restauration des souvenirs](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_daily_encrypted_backup_recovery.py) | Chronométrer les recherches rares et fréquentes sur Turso isolé · Confirmer un rappel vocal à plusieurs jours d’intervalle |
| 4 Stockage | 5/6 | 83,3 % | [Sauvegarde chiffrée contrôlée](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_turso_backup_job.py) · [Restauration et redémarrage](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_daily_encrypted_backup_recovery.py) · [Annulation sur erreur de restauration](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_logical_restore_atomic_failure.py) · [Conservation avant migration](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_migration_audit.py) · [Indisponibilité détectée](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_readiness.py) | Vérifier la livraison des alertes de sauvegarde sur environnement de test |
| 5 Langage | 4/5 | 80,0 % | [Exposition sans maîtrise](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_language.py) · [Correction atomique](https://github.com/waksty22/waksty/blob/f51ab290b184b70500642dd6a544f0d4e7e2077d/backend/tests/test_language_corrections.py) · [Transmission entre processus](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_shared_brain_vocabulary_restart.py) · [Démonstration soumise à preuve](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_supervised_learning.py) | Vérifier la restitution d’un mot enseigné avec le fournisseur vocal |
| 6 Perception | 5/6 | 83,3 % | [Observation sonore sourcée](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_sensory.py) · [Fenêtre temporelle](https://github.com/waksty22/waksty/blob/67010217060b9cf18ceb8e98d17abea3065dae6c/backend/tests/test_perception_fusion.py) · [Coïncidence distincte de la compréhension](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_multimodal_learning.py) · [Promotion supervisée](https://github.com/waksty22/waksty/blob/67010217060b9cf18ceb8e98d17abea3065dae6c/backend/tests/test_perception_promotion.py) · [Arrêt de capture et autorisations tardives](https://github.com/waksty22/waksty/blob/67010217060b9cf18ceb8e98d17abea3065dae6c/backend/tests-js/media-lifecycle.test.mjs) | Évaluer la synchronisation caméra et microphone réels |
| 7 Monde et relations | 5/6 | 83,3 % | [Provenance des propriétés](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_world_model_provenance.py) · [Corrections concurrentes](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_object_learning.py) · [Consentement spatial et révocation](https://github.com/waksty22/waksty/blob/bc2c1f48ed0a31a6749ff71544f21fe371a47d69/backend/tests/test_spatial_consent_shared_brain.py) · [Contradictions expérimentales](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_v50_6_learning_from_errors.py) · [Reprise des liens causaux](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_shared_brain_causal_restart.py) | Mesurer les erreurs de rapprochement sur un jeu de lieux annoté |
| 8 Raisonnement | 4/6 | 66,7 % | [Révision sans écrasement](https://github.com/waksty22/waksty/blob/59dae31894c3b8470699d227adb13a127e081e95/backend/tests/test_development.py) · [Réutilisation d’une décision ancienne](https://github.com/waksty22/waksty/blob/59dae31894c3b8470699d227adb13a127e081e95/backend/tests/test_shared_brain_decision_restart.py) · [Seuils de confiance](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_reasoning_confidence_validation.py) · [Doute et corrections](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_v50_7_correction_guided_reasoning.py) | Mesurer la justesse sur cas étiquetés indépendants · Évaluer la pertinence des réponses vocales réelles |
| 9 Émotions et préférences | 4/5 | 80,0 % | [Évolution concurrente et reprise](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_emotional_state_concurrency_restart.py) · [Absence de dérive en veille](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_maintenance_policy.py) · [États partiels conservés](https://github.com/waksty22/waksty/blob/6a54718b54b32bfb6aa1490371d039acc962d94d/backend/tests/test_affective_preference_evidence.py) · [Preuves de préférence et conflits](https://github.com/waksty22/waksty/blob/6a54718b54b32bfb6aa1490371d039acc962d94d/backend/tests/test_affective_preference_evidence.py) | Observer la stabilité longitudinale de la personnalité |
| 10 Autonomie cognitive | 6/6 | 100,0 % | [Réflexion et entretien au démarrage](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_maintenance_policy.py) · [Audit sans réécriture](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_metacognition_audit_api.py) · [Questions sous supervision](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_v50_8_supervised_learning_agenda.py) · [Objectifs et reprise atomique](https://github.com/waksty22/waksty/blob/06edb8c929bcbed16db47d615441ffd97e231d68/backend/tests/test_v50_10_personal_learning_goals.py) · [Lien avec les évaluations](https://github.com/waksty22/waksty/blob/06edb8c929bcbed16db47d615441ffd97e231d68/backend/tests/test_v50_11_goal_skill_linking.py) · [Quatre semaines simulées avec interruptions et limite de suggestions](https://github.com/waksty22/waksty/blob/06edb8c929bcbed16db47d615441ffd97e231d68/backend/tests/test_v50_10_personal_learning_goals.py) | Critères locaux couverts. Observation réelle distincte à l’étape 9. |
| 11 Interface | 5/7 | 71,4 % | [Synchronisation des champs](https://github.com/waksty22/waksty/blob/67010217060b9cf18ceb8e98d17abea3065dae6c/backend/tests-js/media-lifecycle.test.mjs) · [Correction confirmée](https://github.com/waksty22/waksty/blob/f51ab290b184b70500642dd6a544f0d4e7e2077d/backend/tests-js/vocabulary.test.mjs) · [Gestion des erreurs réseau](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests-js/websocket.test.mjs) · [Revue visuelle protégée](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_frontend_privacy.py) · Démarrage et piste vidéo à deux largeurs (essai local ci-dessous) | Vérifier navigation clavier et lecteur d’écran · Tester les conversations sur Android et PC avec périphériques réels |
| 12 Portabilité logicielle | 4/6 | 66,7 % | [Redémarrage local](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_sqlite_process_restart.py) · [Séparation des pilotes](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_storage_connection_factory.py) · [Schéma sur libSQL natif](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_v50_1_real_libsql_driver.py) · [Export et réimport du schéma](https://github.com/waksty22/waksty/blob/db34a1f56f4ac6834370706d76c795ff5de1ad9d/backend/tests/test_chappie_schema_logical_backup_restore.py) | Valider les contrats des interfaces futures sur simulateur · Tester sur la machine cible sans matériel robotique |

### Versions à comparer avant toute reprise

Sur GitHub, récupérer les têtes et les revues avant de modifier les fichiers.
Les PR listées sont ouvertes au moment du relevé. Les contrôles de #595 et #596
sont à lire sur les têtes publiées. Les autres versions listées ont des
contrôles verts à la date du relevé. Les fusions
restent soumises aux protections, à la revue et à l’autorisation requises.

| PR | Version de référence | Résultat et dépendance |
|---|---|---|
| #594 | main 35da837 | Fusionnée. Versions de cycles incompatibles rejetées. |
| [#595](https://github.com/waksty22/waksty/pull/595) | db34a1f avant ce tableau | Revue humaine obligatoire. Le résultat CI antérieur de 5f31c8e ne valide pas cette version. |
| [#597](https://github.com/waksty22/waksty/pull/597) | 47652c4 | Code ed0de4b et suivi ajouté depuis. Les trois contrôles ont réussi. Journal des cycles sur activation explicite. |
| [#593](https://github.com/waksty22/waksty/pull/593) | 559888e | Déconnexion et reprise Live. Fichier serveur partagé avec #595 et #597. |
| [#604](https://github.com/waksty22/waksty/pull/604) | 6701021 | Brouillon externe. Regroupe #599 et #603 et ajoute le contrôle JS. Ne pas réintégrer ces deux branches en double. |
| [#599](https://github.com/waksty22/waksty/pull/599) et [#603](https://github.com/waksty22/waksty/pull/603) | 0edbea9 et 098cb47 | Promotions supervisées et capture navigateur. Code repris par #604. |
| [#596](https://github.com/waksty22/waksty/pull/596) et [#598](https://github.com/waksty22/waksty/pull/598) | 59dae31 et bc2c1f4 | Décisions et consentement spatial. |
| [#600](https://github.com/waksty22/waksty/pull/600) et [#601](https://github.com/waksty22/waksty/pull/601) | f51ab29 et 06edb8c | Corrections du vocabulaire et progression des objectifs. |
| [#602](https://github.com/waksty22/waksty/pull/602) | 6a54718 | Préférences documentées et état affectif partiel. |

### Preuves de la combinaison

- Arbre Git temporaire local `ec80c999ee7a15c03c4fd8734f16e0fa5facfda3`.
  Depuis main 35da837, appliquer par `git merge-tree --write-tree` les têtes
  e06022e (code db34a1f), 559888e, 47652c4, 59dae31, bc2c1f4, 6701021, f51ab29, 06edb8c et
  6a54718 dans cet ordre. Après chaque opération, utiliser un commit temporaire
  à deux parents pour la suivante. Aucune fusion GitHub effectuée.
- Sur archive de l’arbre, `python -m compileall -q backend`,
  `python -m pytest -q backend/tests` et `node --test backend/tests-js/*.test.mjs`.
  2 077 tests Python, 46 sous-tests et 28 JS réussis. L’avertissement ZIP
  provient du test qui fabrique un doublon pour vérifier son rejet.
- Sur #597, la persistance d’un cycle complet passe de 54 à 9 appels
  d’exécution SQL dans le scénario libSQL local. Le curseur et les sept
  preuves sont vérifiés après écriture. Une panne conserve le préfixe validé.
- Sur #595, cinq épisodes apparentés parmi 6 100 messages passent de 24 à 8
  appels SQL et de 6 098 à 10 identifiants secondaires relus. Le classement
  continue de parcourir les pages et écarte les sources modifiées. Les
  évaluations sans preuve textuelle recevable ne sont plus classées comme
  réussies. Un ancien test attendait à tort ce succès. Les rôles inversés sont
  corrigés à la lecture sans réécriture. La politique de provenance est dans
  les instructions système de Chat et Live. La réponse réelle de Gemini reste à vérifier.
- Charge locale `python backend/scripts/benchmark_live_recall.py --samples 20`.
  L’échec initial `database is locked` pendant la synchronisation vide a été
  reproduit avec deux connexions et corrigé. Les 27 tests ciblés passent.
  Sur la combinaison finale, 20 ouvertures Live avec
  tour écrit simultané ont produit 40 cycles terminés et 80 messages durables.
  Démarrage p50/p95 de 160,50/323,90 ms et délai du paquet PCM à la première
  sortie audio de 53,26/83,52 ms. SQLite jetable, fournisseur simulé sans
  latence réseau, aucune mesure acoustique. Ces chiffres dépendent de la machine.
- #602 a corrigé 31 échecs initiaux sur 32 nouveaux cas. #603 a corrigé sept
  défauts reproduits puis une régression du chargement des connaissances sur
  a0176f0. Chromium local à 390 et 1 440 pixels, modules intégrés, réseau
  externe bloqué et caméra synthétique. Démarrage, modification et effacement
  du jeton, activation puis arrêt de la piste vidéo vérifiés.
- Dans la combinaison finale, le plafond SQLite de profondeur d’expression
  fixé à 100 a été testé sur 25 modules, avec et sans classement, jusqu’à
  12 termes et sans écriture. Cela ne reproduit pas tout le transport Turso.
  Les chemins Live et Chat conservent le journal des sept étapes et son
  exécution hors boucle lors de l’intégration de #593 et #597.
- #596 a corrigé 18 échecs sur 20 cas de saisie et de relecture de preuves,
  puis validé 139 tests ciblés. #601 a reproduit la perte des objectifs
  actifs anciens et les suggestions répétées. Simulation de 28 jours,
  224 objectifs supplémentaires, quatre interruptions et corrections
  supervisées, limite d’une proposition. Les six critères de l’étape 10
  sont limités au périmètre logiciel testé.
- Prochaine action après synchronisation et lecture des revues, évaluer
  les décisions et les rapprochements de lieux sur un jeu annoté indépendant.
  Pour les mesures distantes, utiliser une instance Turso de test isolée.
  Garder les validations humaines sur téléphone et les essais Gemini réels
  séparés. Aucune intervention sur Turso de production ou Render.

## Archives des relevés antérieurs

# Suivi unique — finalisation avant robot
État initial vérifié le 15 décembre 2026. Production Render: 9ea4ce1e0967ceeb9dfc48ad50200ee33af680ed (#590), live. PR #591 en validation; ne pas compter ses changements comme acquis.
## Méthode
Chaque critère reçoit D (développé), A (preuve automatisée), R (preuve réelle) ou ? (preuve à retrouver). Un critère logiciel est clôturé sur preuve A suffisante; les critères humains sont suivis séparément. Pourcentage mesurable = critères logiciels clôturés / critères logiciels définis, pondération égale, uniquement après inventaire exhaustif et vérification des preuves. Les anciens scores ci-dessous sont des estimations historiques, pas des mesures. Ne pas les augmenter sans preuve. Le robot physique est exclu.
| Étape | Estimation historique | Critères logiciels à clôturer / preuves à retrouver | Validation humaine |
|---|---:|---|---|
| 1 Fluidité | 58% | fin audio, latence post-parole, charge, reprise fournisseur, accès mémoire bornés; #589/#590 CI verte | conversation multi-tours réelle |
| 2 Architecture | 93% | cycle sept étapes, concurrence, reprise, cohérence Chat/Live/vision; matrice historique #404/#407/#409/#411/#447; #591 en attente | parcours multimodal réel |
| 3 Mémoire | 88% | provenance, rappel initial, consolidation, isolation, reprise, restauration; #591 batch en attente | rappel sur plusieurs jours |
| 4 Stockage | 91% | transactions, sauvegarde chiffrée, restauration isolée, alertes; #590 storage CI verte | autorisation si archive réelle nécessaire |
| 5 Langage | 87% | exposition distincte de maîtrise, apprentissage supervisé, partage, reprise | enseignement réel |
| 6 Vision/audition | 76% | provenance, fraîcheur, fusion, consentement, absence de promotion automatique | caméra et micro |
| 7 Monde | 79% | objets, lieux, causalité, expériences contradictoires, reprise; #591 incertitude en attente | observations réelles |
| 8 Raisonnement | 80% | décisions, résultats, réutilisation, doute, qualité sur cas étiquetés | appréciation de réponses réelles |
| 9 Émotions | 84% | cohérence, évolution, préférences, persistance | comportement longitudinal |
| 10 Autonomie | 73% | réflexion, consolidation, objectifs bornés, questions, évolution durable | observation longitudinale |
| 11 Interface | 88% | parcours, erreurs, synchronisation, accessibilité | Android/PC |
| 12 Portabilité | 81% | SQLite local, dépendances réseau séparées, export/restauration, interfaces futures | essai local sur machine cible |
Ancienne moyenne non pondérée: 81,5%. Nouveau score mesurable: non établi (inventaire de preuves incomplet).
## Références de preuve
- [Matrice historique](V50_POINT1_MATRICE_ACCEPTATION_2026-11-28.md) : preuves de reprise, isolation, concurrence, provenance et limites.
- [Architecture cible](V50_ARCHITECTURE_CIBLE.md).
- [PR #590](https://github.com/waksty22/waksty/pull/590) : quality et storage-tests réussis, production live.
- [PR #591](https://github.com/waksty22/waksty/pull/591) : prévalidation cycle, batch mémoire, incertitude causale, tests; non fusionnée.
## Reprise
1. Vérifier les checks du SHA courant #591, corriger échecs, fusionner seulement si tous verts et SHA identique.
2. En parallèle, clôturer critères indépendants avec preuve de test exacte; priorité latence et étapes 2/3/7/8. Ne pas répéter les audits acquis.
3. Décomposer chaque ligne en critères atomiques identifiés, enregistrer test/commit/résultat et calculer les scores mesurables. Conserver les preuves historiques sans les présenter comme nouvelles.
4. Aucun changement direct des données de production, aucun appel Gemini payant ni abonnement supplémentaire. Déploiements groupés. Les essais humains restent distincts.

## Synchronisation du 15 décembre 2026 — branche étape 3
- La ligne d'état initial et les références #591 ci-dessus sont un instantané
  historique et non l'état actuel de GitHub. Toujours récupérer main et les PR
  avant de prendre une décision; ne pas relancer les anciennes actions de fusion.
- Branche active: `finish/step-3-autobiographical-memory`. Comparaison GitHub
  avec `main` lors de cette reprise: 8 commits en avance, 0 en retard;
  fichiers modifiés: `backend/memory/autobiographical.py`,
  `backend/tests/test_autobiographical_provenance_batch.py`, `AGENTS.md`.
- Tests ajoutés: vérification par lots de 1 001 provenances, refus des souvenirs
  falsifiés et des sources d'un autre utilisateur. **Écrits, pas encore validés
  par une exécution**. Aucun workflow push n'était disponible pour le commit
  `0194be03429131ace724ddad6c9ae65e141252d4` lors de la consultation.
- Le commit `8b31cc242070b24022a656f820f0fa05539d55f0` précise dans AGENTS.md
  la reprise entre ChatGPT et Codex et la gestion non bloquante des PR.
- Prochaines actions: exécuter les tests ciblés sur le SHA courant dans un
  environnement disposant du dépôt, puis tests d'intégration Chat/Live,
  persistance après redémarrage, isolation et pannes de stockage; corriger
  toute régression avant d'ouvrir l'unique PR globale de l'étape 3.
- Pas de fusion, pas de déploiement, pas de modification de données Turso
  de production autorisés par cette synchronisation.

### Travail supplémentaire — provenance stricte
- `f177b0fae5de1fa4535b77d4946573eb77f12ea5`: validation stricte
  des types d'identifiants source/événement; refus des alias booléens,
  flottants et chaînes qui pourraient correspondre à un ID existant.
- `d232c40ecc44cfc5ee6ea1e957852c9768a97e18`: cas de
  régression ajoutés aux tests de provenance.
- `dd06d3d10260a3bef132280fd46d2107aedd2320`: même garantie
  dans le mode de test sans table conversations.
- **Statut: changements committés, non testés dans un terminal/CI à ce stade.**
  Ne pas annoncer la clôture de l'étape 3 avant tests et intégration réelle.

- `54904af93fd9b90d8dcd3bd48dd06407cbc992cc`: deux tests
  supplémentaires pour les sources dupliquées et les identifiants invalides
  sans table source. Aucun run GitHub Actions `push` associé à ce SHA lors
  de la consultation; tests toujours à exécuter dans un terminal/CI.

### Couverture ajoutée — intégration mémoire (non exécutée)
- `6245fb118b0072a4f46d86c2c509af5c2cbf86ae` : scénario
  SQLite de 1 201 conversations (1 131 appartenant à l'utilisateur cible),
  backfill, idempotence, rappel du plus ancien souvenir et isolation.
- `c446b6cf50ea16d8e2664643376ef0d6b2760c0b` : scénario
  SQLite sur fichier fermé puis rouvert, rappel persistant et isolation.
- Ces scénarios sont **ajoutés mais pas encore exécutés**; aucun succès de
  tests, CI ou reprise Gemini Live ne peut être déduit de leur présence.
- Reprise concrète: exécuter `python -m unittest backend.tests.test_autobiographical_provenance_batch -v`
  depuis la racine du dépôt sur le SHA courant, corriger tout échec, puis
  lancer la suite d'intégration Chat/Live et les contrôles CI requis.

### Reprise Codex — mémoire sur main 35da837
- #591, #592, #594 fusionnées. #593 ouverte (quality en échec), #584 brouillon.
  Étape 2 indépendante sur 9011465. Aucune fusion automatique.
- Sur 13835a8, depuis la racine Python 3.11, sortie 0 pour
  `python -m unittest backend.tests.test_autobiographical_provenance_batch -v`
  (6 succès) et `python -m pytest backend/tests -q` (1 902 succès, 46 sous-tests).
- Régressions reproduites puis corrigées ici : limite de 5 000 connaissances,
  faux liens de dialogue, source périmée dans le contexte Chat/Live et dépassement
  de 999 paramètres avec 2 000 ID. Test du lot avec adaptateur libSQL local,
  interruption de lecture puis reprise, réouverture et maintien des statuts.
- Tests ciblés `python -m pytest -q backend/tests/test_{live_storage_round_trips,v50_12_knowledge_acquisition,autobiographical*}.py`
  (81 succès, sortie 0 avant dernier filtre sur les ID). Scénarios de contradictions
  dans test_memory_integration.py et test_object_learning.py, reprise de consolidation
  dans test_conversation_finalization_outbox.py. Les résultats du SHA final et les
  contrôles restants seront consignés dans la PR unique de cette branche.
- À la reprise, consulter la PR par branche et ses checks au SHA exact, traiter
  les retours et attendre la revue humaine. Rappel longitudinal, latence Turso
  distante et sessions Gemini réelles restent à mesurer hors production.

### Suivi interbranches — base commune 35da837
- [#595](https://github.com/waksty22/waksty/pull/595) ouverte sur
  `finish/step-3-autobiographical-memory`. Sur 41a4c9c, 1 907 tests Python,
  46 sous-tests et 16 tests JS réussis. CI quality 49619050152 et storage-tests
  49619050331 réussies. Revue humaine requise par AGENTS.md.
- [#593](https://github.com/waksty22/waksty/pull/593) ouverte sur
  `finish/latency-and-evidence`. Échec quality reproduit (assertion sur
  l’indentation), corrigé par 8c0c226 avec un test du thread de préparation
  Live. CI quality 49619353746 et storage-tests 49619353839 réussies.
- [#596](https://github.com/waksty22/waksty/pull/596) ouverte sur
  `finish/decision-recall-integrity`, 39fe286. Une option invalide bloquait
  le contexte. Réutilisation du résultat après redémarrage vérifiée sur deux
  processus et deux modes de contexte. 1 906 tests backend réussis.
- [#597](https://github.com/waksty22/waksty/pull/597) ouverte sur
  `finish/step-2-evidence-json-integrity`, c6d3228, CI de branche 49619617410
  réussie. Protection du journal avant transition ou échec.
- Intégration locale sans fusion de ces quatre SHA, arbre 81198650786a81ba97f893d8050af56d4e98485a.
  Sorties 0 pour `python -m compileall -q backend`, `python -m pytest -q backend/tests`
  (1 942 tests, 46 sous-tests, avertissement ZIP du cas de doublon) et
  `node --test backend/tests-js/*.test.mjs` (16 tests).
- Ajout ultérieur sur #595 du test natif libSQL local avec 6 100 conversations,
  réouverture, édition de la source et isolation. 8 succès, sortie 0 pour
  `python -m pytest -q backend/tests/test_live_storage_round_trips.py`.
  Plafonds de 7 et 10 appels à execute pour ces deux recherches précises.
  Ce sont des comptes de requêtes locales, pas des latences réseau.
- Reprise : récupérer les quatre têtes, consulter les contrôles et revues des
  SHA actuels, vérifier les nouvelles divergences avant intégration. Réserver
  la mesure réseau à une base isolée et les essais voix réels à une session
  autorisée. Aucune fusion ou action de production dans cette reprise.

### Reprise après 4d18f91 — consolidation et rappel épisodique
- Synchronisation de main 35da837 et des PR #593, #595, #596, #597.
  Têtes inchangées depuis le dernier suivi, CI verte, aucune revue reçue.
  Validation précédente des quatre têtes sur l’arbre 8364a65405e922eddd7ecc3a05672cfb44ad6ec7
  (1 943 tests backend, 46 sous-tests et 16 tests JS). Ne pas attribuer
  ces résultats aux changements suivants.
- Reproduit avant correction : résumé arrêté au message 72 malgré un curseur
  à 80, expression « avec moi » perdue au-delà des premiers candidats et
  souvenir valide évincé par une importance invalide.
- Recalcul depuis les sources du propriétaire, conservation des lignes récentes
  entières, seuil de dix messages propre à chaque utilisateur. Un échec sur
  un lot de 500 tâches ne prive plus la page suivante de sa tentative.
  Le rappel épisodique parcourt les pages une fois et incrémente les accès
  retenus en une requête.
- Python 3.11, sorties 0 pour
  `python -m pytest -q backend/tests/test_{conversation*,memory_integration,libsql_adapter,outbox*}.py`
  (101 tests), puis `python -m pytest -q backend/tests/test_conversation_finalization_outbox.py -k native_libsql`
  (un nouveau test, 83 messages sur deux pages et une seule mise à jour des tâches).
- Consulter les résultats de la tête finale dans #595. Revue humaine nécessaire.
  Le test libSQL utilise un fichier local. Mesures réseau et échange vocal réel
  restent distincts des vérifications automatiques.

### Reprise après dea6a7b — interruption et données illisibles

Base main 35da837 (#594 fusionnée). Aucune revue ni commentaire sur les sept
PR suivantes au dernier relevé. Les contrôles GitHub sont réussis sur les
versions indiquées. Aucune fusion ni opération de production dans cette reprise.

| PR ouverte | Branche et commit vérifiés | Preuve |
|---|---|---|
| #595 | finish/step-3-autobiographical-memory dea6a7b | 1 914 tests Python, 46 sous-tests et 16 JS. CI 49622256393 et 49622259846 |
| #593 | finish/latency-and-evidence 8c0c226 | Préparation Live et CI réussies |
| #597 | finish/step-2-evidence-json-integrity c6d3228 | Contrôles qualité, stockage et intégrité cognitive réussis |
| #596 | finish/decision-recall-integrity 39fe286 | Décisions après redémarrage, CI réussie |
| #598 | finish/spatial-consent-integrity bc2c1f4 | Consentement GPS vérifié en lecture et écriture. 1 903 tests Python |
| #599 | finish/perception-source-integrity 0edbea9 | 12 régressions initiales puis 5 cas de reprise et de preuves ambiguës corrigés. 1 917 tests Python |
| #600 | finish/vocabulary-correction-integrity f51ab29 | 5 régressions corrigées. Historique atomique libSQL, 1 902 tests Python et 19 JS |

Intégration temporaire des sept versions sur l’arbre Git
da19b2b62e50656b415f4524f9ed4d7ffbf1603e. Compilation, 1 983 tests backend,
46 sous-tests et 19 JS réussis. Parcours HTTP local sur deux démarrages du
serveur avec le même fichier SQLite. Cinq niveaux, refus de modification par
progression, correction explicite conservée dans le contexte commun, ancien
sens dans l’historique uniquement. /ready, /health et integrity_check réussis.

Depuis ce relevé, trois échecs reproduits puis corrigés sur #595. Une page
entière de tâches invalides bloquait les tours suivants. Un propriétaire
accentué pouvait interrompre le démarrage. Un curseur hors plage provoquait
une erreur du pilote. Les lignes invalides restent intactes et comptées en
attente, à diagnostiquer séparément sans réinitialisation. Sortie 0 pour
`python -m pytest -q backend/tests/test_{conversation*,memory_integration,libsql_adapter,outbox*,live_storage_round_trips}.py`
(113 réussis). Consulter #595 pour le SHA et la suite finale.

Reprise suivante — synchroniser main et les sept têtes, lire les revues,
corriger toute divergence. Revue humaine obligatoire sur #595. Mesurer le
rappel rare et fréquent sur Turso isolé, puis vérifier le rappel vocal réel
sur plusieurs jours. Les preuves libSQL locales ne mesurent pas la latence réseau.

### Recherche fréquente sur libSQL local

- Sur 4934a25, compilation et suites complètes réussies (1 917 tests backend,
  46 sous-tests et 16 JS). Arbre temporaire d2289dfa51559ee1e4434a271455d35cbe67761d
  avec les six autres têtes ci-dessus, 1 986 tests, 46 sous-tests et 19 JS.
  Deux démarrages du serveur, propriétaire accentué, 501 tâches illisibles
  préservées, une tâche valide traitée. Intégrité SQLite confirmée.
- Sur 6 100 messages, le mot « journal » demandait 22 appels SQL et la
  relecture de 6 099 sources. Classement par page avant validation des
  candidats, avec seuil calculé uniquement sur des sources vérifiées.
  Pour dix résultats dans ce cas, au plus 7 appels et 20 sources relues.
  Les pages d’événements restent parcourues en totalité. Cas supplémentaires
  avec 900 sources modifiées et meilleure réponse sur la page la plus ancienne.
- Sortie 0 pour `python -m pytest -q backend/tests/test_{*autobiographical*,live_storage_round_trips}.py`
  (89 tests). Comparaison locale à 4934a25 sur 4 387 tours synthétiques
  avec dates et contenus altérés, graine 920, huit recherches et six limites.
  Les 48 résultats complets, ordre et contexte compris, sont identiques.
  Suite complète du commit proposé et contrôles sur la PR #595.
