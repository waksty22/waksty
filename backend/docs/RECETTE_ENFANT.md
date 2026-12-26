# Recette enfant et comparaison avec le profil normal

## Essais ciblés après les retours du mobile sur 8bed5469

Le candidat de [#666](https://github.com/waksty22/waksty/pull/666) complète le travail
de `319900d8`. Relever la version dans le centre, utiliser des mots fictifs et exporter
le journal avant tout changement de version. Cet export ne sauvegarde pas les acquis.
Le suivi [#637](https://github.com/waksty22/waksty/issues/637) identifie les exécutions.
Les résultats de l’ancienne version ne valent pas validation de ce candidat.

1. Activer la caméra. **Analyser le cadrage** doit indiquer la part occupée par un objet
   ou une cause de refus. Tester d’abord le fond vide puis un objet jamais nommé.
   Vérifier que la mémoire reste vierge de cette étiquette.
2. Montrer un seul objet pendant la leçon. Saisir une fois un nom fictif, puis
   **Enseigner sous 3 angles**. Garder la première pose au clic. À chaque indication
   de changement, tourner légèrement l’objet et le stabiliser avant deux secondes.
   Vérifier le nombre de vues. En cas d’échec, aucun enregistrement partiel.
3. Retirer puis représenter l’objet. Tester chaque angle, une vue intermédiaire, une
   autre lumière, un autre fond et une autre distance, une seule variation à la fois.
   Comparer un objet proche, un objet inconnu puis deux objets séparés de gauche à droite.
   Compter séparément correspondances correctes, abstentions et fausses reconnaissances.
   Le nom décrit une ressemblance avec les vues apprises. Il ne prouve ni l’identité
   exacte de l’objet ni une catégorie générale. Une autre chaussure reste un essai ouvert.
4. Essai vocal facultatif, uniquement avec quota autorisé. Cocher la capture de plusieurs
   vues juste avant de parler. Donner le nom une fois en tournant lentement le même objet
   pendant la phrase. La sélection vaut pour un tour. Vérifier la transcription, le nombre
   de vues et le rappel écrit. Après une annotation explicite par chat ou voix, décrire
   « cet objet » au tour immédiatement suivant dans les deux minutes. Après une simple
   ressemblance, nommer explicitement l’objet pour éviter toute confusion.
5. Contrôler **Durées du dernier tour** et l’identifiant du tour. Une transcription
   explicitement terminée sans appel du fournisseur au cerveau peut donner une réponse
   locale (`missing_tool_recovered`). Si le fournisseur parle avant la consigne
   (`provider_spoke_before_script`), son audio est rejeté. Une voix française locale
   installée peut lire la décision finale. Sinon lire l’historique. Une transcription
   incomplète doit rester sans acquis. Le délai affiché pour l’image est mesuré depuis
   sa réception au relais. Chronométrer séparément la sortie réellement entendue.
6. Comparaison volontaire uniquement. Choisir le numéro de profil et la modalité.
   Pour chaque capture, obtenir les deux accords. Utiliser un pseudonyme fictif.
   Comparer le même volontaire, puis, avec accords renouvelés, un autre volontaire.
   Noter les confusions. Révoquer chaque profil dans chaque modalité et vérifier le refus.
   Aucune recherche dans les autres profils. Une correspondance ne donne aucun droit.

Les tests `test_accelerated_live_views.py` et `test_accelerated_multiview.py` emploient
des signaux et scènes synthétiques. Le navigateur vérifie la capture sur canevas,
l’analyse, la leçon sous trois angles, le rappel et le changement de profil. Le capteur,
la parole réelle, les écarts entre personnes et la robustesse 3D doivent être évalués
sur appareil. Le traitement local reste borné à 128 pixels sur le plus grand axe.
Le modèle de surface conserve des contrastes relatifs par zone concentrique. Il peut
refuser une association, sans jamais suffire à nommer un objet. Les vues précédentes
restent lisibles. Un changement d’objet de couleur similaire pendant la leçon reste
une source possible d’erreur. Éviter les vues superposées et les fonds très chargés.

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
| Cerveau accéléré | 3/3 · 100,0 % | 16 dans shared_perception, 17 et 18 dans validation | comportement en situation sur plusieurs jours | 15 min puis G4 |
| Mémoire et associations | 3/3 · 100,0 % | 13, 14, 21 dans recipe_api, shared_perception et validation | reprise sur appareil et stockage Render | 15 min |
| Apprentissage immédiat | 2/2 · 100,0 % | 1, 15 dans shared_perception, permission préalable | autres formulations françaises | 10 min |
| Chat écrit | 2/2 · 100,0 % | 2, 12 dans shared_perception, unified_teaching et written_camera | clavier Android, correction et historique | 10 min |
| Voix et communication | 4/4 · 100,0 % | 10, 11, 19 dans brain_voice, shared_perception, conversation et 20 dans timing | fournisseur, coupure et son sur appareil | 20 min avec quota |
| Vision | 5/5 · 100,0 % | 3 à 7 dans shared_perception, live_contour_lesson et natural_segmentation, vues synthétiques | vraie rotation 3D, environnements variés, objets multiples et catégories | 20 min |
| Visage | 1/1 · 100,0 % | 8 dans volunteers, détection OpenCV sur dessin procédural | correspondance sur volontaires, révocation | 10 min avec accords |
| Locuteur | 1/1 · 100,0 % | 9 dans volunteers, voyelles synthétiques réordonnées et révocation | voix distinctes et phrases différentes | 10 min avec accords |
| Compatibilité | 1/1 · 100,0 % | 22, shared_perception, validation, tones et test_emotional_state_concurrency_restart | vérifier les autres modules et versions déployées | durée indéterminée |
| Recette réelle | 0/22 · 0,0 % | aucune preuve humaine attribuée à ce lot | observations sur appareils et durée G4 | 14 jours révolus au minimum pour G4 |

Total des exercices hors ligne **22/22 (100,0 %)** contre 17/22 (77,3 %) sur la base de [#663](https://github.com/waksty22/waksty/pull/663) en `a56a480d` ([CI](https://github.com/waksty22/waksty/actions/runs/50627490095)). Ce rapport ne mesure ni la finition du produit ni le taux de réussite sur appareil.

## Matrice et limites de transfert

Le centre affiche les 50 critères de `chappie_objectifs.json`, leur exercice, leurs tests,
les références du logiciel normal et les diagnostics de `scripts/accelerated_protocols.py`.
Une ligne « Bloqué » signale un module indisponible ou à tester sur une copie externe.
Le résultat humain est déclaratif. Un succès de recette ne valide jamais le critère complet.
Comparer la version, les sources et les paramètres des deux profils avant toute décision.

| Domaine | Comparaison au logiciel normal | Limite |
|---|---|---|
| A | lecture des épisodes via cognition.shared_brain, mêmes sources et classement | cycle et reprise complets à comparer |
| B | écritures memory.episodic_memory et synchronisation autobiographique | SQLite par espace, aucune preuve Turso en recette |
| C | même record_confirmed_turn_learning, sens identique, niveaux différents vérifiés | avance explicite jusqu’à usable en recette uniquement |
| D | transport et décisions accelerated_stream propres à la recette | aucun transfert de performance |
| E | même recognize_shape sur états préparés indépendamment, rejet autre propriétaire | shape_memory diffère de main, le filtrage couleur exige de vraies mesures de surface |
| F | learning.object_learning et world.world_model, propriétés historisées | interprétation du français et inversion spatiale propres à la recette |
| G | server.update_emotions_once et accelerated_brain._store utilisent cognition.affect dans le candidat. Test de parité sur trois tours, bases distinctes | main contient encore le calcul en ligne. Échantillons arrondis en recette. G4 reste longitudinal |
| H | cognition.development.suggested_initiative et learning.causal_learning, vérifiés sur observation enseignée dans validation | proposition en lecture seule. La planification normale reste distincte |
| I | parcours Chromium isolé, micro, caméra et fournisseur simulés | refaire les contrôles sur chaque interface |

### Limites de version et de mesure

La [PR #664](https://github.com/waksty22/waksty/pull/664) vise la prévisualisation isolée.
Sur main `be08f43a`, learning.shape_memory compare les silhouettes. Le candidat conserve les
empreintes anciennes et ajoute des indices de surface, avec histogramme chromatique et contraste
horizontal et vertical. Une couleur concordante ne suffit jamais. Les filtres sont heuristiques.
Les tests de perspective et de rotation portent sur des images synthétiques. Le test de parité
utilise aussi une base préparée avec les seuils normaux dans le même candidat. Il ne prouve
pas que le serveur déployé utilise déjà ces extensions. Les comparaisons faciales et vocales
de accelerated_identity sont temporaires et sans équivalence démontrée sur le serveur normal.

Le centre propose 22 essais guidés en plus des 50 objectifs. Une réussite de scénario ne
coche pas l’objectif associé. Utiliser un prénom fictif, ouvrir le centre **après** le tour,
choisir le scénario, l’appareil, Réussite ou Échec puis le motif et **Enregistrer mon essai**.
La référence d’échange est facultative. L’export JSON contient les durées jointes et le SHA.
Aucun texte de conversation ni profil dans le journal. Pour les essais 21 et 22, vérifier
la version externe sur la copie normale avant de renseigner son SHA. Si elle est inconnue,
laisser l’essai en attente. Aucun transfert automatique.

- **8 et 9**. Deux accords par capture. Utiliser le lanceur avec comparaison. Vérifier
  l’abstention pour un autre volontaire et pour un signal inutilisable. Le profil temporaire
  expire au bout de dix minutes au maximum en usage normal. Révoquer avant de quitter.
- **17 et 18**. Dans Émotions et initiatives, saisir un événement fictif et son effet.
  Valider l’observation. Envoyer trois messages dont un remerciement et une correction.
  Actualiser après chaque tour. Vérifier les états puis la pertinence de la question.
  Aucune expérience ne doit être lancée. Une tendance de longue durée exige G4 séparément.
- **20**. Avec le fournisseur autorisé uniquement, joindre la référence du dernier tour.
  `speech_ms` mesure la parole détectée, `capture_bridge_ms` la réception côté serveur,
  `transcription_ms` le délai de réception du dernier fragment après l’envoi.
  `provider_pcm_ms` va de la consigne au premier PCM reçu, réseau inclus. La restitution
  attend la vérification des mots. `decision_*_ms` sépare les appels SQLite instrumentés
  en lecture, écriture et transaction du reste du traitement, orchestration comprise.
  Les temps sont imbriqués. Ne pas les additionner. `scheduled_ms` et
  `estimated_output_ms` sont des repères Web Audio. Mesurer séparément le son entendu.
  Une durée absente reste inconnue. Les tests hors ligne remplacent Gemini et les capteurs.

## Essais Android et Windows

1. Vérifier le SHA dans le centre et la réponse de santé du service de test. Utiliser uniquement une clé de recette, jamais une clé Gemini. Sur PC et Android USB suivre [le guide](ACCELERATED_VALIDATION.md). Dans le navigateur, ouvrir **Centre de validation**, choisir l’étape puis l’objectif. Sur l’hébergement temporaire, exporter le journal avant tout redémarrage. Sur PC réutiliser le même dossier privé.
2. Cocher **Apprendre dès la première explication** à la connexion avec des exemples fictifs. Dire son prénom puis demander de le rappeler autrement. Proposer un autre nom et refuser le changement. Vérifier que le premier reste. Donner une définition inédite, vérifier le sens dans Mémoire et corriger. Actualiser puis rouvrir.
3. Activer la caméra. Centrer une chaussure seule sur fond contrasté. Écrire « Ça, c’est une chaussure ». Après la réponse, retirer l’objet, interroger avec un fond vide puis représenter l’objet de profil, plus loin et tourné. Vérifier la ressemblance ou l’abstention. Essayer un objet ressemblant et une seconde paire. Une correspondance de forme ne prouve ni identité ni catégorie.
4. Nommer un deuxième objet. Pour une nouvelle vue, montrer de nouveau l’objet seul et répéter son nom uniquement pour enrichir les exemples. Présenter deux objets séparés côte à côte sur fond uni et interroger le chat. Attendre les ressemblances de gauche à droite. Une scène multiple ne doit pas servir de leçon unique. Déclarer explicitement « La catégorie du premiernom est accessoire » puis demander sa catégorie. Elle ne doit pas être attribuée au second objet par simple ressemblance. Indiquer « La couleur du premiernom est indigo », « Le premiernom sert à ranger », puis la couleur du second. Remplacer les noms par ceux enseignés. Demander une comparaison, situer le premier à gauche du second et demander la position du second. Pour corriger explicitement, écrire « La couleur du premiernom est ocre au lieu de indigo ». Vérifier le rappel.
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

### Reproduire les écarts entre profils

À la racine d’un clone complet avec Python 3.11, les dépendances de recette et httpx 0.28.1,
lancer `python backend/scripts/compare_recipe_profiles.py`. Le script utilise deux archives Git
et deux processus, sans accès aux espaces des utilisateurs. Au premier passage sur `86c1a32e`
([CI](https://github.com/waksty22/waksty/actions/runs/50666603872)) et main `be08f43a`,
le sens enseigné, les tonalités, la silhouette initiale, les propriétés, la relation orientée,
l’épisode rappelé après réouverture et la proposition supervisée concordent. Le mot reste
au niveau heard sur main et atteint usable en recette. Après un demi-tour de la silhouette,
seule la recette propose le nom. La portée du transfert s’arrête à la vue initiale.

Le test de reprise dans test_accelerated_timing vérifie aussi le compteur de consultations.
Le rappel incrémentait le compteur dès la décision provisoire et de nouveau sur les rejeux.
La consultation et le tour partagent désormais une transaction. Seul le tour définitif
incrémente le compteur, même après rejeu du même identifiant.

## Archive PC et Android

Depuis un clone propre du candidat, utiliser Python 3.11 et
`python backend/scripts/package_recipe.py Chappie.zip`. Le fichier de destination
doit être nouveau. Les lanceurs et les modules proviennent du même commit HEAD.
Le dossier de travail, les profils et les bases locales ne sont pas inclus.
Le contrôle CI démarre deux processus successifs à partir de cette archive
et vérifie sur boucle locale le SHA, les 50 objectifs, les 22 fiches, la leçon
et la reprise du journal. Les lanceurs Windows et le tunnel USB restent à tester
sur les appareils visés.

La lecture des épisodes de recette appelle `get_shared_episodes` dans
`cognition.shared_brain`. Elle conserve le classement et le filtrage par source de
l’instantané commun. Le fournisseur en mode voix pilotée ne reçoit aucun historique
initial. La décision provisoire et la décision finale consultent chacune la base.
Une session ouverte ne recharge plus le contexte d’ouverture inutilisé.

## Repères visuels synthétiques du candidat

Depuis l’archive extraite, exécuter `python backend/scripts/benchmark_accelerated_vision.py`
avec les dépendances de recette. Une leçon sur trois poses est suivie de 32 observations.
Le tracé est procédural et les variations de perspective sont planes. Le banc de travail
a permis de trouver deux confusions sur `9352ec55` avec une marque différente ou des traits
fins absents. Ces cas ont servi à régler les refus. Ce jeu ne permet donc pas d’estimer un taux
de réussite indépendant. Un motif différent est également testé sur une étiquette synthétique.
Les détails fins ne peuvent opposer de veto que sur des vues assez grandes et assez éclairées.
Les anciens descripteurs sans cette mesure restent lisibles et ne la récupèrent pas rétroactivement.
Tester également les vues jamais enseignées, le fond sombre et les fortes déformations.
Conserver les refus au lieu de déduire une identité d’une catégorie supposée.

## Lot de reprise après la fusion de #666 en 39f0c588

La branche de référence pour Chappie normal reste main en be08f43a. Pour comparer le code proposé hors production, utiliser également
`python backend/scripts/compare_recipe_profiles.py --normal b23f086f2ebe3022cf389d0f40f916b05d8b7a1d`.
Cette seconde exécution impose la parité sur le demi-tour en plus des autres contrôles.
La branche de travail normale emploie les mêmes fichiers de perception et de calcul affectif. Les différences de version avec main restent applicables jusqu’à une intégration réelle.

| Exercices | Preuve reproductible | Portée et limites |
|---|---|---|
| 3 à 7, 12, 22 | test_supervised_views et test_accelerated_shared_perception | teach_view et recognize_shape, analyse OpenCV identique, objet connu exigé côté normal. Le profil accéléré permet le premier exemple. La segmentation sur fond sombre ne comble que des détails internes contrastés. Les fortes perspectives restent incertaines. |
| 8 et 9 | test_accelerated_volunteers et verify_accelerated_browser | Les deux modes de recette partagent descriptor et resemblance. Coffre volontaire uniquement sur PC avec comparaison activée. Trois exemples par modalité et numéro. Aucun transfert au logiciel normal. Comparaison déclarée un à un, aucune recherche de personnes. |
| 10, 11, 15, 22 | test_sound_events, test_accelerated_tones, test_supervised_views | Les deux adaptateurs utilisent learning.sound_events sur bruits transitoires synthétiques. Les associations au nom de l’objet et les requêtes françaises sont propres à la recette. Aucune garantie de détection de toute parole. |
| 13 et 21 | test_accelerated_archive, test_accelerated_volunteers | Sauvegarde cohérente SQLite, AES-GCM et Scrypt, taille limitée à 48 Mio. Restauration hors ligne dans un nouveau dossier. Journal inclus, coffre des profils exclu. Ne pas traiter la base Render comme persistante. |
| 19 et 20 | test_accelerated_brain_voice | Un fragment postérieur au marqueur final ne bénéficie pas de sa validation. Une synthèse déclarée incomplète reste inaudible. Les durées sur appareils dépendent du fournisseur réel. |

Le [guide local](../recipe_pc/ESSAIS-ANDROID.md) détaille les essais complémentaires. Le dossier de l’archive contient sa propre copie du guide à la racine.
La validation de la restauration de cette version sur des données synthétiques ne protège pas la mémoire hébergée de la version précédente. Avant toute publication, préserver les données de l’instance active ou obtenir un nouvel accord. Ne pas déployer le service normal.


### Distinction entre deux objets proches

Sur le premier essai distinct de la chaussure, la version 303e7992 a accepté une clé synthétique portant une marque d’une autre couleur. La correction commune contrôle la présence de zones colorées différentes avant de proposer un nom. Le test `test_accelerated_visual_detail` vérifie les trois poses enseignées, d’autres rotations, l’éclairage, la distance et le bruit, puis exige une abstention pour les motifs modifiés. Ce cas fait maintenant partie des tests de régression. L’occultation qui sépare la forme en deux régions reste un cas de refus, sans tentative de recomposition.

## Candidat après les fusions #667 à #671

Base de recette `7f71c60b`. [Candidat normal #672](https://github.com/waksty22/waksty/pull/672) en `82908694755000be998f9b6b6a3c937c25d44cd2`. Le guide livré contient les gestes complémentaires. Vérifier le SHA intégré au ZIP ou affiché dans le centre avant de rattacher une observation au suivi [#637](https://github.com/waksty22/waksty/issues/637).

| Scénarios | Exercices supplémentaires | Limites et contrôle restant |
|---|---|---|
| 1, 2, 10, 11, 14 à 16 | test_accelerated_grounding, noms composés, relation son et événement, conséquence enseignée dans la transaction du tour, cycle spatial refusé, branchement commun learning.spatial_order | Français à grammaire bornée. Trois objets explicitement appris. Rejouer avec des formulations et des voix différentes. |
| 3 à 7, 12 | test_accelerated_perspectives et test_accelerated_grounding, outil procédural inédit, léger masque, couleur ou géométrie modifiée, côté dans l’image, retrait d’une vue | La nouvelle grille normalisée par covariance et orientée par le troisième moment exige un objet asymétrique avec détails de surface compatibles. Les gabarits anciens restent lisibles. Enseigner une nouvelle vue pour enrichir un ancien gabarit. La déformation est plane, le relief et les fonds réels restent à essayer. |
| 8 et 9 | test_accelerated_volunteers, test_volunteer_features, test_accelerated_recovery et verify_accelerated_browser. Lot de trois prises atomique, révocation concurrente, voix synthétique bruitée, compatibilité du coffre antérieur | La bibliothèque de caractéristiques est présente sur le candidat normal sans exposition du coffre. Aucun transfert de personne ou de permission. Mesurer les fausses correspondances et les abstentions avec des volontaires. |
| 13, 21 | test_accelerated_archive et test_accelerated_recovery. Archive pendant une transaction WAL non validée, correction, bruit, association et rappel visuel après restauration. Refus de la table des volontaires | L’hébergement reste temporaire. Vérifier la réouverture sur le PC choisi et conserver une copie privée avant tout redémarrage de la recette hébergée. |
| 17, 18, 22 | test_accelerated_validation et compare_recipe_profiles.py. Comparer les dictionnaires, le son, la proposition supervisée et les positions après réouverture sur deux bases | L’interface de recette, les permissions et le développement progressif restent spécifiques. G4 nécessite ses observations sur au moins quatorze jours révolus. |
| 19, 20 | test_accelerated_brain_voice et test_accelerated_timing, suites des fragments après validation d’un segment et chronométrage | Un fragment de sortie tardif sans nouvelle fin explicite bloque le son. Vérifier l’écoute, les coupures, le quota et la latence audible sur appareil. |

Comparer depuis le dépôt avec `python backend/scripts/compare_recipe_profiles.py` puis avec `--normal 82908694755000be998f9b6b6a3c937c25d44cd2`. Le premier contrôle cible main. Les extensions du second restent candidates. Aucun changement de la grille officielle ni des validations humaines. Couverture des exercices 22/22, sous réserve d’une CI verte. Le suivi des preuves d’exécution et des limites est centralisé dans #637.

## Clôture de la recette sur la PR #673

Le centre fournit les étapes détaillées des 22 essais, y compris les critères d’échec et les mesures à consigner. Une fiche ou un essai synthétique ne constitue pas une attestation. Les scénarios 21 et 22 exigent les deux versions identifiées. Les résultats restent attachés aux versions testées.

- Tests de continuité et de conversation. Une vue récente doit corroborer le référent d’une propriété quand la caméra est active. Sans image, l’expiration après le premier tour est conservée. Le précédent ne peut désigner que le premier de deux objets distincts explicitement nommés à la suite. Un refus ne supprime rien. Les questions lexicales explicites ont priorité sur les reformulations du fournisseur.
- Tests de voix. Les réponses du tour court de consultation utilisent le même contrôle vocal que le flux continu. Un fragment manifestement interrompu ne valide pas un enseignement. Le contrôle porte sur la transcription rapportée par le fournisseur. Seule l’écoute sur appareil permet de vérifier le son réel.
- Test projectif indépendant. Récipient synthétique, fond ondulé, occultation légère et deux variantes. Une perspective 2D ne valide pas une rotation en profondeur. Noter les faux positifs et les refus sur des objets physiques.
- Archive. Refus des espaces comportant des propriétaires différents, y compris hors conversations. Restauration dans un répertoire neuf sur support sans liens physiques. Sauvegarder la mémoire avant de remplacer une version. Les profils privés ne font jamais partie des archives ordinaires.
- Laboratoire Windows. Le constructeur package_recipe.py accepte en option --normal-candidate suivi du SHA de #672 pour préparer les trois archives de code isolées. Hors dépôt, ce laboratoire requiert les dépendances de recette, httpx 0.28.1 et pytest. Le laboratoire utilise des exemples synthétiques et vérifie aussi le maintien d’une hypothèse incertaine après deux résultats opposés, la séparation des propriétaires et le refus sans accord du superviseur. Le suivi G4 utilise le script du véritable main sans lancer le serveur normal. Les versions figées sont des échantillons de comparaison, sans droit de déploiement.

La CI, le paquet, les bancs de mesure et les conditions de publication sont suivis dans l’issue #637. Le registre de la branche principale reste la référence pour les chiffres normaux.

## Campagne CE01 à CE25 après la PR #673

Le centre **Mes essais** conserve les numéros 1 à 22 et ajoute 23 à 36. La correspondance avec les 25 objectifs est dans `accelerated_validation.OBJECTIVES`. Les fiches détaillées se trouvent dans `accelerated_protocols.CAMPAIGN` et `TRIALS`. La procédure PC et téléphone figure dans `recipe_pc/ESSAIS-ANDROID.md`. La campagne est hors ligne par défaut. Les scénarios nécessitant le fournisseur restent en attente jusqu’à autorisation.

* CE02 à CE06, CE19. Enseigner une préférence fictive dans une première conversation, la relire dans une autre, proposer une contradiction puis une correction explicite. Contrôler la valeur retenue après reprise et vérifier que le contexte fournisseur ne contient pas la préférence privée. Voir test_accelerated_continuity.py.
* CE07 à CE10. Lire les dimensions et le nombre de régions exploitables du reçu visuel de ce tour. Comparer à une capture périmée ou inexploitable. Distinguer une segmentation exploitable, une ressemblance et un apprentissage enregistré. Voir verify_accelerated_browser.py et test_accelerated_written_camera.py.
* CE11, CE12, CE16 et CE23. L’essai 36 compare ponctuellement les deux modalités du seul numéro choisi. Il exige un accord supplémentaire. Aucune identité persistante ne doit découler de la comparaison. Voir test_accelerated_volunteers.py.
* CE01 et CE17. Les relations de hauteur sont orientées et les distances symétriques ne sont pas transitives. Un changement explicite remplace la relation directe du même axe. Une contradiction indirecte ne doit effacer aucune autre relation. Comparer à main puis au candidat #672 en précisant le SHA. Voir test_spatial_order.py.
* CE25. Vérifier la reprise des essais, le dernier résultat par scénario et par version et le journal exporté sans notes par défaut. La sauvegarde privée de l’espace et l’export du journal sont distincts. Voir test_accelerated_validation.py.

Les résultats de CI, la matrice détaillée et les limites de chaque version doivent être rapprochés du SHA de la branche et de l’issue #637. Le total des fiches ne mesure ni la maturité du logiciel ni les validations humaines.
