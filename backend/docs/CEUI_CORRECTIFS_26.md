# Recette corrective du 26 décembre 2026

Point de départ vérifié sur la fusion #674 (3b888903). Les retours humains portent sur cette version antérieure. Le journal de 36 essais reste intact. Ces identifiants correctifs sont distincts des objectifs du registre de Chappie normal.

| ID | Capacité | Contrôle à reproduire | Jalons | Résultat et réserve | Preuve dans backend/tests |
|---|---|---|---|---|---|
| A1 | Intentions combinées | Présentation et question réciproque | 50,0 % | Actes ordonnés et transaction commune jusqu’à six segments. Confirmation séparée des modifications sensibles. Les tâches visuelles combinées ne sont pas toutes décomposées. | `test_accelerated_dialogue_plan.py` |
| A2 | Paraphrases | Formulations inconnues et accents | 50,0 % | Question indirecte, registre familier, possessif, hésitation et transcription imparfaite. La grammaire reste bornée. | `test_accelerated_dialogue_plan.py` |
| A3 | Références | Pronoms et changement de sujet | 50,0 % | Sujet de liste, objet récent, rôles et sujet interrompu. Les tiers sans antécédent identifiable exigent une précision. | `test_accelerated_dialogue_plan.py` |
| A4 | Actes de langage | Question, correction et assertion | 100,0 % | Leçon, question, correction et refus d’une liste contradictoire. | `test_accelerated_december.py` |
| A5 | Mots grammaticaux | Déictique sans acquisition lexicale | 100,0 % | Pointage et articles sans entrée lexicale automatique. | `test_accelerated_december.py` |
| B1 | Identité initiale | Chappie sans surnom | 100,0 % | Nom configuré distinct du surnom appris. | `test_accelerated_december.py` |
| B2 | Rôles | Interlocuteur, assistant et tiers | 100,0 % | Séparation des rôles et confirmation des changements de nom. | `test_accelerated_december.py` |
| B3 | Ellipses | Et toi, lequel, pourquoi | 100,0 % | Avant, après, autre, source et date à partir de la liste, de l’identité ou de la règle. Clarification après changement de sujet ou ambiguïté. | `test_accelerated_dialogue_plan.py` |
| B4 | Continuité | Alternance oral et écrit | 100,0 % | Curseur transactionnel intercanal, expiration et annulation testées. | `test_accelerated_december.py` |
| C1 | Énumération | Liste arbitraire en une leçon | 100,0 % | Énumération nommée ou rattachée, mémoire initialement vide. | `test_accelerated_december.py` |
| C2 | Catégories | Appartenance directe et indirecte | 100,0 % | Appartenance et sous-catégories explicites, sans ajout de connaissances externes. | `test_accelerated_december.py` |
| C3 | Séquence | Rang et voisins | 100,0 % | Position et voisins avant ou après, même après restauration. | `test_accelerated_december.py` |
| C4 | Correction | Conflit et rectification explicite | 100,0 % | Correction supervisée, conflit, répétition et ancien ordre invalidé. | `test_accelerated_december.py` |
| C5 | Réutilisation | Reprise après restauration | 50,0 % | Ordre, appartenance et chaînes causales enseignées. Arrêt sur boucle et embranchement. Les conditions implicites et le transfert libre restent partiels. | `test_accelerated_dialogue_plan.py` |
| D1 | Résolution | Taille, coût et ancien format | 100,0 % | Plafond 192, économie 128, mémoire historique normalisée. | `test_accelerated_december.py` |
| D2 | Détourage | Bord à plusieurs couleurs | 50,0 % | Motifs périodiques et support contrasté sur un bord. Les fonds irréguliers et certains reflets ne sont pas résolus. | `test_accelerated_scene_context.py` |
| D3 | Régions | Plusieurs cibles et ambiguïté | 100,0 % | Deux zones séparées et abstention si deux cibles de même couleur. | `test_accelerated_december.py` |
| D4 | Descripteurs | Motifs, textures et proportions | 100,0 % | Contraste radial et marques colorées en complément du contour. | `test_accelerated_shared_perception.py` |
| D5 | Langage visuel | Couleur, côté et incertitude | 50,0 % | Taille projetée, déplacement relatif entre deux captures et position enseignée. Un support est un indice sans certitude de prise en main. Aucune mesure de profondeur. | `test_accelerated_scene_context.py` |
| E1 | Multivue | Sélection, diversité et annulation | 100,0 % | Vues explicites, filtrage et suppression individuels. Une vue si une seule est utile. | `test_accelerated_live_contour_lesson.py` |
| E2 | Orientation | Rotation et projection | 50,0 % | Projection de deux faces, cinq orientations réservées au test après trois vues. Les faces masquées sans référence restent inconnues. | `test_accelerated_scene_context.py` |
| E3 | Environnement | Échelle, luminosité et fond | 50,0 % | Angle, échelle, occultation légère et lumière combinés. Les coupures du contour restent parfois classées comme plusieurs objets. | `test_accelerated_scene_context.py` |
| E4 | Discrimination | Contre-exemples et abstentions | 100,0 % | Veto sur dispersion de marques, signatures antérieures lisibles, rejet des motifs différents et refus de trancher entre ressemblances concurrentes. Aucune identité certaine. | `test_accelerated_scene_context.py` |
| F1 | Secours vocal | Silence et interruption | 100,0 % | Lecture authentifiée du reçu en cas de perte après transaction. Avant transcription, aucune écriture ni répétition automatique. Reprise manuelle par écrit si le reçu manque. | `test_accelerated_voice_receipt.py` |
| F2 | Transcription | Fragment tardif et absence de texte | 100,0 % | Pas de leçon sur fragment explicitement incomplet. Récupération manuelle. | `test_accelerated_december.py` |
| F3 | Synchronisation | Tour, caméra et intention | 100,0 % | Ancrage du tour testé avec et sans caméra. Décision locale vérifiée. | `test_accelerated_live_contour_lesson.py` |
| F4 | Temps | Mesures par composant sans fournisseur réel | 100,0 % | Mesures distinctes de la planification et de l’inférence. Suppression de la lecture intégrale du contexte en présence d’une décision locale. Chronométrage hors ligne, audition à mesurer séparément. | `test_accelerated_timing.py` |
| G1 | Mécanismes communs | Comparer les candidats et main séparément | 50,0 % | Même moteur sur les candidats, déductions consultables dans le profil progressif après consolidation. Treize fichiers diffèrent de main. Les orchestrations restent distinctes. | `test_accelerated_dialogue_plan.py` |
| G2 | Régressions | Rejeu du 26 et variantes | 100,0 % | Rejeu des anomalies et variantes inédites, avec articles synthétiques. | `test_accelerated_december.py` |
| G3 | Livraison | Sécurité, persistance, CI et publication | 50,0 % | Restauration indépendante, reprise du journal et confidentialité vérifiées localement. Mémoire active, quotas, retour arrière et déploiement Render non vérifiés. | `test_accelerated_archive.py` |

