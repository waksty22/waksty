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

## Étape 2 — développement en cours, 15 décembre 2026
- Branche indépendante: `finish/step-2-evidence-json-integrity`,
  créée depuis main `35da83724d8950dd94782829bf04b5547efe04de`.
- `5d782e43537b272eb6377f26213fab32d477bb16`: lecture stricte
  des preuves JSON du cycle cognitif, rejet des clés dupliquées à tous
  niveaux (aucune ambiguïté sur une preuve durable).
- `ef28048d16a86197fdc8acaaa0c2f2e3a43206e5`: tests de
  corruption JSON et de relecture valide ajoutés.
- **Aucun run GitHub Actions push trouvé pour le SHA de test.** Ces tests
  restent à exécuter dans le dépôt et la suite de non-régression doit être
  validée avant toute PR ou annonce de clôture à 100 %.
- La valeur historique 93 % ne constitue pas une mesure actualisée.
- Reprise: exécuter les tests du module et les tests d'intégration du cycle
  sept étapes; corriger les échecs; ensuite traiter les critères d'intégration
  décision → résultat → réutilisation et reprise Chat/Live/vision encore
  non démontrés, sans toucher à la production.

### Renforcement du journal cognitif (même branche, tests non exécutés)
- `d2f5c137f84712cdc5d1dd9630c2b1b77163fe45`: refuse les
  événements hors ordre, le curseur incohérent et un cycle marqué terminé
  sans sept preuves.
- `911c6caf25a652f5ba806688a126806faecb53d0`: tests des
  trois corruptions et de leur refus lors de la reprise.
- `348fe4baa11a6bbd486493aa758f3334d24238d9`: scénario
  positif d'un cycle complet, relecture des sept étapes et replay idempotent.
- Tests non exécutés ici: aucune CI sur branche sans PR. Exécuter
  `pytest -q backend/tests/test_cognitive_cycle_evidence_json_integrity.py`
  et les tests existants du cycle avant toute PR globale.

### Contrôle de reprise sur version du journal
- `b887939d0b72aae18d36eaa99cd0401d4c7744da` refuse la lecture
  des journaux cognitifs persistés avec une version incompatible.
- `ceac1056ca2a3f33582f062d118eca5b324fb610` ajoute le test
  de lecture et replay refusés sur un ancien format.
- Comparaison GitHub: branche en avance de 9 commits sur main, aucun
  retard au moment de la vérification; pas de workflow Actions push pour
  `ceac1056ca2a3f33582f062d118eca5b324fb610`.
- Validation **non acquise** : tests non exécutés et acceptation
  bout-en-bout architecture cognitive Chat/Live/vision non démontrée.
- Ne pas créer de PR globale ni afficher 100 % avant preuve d'exécution.

### Cohérence des cycles en échec
- `e4e821ee60b36414ca9e88a0111a9575287f5690`: la lecture du journal
  rejette les métadonnées d'échec incohérentes avec le curseur.
- `2ddafae64b9284068b860dfd9e000e4509c8fb21`: scénarios de
  corruption de l'étape d'échec, raison vide, et échec légitime avant
  perception. Tests écrits, pas encore exécutés.
- L'accès réseau GitHub du conteneur de test a échoué (résolution DNS),
  et les connecteurs GitHub disponibles ne permettent pas de déclencher
  directement un workflow de test. Ne pas annoncer 100 % ni ouvrir de PR.

### CI réellement exécutée
- GitHub Actions run `49602404477`, SHA `10a8e84d68a4f024a87468fea8b1d13c7f9caca4`, **success**.
- Log du job `152749017316`: `16 passed in 0.12s` pour
  `backend/tests/test_cognitive_cycle_evidence_json_integrity.py`.
- `bfc9a64d73cb6f71709dee4720cd38e9a1e910ae`: étend le workflow
  aux tests existants `-k 'cognitive_cycle or chat_live_shared_learning'`.
  Le résultat de cette exécution élargie doit être vérifié avant clôture.

### CI élargie validée et validation globale lancée
- GitHub Actions run `49604767386`, SHA `2b942531a2e6b0213b79bbeaebec595252992014`, **success**.
- Log job `152757531659`: `18 passed` sur les tests nouveaux du journal,
  puis `116 passed, 1798 deselected, 2 warnings` sur le périmètre cognitif
  et apprentissage Chat/Live.
- `869661a8a279a3343e6fa88f16491454279e66b4`: ajoute la suite
  **complète** `python -m pytest -q backend/tests` au workflow, sans
  accès à la production. Résultat à confirmer avant clôture.

