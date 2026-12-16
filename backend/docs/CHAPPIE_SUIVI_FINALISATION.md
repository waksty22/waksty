# Suivi unique — finalisation avant robot
État initial vérifié le 15 décembre 2026. Production Render: 9ea4ce1e0967ceeb9dfc48ad50200ee33af680ed (#590), live. PR #591 et #592 fusionnées; production #592 en déploiement lors du dernier contrôle.
## Méthode
Chaque critère reçoit D (développé), A (preuve automatisée), R (preuve réelle) ou ? (preuve à retrouver). Un critère logiciel est clôturé sur preuve A suffisante; les critères humains sont suivis séparément. Pourcentage mesurable = critères logiciels clôturés / critères logiciels définis, pondération égale, uniquement après inventaire exhaustif et vérification des preuves. Les anciens scores ci-dessous sont des estimations historiques, pas des mesures. Ne pas les augmenter sans preuve. Le robot physique est exclu.
| Étape | Estimation historique | Critères logiciels à clôturer / preuves à retrouver | Validation humaine |
|---|---:|---|---|
| 1 Fluidité | 58% | fin audio, latence post-parole, charge, reprise fournisseur, accès mémoire bornés; #589/#590 CI verte | conversation multi-tours réelle |
| 2 Architecture | 93% | cycle sept étapes, concurrence, reprise, cohérence Chat/Live/vision; matrice historique #404/#407/#409/#411/#447; #591 validée automatiquement | parcours multimodal réel |
| 3 Mémoire | 88% | provenance, rappel initial, consolidation, isolation, reprise, restauration; #591 batch validé automatiquement | rappel sur plusieurs jours |
| 4 Stockage | 91% | transactions, sauvegarde chiffrée, restauration isolée, alertes; #590 storage CI verte | autorisation si archive réelle nécessaire |
| 5 Langage | 87% | exposition distincte de maîtrise, apprentissage supervisé, partage, reprise | enseignement réel |
| 6 Vision/audition | 76% | provenance, fraîcheur, fusion, consentement, absence de promotion automatique | caméra et micro |
| 7 Monde | 79% | objets, lieux, causalité, expériences contradictoires, reprise; #591 incertitude validée automatiquement | observations réelles |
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
- [PR #591](https://github.com/waksty22/waksty/pull/591) : prévalidation cycle, batch mémoire, incertitude causale, tests; fusionnée, contrôles post-fusion qualité 49584978092 et stockage 49584978212 réussis.
- [PR #592](https://github.com/waksty22/waksty/pull/592) : doute cohérent, preuves inconnues, CI 49585329701 réussie sur 09d741c0; fusion 64a75cee.
## Reprise
1. Vérifier le déploiement et les contrôles post-fusion #592; mesurer le chemin critique Live sans appels payants.
2. En parallèle, clôturer critères indépendants avec preuve de test exacte; priorité latence et étapes 2/3/7/8. Ne pas répéter les audits acquis.
3. Décomposer chaque ligne en critères atomiques identifiés, enregistrer test/commit/résultat et calculer les scores mesurables. Conserver les preuves historiques sans les présenter comme nouvelles.
4. Aucun changement direct des données de production, aucun appel Gemini payant ni abonnement supplémentaire. Déploiements groupés. Les essais humains restent distincts.