## Lecture de la grille

Chaque objectif reçoit un point pour une capacité exercée et un second pour la contre-épreuve du périmètre indiqué sans limite logicielle majeure connue. Total de 50/60, soit 83,3 % sur cette grille corrective. Une ligne à 50 % est partielle. Une ligne à 100 % concerne uniquement les cas logiciels décrits. Toutes les mesures de vision et de voix de ce lot sont synthétiques. F4 s’appuie aussi sur les mesures du banc et du navigateur. Les CI finales sont à vérifier sur la tête exacte de la PR #675.

## Point de reprise

La PR #675 conserve les travaux récupérés en 4966cf27. La première CI a révélé trois régressions de contrat caméra et parole, corrigées en ee8a47ae. La CI de ce correctif et celle de df283699 sont vertes. Le suivi du rang et la correction progressive sont en 4ede38af. Le candidat normal correspondant est 575d9fb8, non fusionné. Les 44 contrôles locaux de parole, dialogue et cadrage passent avant conditionnement. Voir les contre-épreuves dans ESSAIS-ANDROID.md. Ne jamais déployer avant contrôle des quotas, du retour arrière et de la conservation des données actives.

## Vérification des quatorze lignes initialement partielles

Départ sur 887b4bbc, avec 16 lignes complètes et 14 partielles. Les quatre seconds jalons ajoutés concernent seulement le logiciel dans le périmètre défini. Il reste 10 lignes partielles. Aucun résultat humain transféré ni aucune modification du registre normal.

- **Dialogue** — a97cfdb2, 50ffaaab, d055709a et 5ccf40b4. Les sources ne sont rappelées que depuis les traces enseignées. Les 63 contrôles ciblés de ce lot ont réussi, puis 68 avec la priorité du sujet courant sur le tour précédent pour les questions elliptiques. L’extension du contexte en écriture provoquait une leçon ambiguë dans le test de péremption. Le correctif limite l’extension à la lecture des propriétés.
- **Scènes** — 04580808 et d055709a. Les cinq projections de contrôle donnent cinq propositions correctes et les cinq motifs modifiés aucune. Une silhouette détachée de son support, deux candidats et un panoramique ne suffisent pas à établir un déplacement unique. Voir aussi `test_scene_context.py`.
- **Voix** — 9fcd08fe. La perte de l’accusé après validation a été simulée dans Chromium. Le serveur ne reçoit pas une seconde leçon. Les demandes concurrentes de reçu, l’accès refusé et le changement de mémoire entre deux requêtes sont testés. Les 100 tours WebSocket locaux sur 5ccf40b4 ont donné une médiane de 8,95 ms et un p95 de 13,20 ms de la fin d’envoi à la réponse complète, contre 10,90 et 14,80 ms sur 887b4bbc. Le fournisseur simulé ne mesure aucun délai réel de Gemini. Les durées SQL et les opérations imbriquées ne doivent pas être additionnées.
- **Candidat normal** — c63a8945 sur la PR #672. 2 359 tests Python et 59 sous-tests locaux, 42 tests JS. Les tests de parité supplémentaires sont dans `test_dialogue_plan.py`. Le serveur normal ne propose une déduction d’ordre qu’après deux observations distinctes. Les connaissances de recette ne sont jamais copiées. Comparer les sources avec `python backend/scripts/compare_recipe_profiles.py` puis avec `--normal c63a89452f2790278cd171c373d5a18b8d864e63`.
- **Publication** — la PR #675 vise la branche de recette isolée. Contrôler sa CI exacte et la protection des données avant fusion. Conserver le service précédent, exporter le journal et l’archive chiffrée, restaurer sur une copie neuve et contrôler les acquis. Si l’état actif est irrécupérable, obtenir un nouvel accord avant tout remplacement. Contrôler ensuite le SHA de fusion, sa CI, le quota, le statut du service, `/healthz` (204), `X-Recipe-Commit`, `/recipe`, le journal et la mémoire. En cas d’écart, revenir au dernier déploiement vérifié sans écraser une base. Ne pas publier sur main.