### Validation globale effective (étape 2, branche isolée)
- Run GitHub Actions `49605630098` sur SHA `39aa99b9830fed960b346fe9d8da1a6fcea0fa4e`: **success**.
- Log job `152760639745`: `1914 passed, 3 warnings, 46 subtests passed in 25.60s` pour la suite complète `backend/tests`.
- Cette preuve valide la non-régression du backend sur le SHA indiqué, **pas** la fin de l'intégration fonctionnelle ni un essai réel Gemini Live/vision.
- Restent avant clôture logicielle: prouver par scénarios exécutés le lien décision → résultat → réutilisation et les chemins Chat/Live/vision, reprise après interruption, isolation et absence de dépendance de latence aux écritures distantes. Aucun test sur production ni coût Gemini autorisé.

### Journal cognitif — reprise Codex après 9011465
- Run [49615670573](https://github.com/waksty22/waksty/actions/runs/49615670573)
  réussi sur 9011465, y compris la suite backend. Sept nouveaux scénarios
  échouaient ensuite sur la fermeture d’un journal endommagé ou la relecture
  d’une étape terminale avec un statut incompatible. Après correction,
  `python -m pytest -q backend/tests/test_cognitive_cycle*.py` donne 91 réussites
  (sortie 0, Python 3.11). Revoir les contrôles du dernier SHA avant fusion.
- Suivi parallèle sur main 35da837 : #595 (41a4c9c) quality et storage-tests
  réussis, revue humaine en attente. #593 (8c0c226) corrige le test dépendant
  de l’indentation et vérifie le thread de préparation Live. Suite locale
  complète réussie (1 896 tests Python, 46 sous-tests et 16 tests JS).
- Prochaine preuve fonctionnelle à compléter séparément : réutilisation
  d’une décision évaluée dans un nouveau tour après redémarrage. Conserver
  les mesures de latence distante et l’essai humain hors de ces résultats.

- Sur b9974f7, Python 3.11, sorties 0 pour `python -m compileall -q backend`,
  `python -m pytest -q backend/tests` (1 920 tests et 46 sous-tests) et
  `node --test backend/tests-js/*.test.mjs` (16 tests). La section de suivi
  est placée avant les références pour rester compatible avec #593 et #595.

### Reprise du journal Chat et Live après c6d3228

- Base 35da837 et huit PR inchangées au départ. Les contrôles précédents de
  #597 sont réussis. L’essai des décisions après reprise est dans #596.
- Cinq échecs reproduits puis corrigés. Un événement ignoré ne peut plus
  clore un cycle, et les sept preuves sont relues avant validation du lot
  libSQL. Le journal reste optionnel. Chat et Live attendent sa confirmation
  dans un thread distinct avec sa propre connexion.
- LibSQL local, nouveau cycle complet, 54 puis 9 appels à execute. Les
  transactions refusant SAVEPOINT conservent le préfixe validé après un
  échec. La transaction distante de l’appelant reste sous sa responsabilité.
  Pas de mesure de latence Turso sur le réseau.
- Sorties 0 de python -m pytest -q sur backend/tests/test_cognitive_cycle*.py
  et backend/tests/test_chat_live_shared_learning_e2e.py (126 tests), puis sur
  backend/tests/test_cognitive_cycle_libsql.py (6 tests dont deux nouveaux).
  Voir #597 pour la suite complète, le SHA et les contrôles de la branche.

### Synchronisation CI du 15 décembre 2026 — tête de l'étape 2
- Tête vérifiée avant cette mise à jour : `ed0de4b7e50aa1b432367eb4159443c49c038f3b`; base `main` : `35da83724d8950dd94782829bf04b5547efe04de`.
- GitHub Actions sur ce SHA : quality `49629535180` **success**, storage-tests `49629535069` **success**, validation ciblée du cycle `49629521910` **success**.
- PR [#597](https://github.com/waksty22/waksty/pull/597) : aucune revue enregistrée lors du contrôle. Ces succès sont des preuves de non-régression, pas une preuve de session Gemini Live réelle, de latence Turso distante ou de clôture à 100 %.
- La PR [#595](https://github.com/waksty22/waksty/pull/595) (mémoire) a également des contrôles quality/storage réussis sur `5f31c8e7f62167c648c8958ed712e529e5be08f6`, mais aucune revue enregistrée. Les modifications partagées à `backend/server.py` imposent une validation après intégration.
- **Prochaine action technique** : faire revoir les PR, puis intégrer par SHA figé et relancer les contrôles sur la combinaison finale. Aucun contournement de revue, aucun déploiement Render ni test Turso de production.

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
