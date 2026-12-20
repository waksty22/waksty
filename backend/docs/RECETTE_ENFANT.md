# Recette enfant et comparaison avec le profil normal

## Reprise vérifiable

La base de recette est la fusion `0f521aae` de [#660](https://github.com/waksty22/waksty/pull/660).
Elle inclut [#659](https://github.com/waksty22/waksty/pull/659), fusionnée sur la branche intermédiaire en `bba0aea3`.
La CI [caméra](https://github.com/waksty22/waksty/actions/runs/50471768054) a validé
`aa37e485`. La CI [transcriptions](https://github.com/waksty22/waksty/actions/runs/50625178584)
a validé `1dfa4d51`. Les archives locales ont passé respectivement 2 441 et 2 445 tests
Python, 59 sous-tests et 42 tests JS. Le contrôle [après fusion](https://github.com/waksty22/waksty/actions/runs/50625572927) est vert.
Le centre et le journal ont été ajoutés dans `599b506b`, le dialogue et les contrôles de perception dans `59b44a59`.
Retrouver les preuves finales dans la CI de la PR qui contient ces commits. La branche de destination est
`work/accelerated-validation-diagnostics`. Vérifier séparément la prévisualisation et Render.

Le registre **main** à `be08f43a` donne 42/50 (84,0 %) et 74/84 (88,1 %).
Le registre de recette compte déjà le chronométrage isolé B3, soit 75/84 (89,3 %).
La [PR #661](https://github.com/waksty22/waksty/pull/661) propose ce rattachement sur main.
Ne pas compter deux fois la même preuve. Aucune coche humaine ou donnée personnelle ne se transfère.

## Couverture des 22 scénarios demandés

L’estimation initiale de 64,0 % ne définissait aucun dénominateur technique.
L’indicateur ci-dessous mesure seulement les scénarios avec un exercice automatisé reproductible,
même si certains n’ont qu’une couverture partielle. Les numéros reprennent la campagne demandée.
Chaque numéro appartient à une seule ligne, à l’exception de la dernière qui suit séparément les essais humains.
Les fichiers cités sont sous `backend/tests/test_accelerated_*.py`. Les durées de mise au point
restantes ne sont pas connues. Les créneaux sont des estimations pour une première recette, hors correction.

| Domaine | Exercices automatisés | Preuve et portée | Reste à vérifier | Créneau |
|---|---|---|---|---|
| Cerveau accéléré | 1/3 · 33,3 % | 16, déduction spatiale dans shared_perception | 17 émotions et 18 initiative dans le parcours accéléré | durée indéterminée |
| Mémoire et associations | 3/3 · 100,0 % | 13, 14, 21 dans recipe_api, shared_perception et validation | reprise sur appareil et stockage Render | 15 min |
| Apprentissage immédiat | 2/2 · 100,0 % | 1, 15 dans shared_perception, permission préalable | autres formulations françaises | 10 min |
| Chat écrit | 2/2 · 100,0 % | 2, 12 dans shared_perception, unified_teaching et written_camera | clavier Android, correction et historique | 10 min |
| Voix et communication | 3/4 · 75,0 % | 10, 11, 19 dans brain_voice, shared_perception, conversation | 20 chronométrage complet, coupure, parole audible | 20 min avec quota |
| Vision | 5/5 · 100,0 % | 3 à 7 dans shared_perception, live_contour_lesson et natural_segmentation, vues synthétiques | vraie rotation 3D, environnements variés, objets multiples et catégories | 20 min |
| Visage | 0/1 · 0,0 % | 8 incomplet, contrôles de consentement et extraction simulée | correspondance sur volontaires, révocation | 10 min avec accords |
| Locuteur | 0/1 · 0,0 % | 9 incomplet, signaux synthétiques et révocation dans conversation | voix distinctes et phrases différentes | 10 min avec accords |
| Compatibilité | 1/1 · 100,0 % | 22, deux mécanismes exercés dans shared_perception | vérifier les autres modules et versions déployées | durée indéterminée |
| Recette réelle | 0/22 · 0,0 % | aucune preuve humaine attribuée à ce lot | observations sur appareils et durée G4 | 14 jours révolus au minimum pour G4 |

Total des exercices hors ligne **17/22 (77,3 %)**. Ce rapport ne mesure ni la finition du produit ni le taux de réussite sur appareil.

## Matrice et limites de transfert

Le centre affiche les 50 critères de `chappie_objectifs.json`, leur exercice, leurs tests,
les références du logiciel normal et les diagnostics de `scripts/accelerated_protocols.py`.
Une ligne « Bloqué » signale un module indisponible ou à tester sur une copie externe.
Le résultat humain est déclaratif. Un succès de recette ne valide jamais le critère complet.
Comparer la version, les sources et les paramètres des deux profils avant toute décision.

| Domaine | Comparaison au logiciel normal | Limite |
|---|---|---|
| A | instantané cognition.shared_brain utilisé par la recette | cycle et reprise complets à comparer |
| B | écritures memory.episodic_memory et synchronisation autobiographique | SQLite par espace, aucune preuve Turso en recette |
| C | même record_confirmed_turn_learning, sens identique, niveaux différents vérifiés | avance explicite jusqu’à usable en recette uniquement |
| D | transport et décisions accelerated_stream propres à la recette | aucun transfert de performance |
| E | même recognize_shape sur états préparés indépendamment, rejet autre propriétaire | shape_memory diffère de main, le filtrage couleur exige de vraies mesures de surface |
| F | learning.object_learning et world.world_model, propriétés historisées | interprétation du français et inversion spatiale propres à la recette |
| G | observer le profil normal avec observe_g4_longitudinal | observation longitudinale distincte |
| H | reprendre les tests d’autonomie du registre normal | aucune équivalence des initiatives démontrée |
| I | parcours Chromium isolé, micro, caméra et fournisseur simulés | refaire les contrôles sur chaque interface |

## Essais Android et Windows

1. Vérifier le SHA dans le centre et la réponse de santé du service de test. Utiliser uniquement une clé de recette, jamais une clé Gemini. Sur PC et Android USB suivre [le guide](ACCELERATED_VALIDATION.md). Dans le navigateur, ouvrir **Centre de validation**, choisir l’étape puis l’objectif. Sur l’hébergement temporaire, exporter le journal avant tout redémarrage. Sur PC réutiliser le même dossier privé.
2. Cocher **Apprendre dès la première explication** à la connexion avec des exemples fictifs. Dire son prénom puis demander de le rappeler autrement. Proposer un autre nom et refuser le changement. Vérifier que le premier reste. Donner une définition inédite, vérifier le sens dans Mémoire et corriger. Actualiser puis rouvrir.
3. Activer la caméra. Centrer une chaussure seule sur fond contrasté. Écrire « Ça, c’est une chaussure ». Après la réponse, retirer l’objet, interroger avec un fond vide puis représenter l’objet de profil, plus loin et tourné. Vérifier la ressemblance ou l’abstention. Essayer un objet ressemblant et une seconde paire. Une correspondance de forme ne prouve ni identité ni catégorie.
4. Nommer un deuxième objet. Indiquer « La couleur du premiernom est indigo », « Le premiernom sert à ranger », puis la couleur du second. Remplacer les noms par ceux enseignés. Demander une comparaison, situer le premier à gauche du second et demander la position du second. Pour corriger explicitement, écrire « La couleur du premiernom est ocre au lieu de indigo ». Vérifier le rappel.
5. Avec autorisation et quota, activer Gemini. Alterner oral et écrit. Garder la vue stable jusqu’à la fin de parole, changer ensuite d’objet. Seule la vue récente de fin de parole doit servir. Parler en phrases courtes. Si la limite interrompt la parole, aucun apprentissage ne doit suivre. Vérifier ensuite une coupure réseau, l’arrêt du micro, la reprise manuelle et les doublons. Ne pas relancer un tour payé sans vérifier son état.
6. Si activée, la comparaison volontaire nécessite les deux accords à chaque capture. Commencer sans accord pour vérifier le refus. Avec consentement, comparer le même participant puis révoquer. Tester un inconnu uniquement avec son propre accord. Ne jamais collecter de média pour le journal. Ce mécanisme temporaire ne valide pas l’identification durable.
7. Tester clavier, focus, brouillon et annonces avec TalkBack puis Narrateur. Pour G4, I6 et les tests du logiciel normal suivre [la recette dédiée](RECETTE_AVANT_ROBOT.md) sur copie isolée. Indiquer le vrai SHA externe lors de la saisie.
8. Dans **Durées du dernier tour**, relever la référence, les durées disponibles et le premier son réellement entendu séparément. Le compteur de lecture est une programmation. Les temps de décision incluent les accès en base et peuvent se chevaucher avec la vision. En cas d’échec, consulter l’état caméra et micro, le quota, les événements serveur `Recipe vision` et le motif `voice not played`. Enregistrer le résultat structuré puis exporter. Ne joindre aucun secret, contenu d’échange, image, son ou profil.

Avant publication, contrôler les minutes et l’auto-déploiement du seul service chappie-recette-mobile,
la CI du SHA candidat et le retour possible à la dernière version de test vérifiée. Après publication,
contrôler le SHA Render, le statut 204 de /healthz et la page /recipe. Garder chappie-chub hors de cette opération.

## Suite du lot #662

La [PR #662](https://github.com/waksty22/waksty/pull/662) est intégrée sur
`5ec4895d8550a72f0e88cd0f7bc6f32a5180f4e5`. La [CI de la tête](https://github.com/waksty22/waksty/actions/runs/50626279699)
`87c6f92900053174ac6694bbb8c40b8a067bbea0` et le [contrôle de fusion](https://github.com/waksty22/waksty/actions/runs/50626674253)
sont verts. L’archive de la tête passe 2 454 tests Python, 59 sous-tests et 42 tests JS.
Le paquet local passe 118 tests ciblés. Deux processus successifs ont retrouvé le prénom
fictif et le journal. Chromium Linux a vérifié l’absence de débordement à 320, 390 et 1 366 px.
Le service Render, les appareils et la voix réelle ne sont pas attestés.

### E3 et comparaison volontaire

Dans **Outils de test**, choisir **Apprendre un son**. Sur un autre appareil, jouer à
volume modéré une tonalité stable sans voix. Donner un nom fictif, autoriser l’extrait
puis cliquer sur **Écouter et apprendre**. Arrêter la tonalité après l’acceptation.
Répéter avec **Reconnaître le son** puis changer franchement de hauteur. Attendre
une ressemblance puis une abstention. Demander dans le chat « Quels sons connais-tu ? ».
Comparer avec la recette normale de tonalités sans partager de base. Le test
`test_accelerated_tones.py` vérifie le même appel à `learning.tones.recognize_tone`,
la concurrence, les refus et la réouverture. Seules les tonalités stables sont couvertes.
Un bruit quotidien complexe ou une identité vocale requiert un autre mécanisme.

Pour E2, le pseudonyme est facultatif. Il reste dans l’onglet et est séparé par
modalité. Après une ressemblance, vérifier le profil comparé puis révoquer.
Un pseudonyme identique ne suffit jamais à fusionner deux identités. N’exporter
aucun média. La validation humaine et le transfert restent ouverts.
