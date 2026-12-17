# Recette accélérée isolée

Statut : contrat de développement, aucune validation acquise.

## Isolation obligatoire
Instance de recette séparée, base SQLite neuve sur disque, identifiants distincts, aucun accès Turso production, aucun changement de secrets ni de mémoire naturelle. Refuser le démarrage du mode accéléré si isolation non démontrée. Aucun appel fournisseur automatisé payant.

## Modes
Naturel inchangé. Accéléré : vocabulaire de dialogue de recette distinct des acquis, enseignement explicite confirmé via les mêmes mécanismes cognitifs, jamais de promotion automatique des affirmations du fournisseur. Diagnostic : compteurs de réception caméra/audio, analyse, association temporelle, décision, commit, latence, erreurs, sans images ni transcriptions dans les logs.

## Critères de recette
- Objet : enseignement explicite, rappel sur nouvelle image, objet inconnu et abstention, changement d'angle, redémarrage.
- Visage et voix : participants volontaires, consentement distinct, révocation, inconnus, faux positifs, pas d'authentification biométrique; vérifier d'abord les capacités existantes, ne pas confondre badge et reconnaissance réelle.
- Langage : mot fictif, provenance, rappel croisé chat/live, refus d'acquis non enseigné.
- Mémoire : événement confirmé, redémarrage, isolation et suppression de la recette.
- Vision/audio : identifiants de trame et session, fraîcheur, compteurs reçus/analysés/associés, interruption et reprise.
- Latence : fin de parole, premier PCM, décision, premier envoi, programmation audio et mesure audible séparée.

## Livraison
Tests d'isolation négatifs, tests de régression du mode naturel, tests de bout en bout avec fournisseur simulé, interface utilisable Android/PC. Essais réels distincts avec plafond de coût autorisé. Aucun objectif officiel clos sur simple simulation. Ne pas ouvrir de PR de livraison avant implémentation complète et tests verts.


## Essai texte local sur PC

Depuis un environnement Python 3.11 avec FastAPI et Uvicorn installés,
exécuter depuis la racine du dépôt :

```sh
python backend/scripts/accelerated_recipe_workspace.py ../chappie-recette-privee
python backend/scripts/run_accelerated_browser_recipe.py ../chappie-recette-privee
```

La création du dossier ne se fait qu'une fois. Choisir un jeton de recette inédit
d'au moins 32 caractères, différent du jeton naturel, puis le saisir sur
`http://127.0.0.1:8765/recipe` sur ce PC. Envoyer un mot fictif seul avant
l'enseignement (réponse inconnue), puis sa définition avec la case de
confirmation. Redémarrer seulement le serveur en gardant le dossier et
redemander le mot seul. La réponse doit restituer la définition enseignée.

Le serveur écoute uniquement sur localhost. Deux espaces de recette ne
partagent pas leurs définitions. Aucun fournisseur n'est configuré.

## Diagnostic caméra sans fournisseur

Sur la même page, entrer le jeton, autoriser la caméra puis viser un objet
non personnel. L'aperçu seul n'envoie rien. Cliquer sur « Envoyer une image
test » : un accusé indique les dimensions de l'image reçue. Le serveur
ne conserve pas les pixels, ne lance aucune analyse, et ne crée aucun acquis.
Arrêter la caméra après l'essai. Quitter ou masquer la page coupe aussi
la capture. L'accès depuis un téléphone réclame une recette HTTPS distincte ;
le lanceur localhost n'expose pas de port sur le réseau. Cette étape ne
valide ni reconnaissance d'objet, ni Android réel, ni microphone.


## Apprendre et rappeler une silhouette

Utiliser un objet non personnel et contrasté sur fond mat uni, en laissant
un bord libre. Activer la caméra, saisir un nom, confirmer l'annotation
et cliquer sur « Enseigner cet objet ». Le serveur apprend le contour
au moyen du moteur de silhouettes de Chappie et ne stocke pas la photo.
Redémarrer le serveur de recette, remettre l'objet dans le cadre à une
autre taille et position, puis cliquer sur « Retrouver l’objet » sans
lui redonner de nom. Le résultat est une proposition à confirmer ; une
forme inconnue ou plusieurs correspondances ne doivent produire aucun
nom. Les photos ordinaires, d'autres angles, la biométrie et Android
réel ne sont pas validés par cet exercice hors ligne.

