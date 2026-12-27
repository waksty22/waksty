# CEUI • Contrôles de la PR 676

Référence de départ [ff79b163](https://github.com/waksty22/waksty/commit/ff79b163a1303daf71a31a204c0414530af08930), [CI initiale](https://github.com/waksty22/waksty/actions/runs/52128048307). Les quarante codes ci-dessous appartiennent à cette mission, indépendamment du registre normal et de la grille corrective précédente. Les numéros de la dernière colonne désignent les essais dans Mes essais.

Deux jalons de même poids par ligne. Le premier vaut 50 points pour le mécanisme intégré et au moins un contrôle ciblé reproductible. Les 50 points suivants exigent les cas limites du périmètre indiqué et la non-régression. Un résultat sur stimuli synthétiques reste une preuve logicielle. La note de H4 ne vaut 100 que sur le SHA vert des deux candidats et des suites complètes locales. Si l'un manque, compter 50. H5 reste à 50 avant publication vérifiée. Le score est une moyenne de ces jalons, sans valeur de probabilité ni de mesure des aptitudes humaines.

Les noms abrégés renvoient à `backend/tests/test_accelerated_<nom>.py`, sauf chemin explicite. Tous les contrôles exigent un succès. Les chiffres de vision proviennent d’images de synthèse. Aucune case humaine cochée.

| ID | Périmètre logiciel | Points | Contrôle et résultat technique | Limite et essai réel |
|---|---|---:|---|---|
| A1 | Reformulation | 100 | dialogue_plan, interrogation inversée et hésitation | Noms inédits, 1–2 |
| A2 | Questions imbriquées | 50 | navigation, double relation et borne interne | Syntaxe libre encore limitée, 33 |
| A3 | Sujet implicite | 100 | navigation, reprise après leçon et rupture de sujet | Curseur récent, 33 |
| A4 | Alternance des canaux | 100 | december et navigation, même liste chat et voix simulée | Voix réelle, 10–11 |
| A5 | Généralisation linguistique | 50 | composed, termes inventés et négations | Grammaire bornée, 33 |
| B1 | Parcours bidirectionnel | 100 | navigation, deux places dans chaque sens | Vérifier les extrémités, 33 |
| B2 | Chaînes de relations | 100 | test_sequence_questions.py, chaque étape contrôlée | Six opérations au plus, 33 |
| B3 | Rangs | 100 | navigation, rang numérique et ordinal composé | Listes de 32 éléments au plus, 33 |
| B4 | Listes concurrentes | 100 | test_sequence_questions.py, ancre commune refusée | Préciser le titre, 33 |
| B5 | Rappel et interruption | 100 | dialogue_plan et recovery, reprise contrôlée et base rouverte | Contexte bref, 13 et 32 |
| C1 | Segmentation sur fond irrégulier | 50 | optics, 23 projections inédites, 23 fonds vides refusés | Masque incertain en scène encombrée, 5 |
| C2 | Contour et proportions | 100 | projective, changement de pose et négatifs | Comparer les contours, 4 |
| C3 | Couleurs, motifs et texture | 100 | optics et visual_detail, 315 et 320 valeurs compatibles | Marques fines, 6 |
| C4 | Ombres et reflets | 50 | clutter et optics, 16 propositions sur 23 avec variations combinées | Reflets très marqués, 26 |
| C5 | Plusieurs régions | 100 | scene_context, sélection d’un voisin et refus de fusion | Objets séparés, 6 |
| D1 | Acquisition multivue | 100 | live_views, trois vues et un seul nom | Tourner lentement, 3 |
| D2 | Liaison des vues | 100 | inventory, deux vues sous le même nom | Contrôler le compteur, 3 |
| D3 | Qualité | 50 | optics, flou fort rejeté sans écriture partielle, doublons dans december | Flou directionnel et substitution de même couleur, 4 |
| D4 | Conservation | 100 | inventory, deux vues après restauration puis une puis zéro | Stockage PC, 13 et 32 |
| D5 | Démonstration unique | 100 | shared_perception, inconnu puis rappel par la même mémoire | Leçon explicite, 3 |
| E1 | Orientation inédite | 50 | optics, 16/23 contre 12/23, sept abstentions | Surfaces jamais montrées, 4 |
| E2 | Distance | 100 | visual_detail, échelle 0,73 et taille initiale | Rapprocher si trop petit, 5 |
| E3 | Environnement variable | 50 | optics, même vue soumise au bruit, fond, éclairage, masque | Pertes combinées, 5 et 26 |
| E4 | Rappel différé | 100 | inventory, caméra puis deuxième objet, export, reprise et rappel des deux vues | Contrôler la même mémoire, 12–13 |
| E5 | Objets voisins | 100 | optics, 0 proposition sur 46 variantes et 23 fonds vides, multiview refuse deux étiquettes | Comparer deux exemplaires, 6–7 |
| F1 | Interruptions | 100 | brain_voice et voice_receipt, fin sans validation et reçu perdu | Couper la liaison, 19 |
| F2 | Transcription | 100 | brain_voice, fragments tardifs et absence de fin | Pas de leçon tronquée, 19 |
| F3 | Audio absent | 100 | conversation, SDK hors ligne, PCM exact ou texte sur silence | Sortie audible, 10 et 34 |
| F4 | Synchronisation | 100 | live_views et written_camera, vue figée et décision finale | Déplacer entre les tours, 10–12 |
| F5 | Latence | 50 | timing et banc visuel, fond vide médian 154 à 5 ms environ | Variabilité des scènes, débit et restitution, 20 |
| G1 | Leçon faciale | 100 | volunteers, trois prises atomiques et double consentement | Volontaire seul, 8 |
| G2 | Comparaison faciale | 50 | test_volunteer_features.py, cinq poses dessinées et cinq négatifs | Inclinaison dans le plan, profils et expressions à éprouver, 27 |
| G3 | Référence vocale | 100 | volunteers, changement de phrase et bruit, ancien format | Micro réel, 9 |
| G4 | Comparaisons supervisées | 100 | volunteers, accord des deux références exigé, ambiguïté refusée | Comparaison ciblée uniquement, 28 et 36 |
| G5 | Coffre privé | 100 | recovery, archive et volunteers, révocation concurrente et exclusion des archives | Tester le retrait, 8–9 |
| H1 | Mécanismes communs | 50 | compare_recipe_profiles.py, candidat normal 14a926de, même parcours inversé | 16 fichiers diffèrent de main, orchestration distincte, 22 |
| H2 | Isolement | 100 | optics, noms distincts pour une même signature sur deux bases | Vérifier les deux sessions, 21 |
| H3 | Sauvegarde et reprise | 100 | archive et recovery, copie WAL, refus des archives invalides | Destination neuve, 32 |
| H4 | Non-régression | 100 | Condition de CI exacte ci-dessus, voir les contrôles liés | Aucun verdict humain requis |
| H5 | Livraison | 50 | verify_recipe_package.py et verify_accelerated_browser.py, lancement isolé | Render non vérifié, matériel physique, 35 |

## Preuves et reprise

Consulter les [contrôles CEUI](https://github.com/waksty22/waksty/pull/676/checks) et [normaux](https://github.com/waksty22/waksty/pull/672/checks) sur les têtes indiquées dans chaque PR. Les résultats des suites, les durées et les SHA figés sont joints au bilan de livraison. Les 36 scénarios gardent leurs identifiants. Commencer par 1, 2, 33, 3 à 7, 12, 13 et 32. Ne pas lancer Gemini sans autorisation. Le suivi longitudinal G4 de Chappie normal est distinct du G4 de ce tableau.

Pour reproduire depuis la racine avec les dépendances des tests et de la recette, NumPy et OpenCV inclus, sans identifiants de production et dans un dossier de données temporaire, exécuter les contrôles suivants.

```sh
python -m compileall -q backend
python -m pytest -q -rs backend/tests
node --test backend/tests-js/*.test.mjs
python backend/scripts/compare_recipe_profiles.py
python backend/scripts/compare_recipe_profiles.py --normal 14a926de9bd8232ae4238b6395d08d2c7f83bec7
python backend/scripts/verify_accelerated_browser.py
python backend/scripts/package_recipe.py CEUI.zip --normal-candidate 14a926de9bd8232ae4238b6395d08d2c7f83bec7
python backend/scripts/verify_recipe_package.py CEUI.zip "$(git rev-parse HEAD)"
```

En hébergement, confirmer le service isolé, son quota, sa branche et son déclencheur avant fusion. Conserver l’identifiant du déploiement fonctionnel, son SHA et les réglages non secrets. Exporter le journal puis l’archive chiffrée, restaurer sur PC neuf, comparer les vues, le vocabulaire et les essais. L’export exclut les références privées. Une restauration locale ne réinjecte rien dans Render. Suspendre la bascule si des acquis risquent d’être perdus. Après fusion et CI du SHA correspondant, vérifier le service, GET /healthz à 204, X-Recipe-Commit, /recipe, les accès protégés et les journaux. En cas d’écart, revenir au déploiement conservé et contrôler à nouveau la mémoire séparément.
