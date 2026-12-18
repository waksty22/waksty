# Recette accélérée isolée

La page `/recipe` propose la conversation, la mémoire et les activités de recette. Voir le [parcours de prise en main](#conversation-sur-android-et-pc).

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

## Conversation sur Android et PC

Utiliser Python 3.11 et les versions de `requirements-accelerated-hosted.txt`. Conserver un seul processus. La branche de test est `work/accelerated-validation-diagnostics`, le service autorisé est `chappie-recette-mobile`. Vérifier le SHA déployé dans Render, le statut 204 de `/healthz` et le chargement de `/recipe` avant tout essai. Si la recette échoue, couper les options de fournisseur et revenir au dernier déploiement testé de ce service. Aucun accès au serveur naturel.

1. Coller la clé de recette dans le champ protégé. Elle reste dans la page jusqu’à la déconnexion. Les détenteurs de cette clé partagent le même historique. Utiliser un espace et une clé par testeur indépendant. Se limiter aux exemples fictifs. L’historique SQLite hébergé est temporaire, celui du lanceur local se rouvre avec son dossier.
2. Écrire « zibou désigne un jeu », ouvrir **M’apprendre** et confirmer. Demander « Que signifie zibou ? » puis corriger via **Mémoire**. Recharger et vérifier la nouvelle valeur et l’ancien échange. Une transcription complète permet aussi de revoir une leçon et de la confirmer sans la redicter. La réponse locale utilise les définitions, les silhouettes et les souvenirs du dialogue. Elle ne fournit pas une conversation générale.
3. Dans **Caméra**, viser un objet contrasté sur fond uni, lui donner le même nom et confirmer. Tester le rappel du contour et demander par écrit « Que t’ai-je montré ? ». Une erreur ou une ambiguïté doit rester visible. Cette reconnaissance se limite aux silhouettes.
4. Si les appels sont autorisés, définir sur le service de test une clé dédiée `CHAPPIE_RECIPE_GEMINI_TEST_KEY`, le mode `CHAPPIE_RECIPE_ENABLE_LIVE=conversation` et un `CHAPPIE_RECIPE_LIVE_MODEL`. `CHAPPIE_RECIPE_LIVE_LIMIT=unlimited` désactive le plafond local des tours sur la recette hébergée uniquement. Les quotas, le coût au fournisseur, les limites de séance, les délais de transport et les arrêts manuels demeurent. Le mode historique `one-turn` et les limites finies restent disponibles.
5. Après la clé de recette, utiliser **Activer Gemini** et **Activer la caméra** séparément. Micro seul : aucune image. Caméra seule : aperçu local. Les deux actifs : au maximum une image JPEG par seconde va à Gemini avec le dialogue, sans bouton photo, et aucun pixel brut n’est conservé. **Désactiver la caméra** arrête les images sans couper le micro. **Désactiver Gemini** arrête le micro et les envois sans fermer l’aperçu local. Un nom explicitement enseigné sur une image exploitable peut être associé au contour ; ne pas assimiler cette recette à une reconnaissance générale. Vérifier la sortie audible et les autorisations sur Android réel. Le chat écrit reste accessible si le fournisseur échoue.
6. Pour l’essai facultatif de comparaison individuelle, activer `CHAPPIE_RECIPE_ENABLE_IDENTITY=consented` ou `--identity` en local. Obtenir les accords réels du volontaire et du superviseur avant **chaque** prise. La double déclaration à l’écran ne vérifie pas l’identité des signataires. Cadrer un seul visage éclairé ou répéter la même phrase. Comparer à nouveau, puis avec un autre volontaire consentant, noter les erreurs et révoquer chaque modalité. La comparaison expérimentale de similarité ne prouve aucune identité et ne protège pas contre un enregistrement. L’image grise ou les échantillons audio sont traités sur le serveur de test, sans sauvegarde. Les empreintes restent en mémoire vive pendant dix minutes maximum, liées à un identifiant aléatoire détenu dans l’onglet. Révoquer avant de fermer la page. Si la connexion est coupée, l’expiration serveur reste active.

### Vérification hors ligne

Depuis `backend`, installer les dépendances de recette, pytest, httpx 0.28.1 et Playwright avec Chromium ou Chrome. Lancer `python -m pytest -q tests/test_accelerated*.py` puis `python scripts/verify_accelerated_browser.py`. Le navigateur utilise la boucle locale, une caméra et un micro synthétiques et un fournisseur simulé. Le test du SDK remplace uniquement son transport. Aucun de ces parcours ne valide la voix Gemini réelle, les performances sur téléphone ou la fiabilité biométrique.

## Depuis Android avec le serveur du PC

Le mode USB est facultatif. Il utilise la base de recette du PC et fonctionne sans Render. La clé de recette reste nécessaire sur les deux appareils. Réserver cet essai à un téléphone et un ordinateur de confiance. Le débogage USB donne des droits étendus au PC.

1. Installer les [Android SDK Platform Tools](https://developer.android.com/tools/releases/platform-tools) sur le PC et rendre `adb` disponible dans le PATH. Activer le débogage USB sur le téléphone pour cet essai. Brancher un seul téléphone, accepter l’empreinte du PC et vérifier `adb devices` sans partager le numéro de série.
2. Préparer l’espace privé comme dans « Essai texte local sur PC ». Avec Python 3.11 et les dépendances de recette, lancer `python backend/scripts/run_accelerated_browser_recipe.py ../chappie-recette-privee --android-usb`. Utiliser une clé inédite d’au moins 32 caractères ASCII. Le lanceur réserve le port local avant de demander à ADB de le rediriger. Il refuse de remplacer une route existante.
3. Sur Chrome Android et le PC, ouvrir `http://127.0.0.1:8765/recipe` puis saisir la même clé. Enseigner une définition sur le PC. Sur le téléphone, utiliser **Actualiser les échanges**, vérifier le rappel puis corriger le mot. Dans le sens inverse, vérifier que le PC retrouve la correction. La caméra doit être autorisée dans le navigateur.
4. Dans **Voix**, essayer **Discuter sans Gemini**. Cette option exige une reconnaissance française explicitement locale et une voix française locale disponibles dans le navigateur. L’écoute s’interrompt pendant la lecture. Les transcriptions rejoignent l’historique de recette. Une proposition de leçon suspend l’écoute pour permettre la confirmation manuelle. Vérifier que le retrait de l’accord et la fermeture du panneau arrêtent la capture. Si la dictée locale manque, utiliser le clavier et **Lire la réponse** avec une voix locale disponible.
5. Pour terminer, quitter la conversation sur les deux appareils et arrêter le serveur avec Ctrl+C. La fermeture normale retire la redirection créée pour cet essai si elle est encore présente. Débrancher le câble, retirer l’autorisation de débogage puis désactiver le débogage USB. Le serveur n’écoute jamais sur le Wi-Fi. Conserver le dossier privé pour le prochain démarrage.

Le test de routage simule ADB. Le parcours du navigateur remplace les voix et la dictée par des événements synthétiques. Seul un essai sur appareils réels valide les permissions, le micro, les haut-parleurs et le câble.

Sur Render, le contrôle GET `/healthz` renvoie le statut 204 et l’en-tête `X-Recipe-Commit` lorsque le service fournit un SHA valide dans `RENDER_GIT_COMMIT`. Comparer la valeur au SHA de fusion de la branche de recette et au tableau Render avant d’attribuer un résultat au code livré.


### Gemini Live : voix du cerveau de recette

En conversation, Gemini transcrit ce que dit le testeur et demande au cerveau
de recette la phrase à dire. Pour la vision, ce dernier n'autorise qu'une
correspondance de contour enseignée dans cet espace ; l'image seule n'est pas
une leçon. Si Gemini parle avant d'avoir reçu le texte ou si sa transcription
de sortie diffère du texte validé, le serveur ne joue pas cet audio. La réponse
du cerveau reste dans le chat lorsqu'elle a pu être calculée. L'audio est
donc vérifié par tour, pas diffusé au fil de sa génération.

Critère réel : montrer un objet du quotidien non enseigné ; obtenir un aveu
d'ignorance ; le nommer une fois ; le remontrer ; vérifier le nom appris et
un autre objet qui doit rester inconnu. Noter la latence audible séparément.
La reconnaissance reste une comparaison de contours, pas une identification
générale sous tous les angles. Render utilise toujours une mémoire de recette
isolée et temporaire ; aucun accès à la base Turso du Chappie naturel.

La recette ne précharge pas d'étiquettes apprises. Les relations déclarées
par le testeur et les équivalences personnelles sont des données de recette,
pas un dictionnaire ni des permissions. Essai hors caméra : faire retenir un
prénom, se donner un rôle, enseigner une équivalence avec n'importe quel mot,
puis demander qui on est sous une autre forme. Vérifier qu'une question ne
crée pas d'acquis ; vérifier aussi que la même mémoire répond à l'écrit et
dans le parcours vocal. L'essai visuel peut volontairement employer une
étiquette qui n'est pas le nom courant de l'objet.