Le bouton « Lire le résultat à voix haute » utilise uniquement une voix française annoncée locale par le navigateur. Sans voix locale, seul le texte est affiché. Cela ne déclenche ni appel Gemini ni écoute du microphone.

## Dictée locale facultative

Dans un navigateur compatible, « Dicter une question » demande exclusivement le français traité sur l’appareil. Si le navigateur propose un pack à installer, l’installation exige le bouton dédié et n’active pas le micro. Après dictée, vérifie le texte puis clique sur Envoyer : la dictée n’envoie rien seule et ne peut pas confirmer un enseignement. Cette intégration ne fournit ni Gemini Live, ni identification du locuteur. Le texte reste disponible sans dictée.

Après un enseignement visuel, « Tu connais la chaise ? » rappelle l’annotation confirmée de la mémoire isolée. Cela ne veut pas dire que Chappie reconnaît une nouvelle image de chaise sans avoir vérifié son contour.


## Gemini Live isolé, facultatif

Le chat écrit n'utilise pas Gemini et reste indépendant. Pour activer un
essai vocal sur PC, installer en plus `google-genai`, puis sélectionner
un modèle Live compatible avec la clé dédiée à la recette :

```sh
python backend/scripts/run_accelerated_browser_recipe.py ../chappie-recette-privee --live-model MODELE_LIVE --live-turns 1
```

Saisir séparément le jeton local et la clé Gemini dédiée à la recette.
La clé n'est pas envoyée au navigateur. Enregistrer une phrase, confirmer
l'envoi de son audio et d'un court extrait des acquis de la recette à
Gemini, puis appuyer sur « Envoyer à Gemini Live ». Le tour est limité à
six secondes d'entrée, dix-huit secondes de traitement et douze secondes
de son reçu ; par défaut un seul appel peut commencer par lancement du
serveur. Il ne s'agit pas d'une estimation du coût fournisseur. Une
tentative refusée par le fournisseur compte comme un tour ; pas de
réessai automatique. La réponse ne crée aucun acquis et le serveur ne
conserve ni l'audio ni une transcription. Le test ne transmet aucune image.
Ce parcours utilise Gemini Live par tours courts, pas un flux vocal
continu. Voir le [guide Gemini Live](https://aistudio.google.com/docs/live-api/capabilities).


## Hébergement de recette séparé pour Android

Utiliser un service HTTPS dédié, jamais `chappie-chub`. Sur Render, choisir
la branche de recette, `backend` comme dossier racine, désactiver le déploiement
automatique, déployer un commit dont la CI est verte, et vérifier le quota et
la limite de dépenses du workspace avant de lancer un build.

- Build : `pip install -r requirements-accelerated-hosted.txt`
- Démarrage : `python scripts/run_accelerated_hosted_recipe.py`
- Contrôle : `/healthz` ; page de recette : `/recipe`
- Valeurs à définir uniquement sur le service isolé :
  `CHAPPIE_RECIPE_HOSTED=isolated-ephemeral` et
  `CHAPPIE_RECIPE_ACCESS_TOKEN` (nouveau jeton d'au moins 32 caractères).
- Live est coupé par défaut. Pour un essai choisi, configurer seulement sur
  ce service `CHAPPIE_RECIPE_ENABLE_LIVE=one-turn`, `CHAPPIE_RECIPE_GEMINI_TEST_KEY`
  (clé dédiée, jamais dans le chat) et `CHAPPIE_RECIPE_LIVE_MODEL`.
  Un tour peut commencer par processus ; une relance réinitialise ce plafond
  local. Arrêter/désactiver l'option après l'essai. Ne pas réutiliser les
  secrets ou les bases de production.
- SQLite est jetable : l'expérience hébergée permet un essai immédiat, pas
  une preuve de persistance après arrêt Render. Utiliser uniquement des
  objets et mots fictifs. Le test après redémarrage reste une recette locale.
