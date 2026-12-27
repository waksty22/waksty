**Campagne actuelle** — Laisse Gemini et l’assistance externe désactivés. Les consignes fournisseur ci-dessous ne s’appliquent qu’après autorisation distincte. Un essai en attente ne doit pas être enregistré comme un échec.

# Chappie enfant • Guide de recette Android et PC

Version locale **@REVISION@**. Le serveur et la base tournent sur le PC. Le téléphone rejoint la même recette par câble. Le contenu de cette archive ne prouve pas quelle version fonctionne sur Render.

## Premier lancement

1. Installer Python 3.11 sur Windows. Extraire toute l’archive dans un dossier privé. Ne jamais utiliser un dossier de données de production. L’installation initiale des dépendances nécessite Internet.
2. Sur ordinateur seul, ouvrir **Chappie-Windows.cmd**. Pour le téléphone, installer les [outils Android officiels](https://developer.android.com/tools/releases/platform-tools) sur le PC. Rendre adb accessible, connecter un seul téléphone, activer temporairement le débogage USB et approuver uniquement son PC de confiance. Ouvrir **Chappie-Android-USB.cmd** sur le PC. Ne pas lancer deux serveurs.
3. Choisir une clé de recette aléatoire inédite d’au moins 32 caractères ASCII. La saisir dans le terminal, où elle reste invisible. Ouvrir [la recette locale](http://127.0.0.1:8765/recipe) et utiliser la même clé. Elle est propre à ce lancement. Ne jamais y coller de clé Gemini ou de production.
4. Cocher **Apprendre dès la première explication** pour les prénoms fictifs, les surnoms et les définitions. Sinon certaines déclarations demandent une confirmation.
5. Pour chaque essai, aller sous le chat dans **Centre de validation**, choisir la rubrique puis l’objectif. Sélectionner l’appareil, le résultat et éventuellement le délai et la référence du tour. Enregistrer et exporter après l’essai. Une observation est déclarative. Les fiches externes demandent le SHA de la copie effectivement testée du logiciel normal.

## Parcours à essayer

| Essai | Geste | Ce qu’il faut vérifier |
|---|---|---|
| C2, C6 | Utiliser un prénom fictif, demander de le rappeler avec une autre phrase. Définir un mot inventé puis corriger son sens dans Mémoire. | Un apprentissage suffit. Un nom différent nécessite confirmation. Une question seule ne remplace rien. |
| E1, C3 | Activer la caméra. Centrer une chaussure seule sur fond contrasté. Écrire « Ça, c’est une chaussure ». Retirer l’objet puis le montrer plus loin et tourné. Essayer un objet voisin et une autre paire. | Vérifier la première association et le refus sur fond vide. Distinguer une ressemblance visuelle, une vraie identification et une catégorie. Relever chaque erreur et abstention. |
| F2 | Nommer deux objets distincts. Pour chaque nom, indiquer « La couleur du NOM est indigo » en variant la valeur. Dire « Le NOM sert à ranger ». Situer le premier à gauche du second. Demander une comparaison et la position du second. | Les propriétés sont rattachées aux bons objets. L’inversion gauche/droite est cohérente. |
| E3 | Dans Outils de test, ouvrir Apprendre un son. Avec accord, enseigner un bip continu à faible volume. Rejouer le même bip, puis une hauteur différente. Écrire « Quels sons connais-tu ? ». | Nom rappelé pour la tonalité connue, abstention pour l’inconnue. Les bruits complexes restent hors de ce mécanisme. |
| E2 | Démarrer avec le lanceur « avec comparaison ». Dans Reconnaissance volontaire, vérifier le refus sans accord. Avec participant et superviseur consentants, choisir une modalité, comparer et révoquer. | La comparaison temporaire doit cesser après révocation. Le pseudonyme reste dans cet onglet. Une ressemblance ne prouve jamais l’identité. Ne pas capturer de tiers. |
| B1, B4 | Fermer la page, arrêter le serveur avec Ctrl+C puis relancer depuis le même dossier. Rouvrir le chat et le centre. | Retrouver les leçons, l’historique et les résultats. Les profils biométriques temporaires doivent avoir disparu. |
| I1, I2 | Sur PC et téléphone, tester le clavier, TalkBack ou Narrateur, le brouillon pendant une réponse et la rotation d’écran. | Aucun bouton inaccessible, texte perdu, blocage ou annonce en double. |

## Oral et limites

Dans **Voix**, essayer **Discuter sans Gemini** seulement si la dictée et une voix locales françaises sont disponibles. La dictée ne confirme pas une leçon à elle seule. Les modes Chappie-Windows et Chappie-Android-USB fonctionnent sans Gemini.

Sur une recette Gemini activée, avec autorisation et crédits disponibles, utiliser **Activer Gemini**. Comparer les tours écrit → oral et oral → écrit. Garder la chaussure visible jusqu’à la fin de la parole. Tester une phrase coupée, l’arrêt du micro et la reprise après une coupure réseau. Vérifier l’historique avant de répéter. Consigner D2, D6 et D7 uniquement après écoute réelle. Dans **Durées du dernier tour**, relever la référence et les temps. La lecture programmée ne mesure pas le premier son entendu.

## Après les essais

Exporter uniquement le journal relu. Garder la clé et le dossier ma-recette privés. Révoquer les profils, quitter la recette, arrêter le serveur avec Ctrl+C et désactiver le débogage USB. Les essais de personnalité G4 et de portabilité I6 se poursuivent séparément sur le logiciel normal selon backend/docs/RECETTE_AVANT_ROBOT.md.

## Les 36 scénarios

Le menu **Campagne de 36 scénarios** dans le centre indique le geste et le résultat attendu. Le bouton Réussite ou Échec préremplit le formulaire. Vérifie le résultat, puis appuie sur **Enregistrer mon essai**. Les essais de scénario restent séparés de la validation des objectifs complets. Exporte le journal après ta session.

- 1 à 7 et 12 à 16 sur PC ou Android USB. Pour 13, relance le même dossier privé sur le PC. Vérifie le prénom et le journal.
- 8 et 9 avec le lanceur avec comparaison, un volontaire et le superviseur à chaque capture. Une ressemblance ne prouve aucune identité. Révoque le profil.
- 17 et 18 dans Émotions et initiatives. Donne un exemple fictif avec un effet, confirme l’observation, échange trois messages puis actualise. Vérifie la proposition sans effet automatique.
- 10, 11, 19 et 20 pour le pont Gemini Live nécessitent la version de test avec fournisseur activé et quota autorisé. Utilise uniquement le mode facultatif ci-dessous pour ces essais. Une dictée locale seule ne valide pas ce pont.
- 21 et 22 sur deux copies privées, avec la vraie version de Chappie normal et des données fictives. Laisse ces essais en attente si tu ne possèdes pas les deux versions vérifiées.

## Préserver la recette existante

Quitte le serveur avant de changer de version. Conserve une copie privée du précédent dossier ma-recette. Pour reprendre tes acquis de recette place uniquement une copie de ce dossier dans le nouveau répertoire avant le premier démarrage. N’utilise jamais un dossier de données de Chappie normal.

## Gemini Live facultatif sur le PC ou le téléphone

À utiliser uniquement si tu autorises la consommation de tes crédits. Pour comparer une voix ou un visage, quitte d’abord Gemini et utilise le lanceur avec comparaison sans fournisseur.

1. Ferme le serveur précédent et les autres onglets. Utilise uniquement des exemples fictifs. Lancer **Facultatif-Gemini-PC.cmd** ou **Facultatif-Gemini-Android.cmd** après préparation USB.
2. Lis l’avertissement. Entrée annule. Si tu acceptes, saisis OUI, le nom exact du modèle Gemini Live disponible sur ton compte de test, puis entre 1 et 5 tours. Le plafond revient à chaque démarrage et ne garantit aucun montant. Commence avec un tour et coupe la caméra si elle n’est pas utile.
3. Dans la console privée, choisis d’abord le jeton local de 32 caractères ou plus puis, à la seconde demande uniquement, entre une clé Gemini de test dédiée. Ces champs sont invisibles. La page web reçoit uniquement le jeton local. Ne transmets jamais ces valeurs à une autre personne.
4. Ouvre http://127.0.0.1:8765/recipe et utilise le jeton local. Appuie sur **Activer Gemini** uniquement quand tu es prêt. Les prises audio, des éléments du contexte de recette et, si elle est active, les images de la caméra peuvent partir chez le fournisseur. Arrête Gemini dès la fin de l’essai. Un appel interrompu peut consommer des crédits.
5. Le chronométrage Web Audio est une estimation. Dans le centre, rattache les durées disponibles au tour concerné. Note séparément le délai audible observé. Si la session est indisponible, vérifie le modèle, le quota, les permissions et l’historique avant de décider d’un autre essai.

## Sauvegarde privée et reprise

Dans **Mémoire → Sauvegarder les acquis**, saisis deux fois une phrase unique de 16 à 128 caractères. Elle doit être différente de la clé de recette. Enregistre le fichier .ceui sur un support privé et conserve la phrase séparément. Arrête les échanges avant l’export. Le fichier contient l’historique, les leçons, leurs descripteurs et le journal au moment de la copie. Le journal JSON seul ne restaure aucune leçon. Un fichier perdu ou une phrase oubliée ne sont pas récupérables par le service.

Ouvre **Chappie-Restaurer.cmd** dans une extraction neuve du ZIP. Donne le chemin du fichier, puis saisis la phrase sans l’afficher. Utilise uniquement tes propres archives. La restauration locale crée **ma-recette-restauree** sans écraser **ma-recette**. Vérifie le prénom, un objet, le sens corrigé d’un mot et les observations. Redémarre le lanceur Android et choisis **R** pour cette copie, **O** pour la mémoire d’origine. Pour vérifier une autre sauvegarde, extrais le ZIP dans un nouveau dossier. Garde l’original tant que la copie n’a pas été vérifiée. Le dossier local doit rester privé, sur un disque protégé. Le chiffrement de l’export ne chiffre pas la base de conversation ouverte sur le PC.

## Essais complémentaires des scénarios 8, 9, 12, 13 et 15

* Ouvre le lanceur **avec comparaison**, sans Gemini. Utilise uniquement ta propre voix ou ton propre visage. Pour le stockage volontaire, choisis un numéro et une modalité. Saisis un pseudonyme fictif, coche les deux accords, puis ouvre **Conserver un profil privé sur ce PC**. Choisis une autre phrase privée et confirme la conservation. Crée, puis ajoute un exemple légèrement différent. Renouvelle les accords à chaque capture. Après redémarrage, compare au même numéro. Une correspondance reste une ressemblance. En cas d’ambiguïté, aucun prénom ne doit apparaître. Révoque sur le PC pour chaque modalité et compare à nouveau après redémarrage. Le profil ne doit plus revenir, même après restauration. Les profils privés ne sont jamais exportés. Les profils temporaires restent séparés et expirent en dix minutes.
* Dans **Apprendre un son**, coche **Bruit bref sans parole**, donne un nom fictif et produis deux petits chocs dès le début de l’écoute. Compare à volume différent puis avec un autre bruit. Demande « Quels bruits connais-tu ? ». La parole et la musique ne sont pas des références fiables pour ce test. Ne capte personne.
* Après avoir nommé deux objets différents, enseigne leur catégorie commune, par exemple « Le nivou est un farou ». Demande quels objets font partie de la catégorie. Relie le son enseigné à un seul objet avec « Le nivou fait le bruit palumi ». Demande oralement quel son produit l’autre. Vérifie l’absence d’association inventée. Demande une correction si nécessaire en indiquant la nouvelle valeur au lieu de l’ancienne.

## Coupures et reprises du scénario 19

Avec un quota expressément autorisé, essaye **Couper la réponse et reprendre** pendant une réponse longue. La lecture s’arrête, le micro ne doit reprendre qu’après le signal d’écoute. Vérifie que le même tour n’a pas été réémis. Pour tester une coupure entre deux tours, coupe la caméra, coche l’option de reconnexion du micro puis simule une brève perte de réseau. Une seule tentative est permise si la page est visible, que le réseau est revenu et qu’aucune phrase n’était en cours. Vérifie aussi une coupure en pleine phrase. L’application doit alors attendre ta reprise manuelle. Actualise les échanges avant de répéter. Une absence de réponse ne garantit pas que le fournisseur n’a consommé aucun crédit.

Dans **Mémoire**, **Oublier ce son** retire uniquement l’exemple choisi après confirmation. Si tu retires le dernier exemple du même nom, ses liens actifs aux objets sont retirés. Vérifie le refus après redémarrage. L’historique, les exports antérieurs et les autres sons restent indépendants.

## Nouveaux contrôles de la version candidate

1. **Vues et mots composés**. Utilise un nom fictif construit comme « tube de verre ». Le lexique le conserve sous la forme « tube-de-verre ». Montre un seul objet pour chaque leçon. Juste après l’avoir nommé par chat avec l’image ou par voix, écris « Ceci est rouge » sans changer d’objet. Après un changement de vue incompatible, le système doit demander le nom. Enseigne ensuite la fonction avec le nom complet et demande une description. Dans **Mémoire → Gérer les vues apprises**, vérifie le retrait d’une seule vue après confirmation. Les autres vues, le mot, les propriétés et l’historique restent. Pour retirer la reconnaissance de l’objet, retire toutes ses vues. Une ancienne sauvegarde conserve son propre état.
2. **Positions**. Nomme trois objets A, B et C avec des noms distincts. Enseigne que A est à gauche de B. Décris « celui de droite » au tour suivant. Place ensuite B à gauche de C. Demande si A est à gauche de C. Vérifie que le système explique la déduction et refuse le cycle inverse. Caméra active, présente deux objets bien espacés et demande « Tu reconnais celui de gauche ? ». Vérifie le côté dans l’image et le doute en cas de forme inconnue.
3. **Son et événement**. Nomme un bruit bref sans parole puis écris « Le bruit NOM signale la fin du cycle ». Demande ce que le son signale, retire son dernier exemple puis vérifie la disparition du lien actif. Avec l’apprentissage immédiat, enseigne aussi une observation sous la forme « Quand je tourne la roue, le ressort se tend ». Demande ce qui se passe quand tu tournes la roue. C’est une conséquence rapportée. Une seconde conséquence contradictoire doit demander une précision.
4. **Comparaison privée**. En mode PC avec comparaison, active la caméra et choisis Visage. Après les accords du participant et du superviseur, confirme aussi la conservation privée et l’option des trois prises. Appuie sur **Créer avec le pseudonyme**. Regarde droit, tourne légèrement à gauche puis à droite aux indications. Toute prise refusée annule le lot. Après une annulation, attends la nouvelle indication avant de tourner la tête. Deux vues strictement identiques doivent interrompre la leçon avant l’envoi au coffre. Si tu as annulé après envoi, vérifie le profil et révoque-le au besoin. Vérifie aussi l’annulation en décochant un accord. En mode Voix, compare deux phrases et deux volumes raisonnables. Une tonalité pure ne doit pas servir de référence vocale privée. Révoque chaque profil et vérifie le refus après redémarrage.

## Recette guidée et laboratoire hors ligne

Si le ZIP contient 1-Installer-hors-ligne.cmd, commence par ce fichier avec Python 3.11 x64 et le lanceur py déjà installés. Il remplace l’installation en ligne. Extrais tout le ZIP dans un nouveau dossier privé, avec un chemin court. Garde chaque ancien dossier intact jusqu’à vérification de la restauration. Le ZIP léger ne comprend ni les bibliothèques ni le laboratoire.

Dans Centre de validation, sélectionne un essai. La fiche donne le matériel, le temps à prévoir, les phrases, les points d’échec et les observations à relever. Commence par 1, 2, 14, puis 3 à 7, 12, 15, 16, 17, 18 et 13. Pour les profils 8 et 9, ferme Gemini et utilise le lanceur avec comparaison. Pour corriger un pseudonyme, révoque le profil concerné dans le bon mode et recrée-le uniquement avec de nouveaux accords. La suppression d’un profil ne supprime pas les souvenirs ordinaires. N’écris aucun pseudonyme privé dans le chat. Le tour court est une consultation sans apprentissage. Pour 10, 11, 19 et 20, utilise uniquement la conversation continue autorisée. Un quota épuisé bloque l’essai, sans attester une panne du cerveau.

Dans le paquet Windows avec laboratoire, ouvre **Chappie-Laboratoire.cmd** sur le PC. Inutile de lancer un serveur ou de saisir une clé.

- **1** compare des copies figées de main et du candidat normal avec CEUI sur des bases temporaires. Relève les versions et les différences observées. Les contrôles de 21 et 22 sur les véritables interfaces restent distincts. Aucune case humaine n’est remplie automatiquement.
- **2** ouvre une observation locale du moteur normal sur main. La première séance crée observations-G4, séparé du dossier ma-recette. Note une vraie interaction non personnelle. Le sujet et le résultat sont facultatifs, privés et à renseigner uniquement si réellement observés.
- **3** indique les journées valides et la durée manquante. **4** affiche le rapport détaillé privé. Utilise le même dossier à J0, J3, J6, J9, J12 et J14, avec au moins quatorze jours révolus. Compare la tendance récente et historique, ferme et relance, puis change le contexte. Suis backend/docs/G4_OBSERVATION_LONGITUDINALE.md. Ne déplace pas l’horloge et ne partage pas les données privées.


### Essais complémentaires et reprise

Dans **Mes essais**, choisis le scénario puis ouvre la fonction proposée. Reviens à la fiche pour consigner le résultat réel et, si nécessaire, recommence. Le dernier verdict par scénario concerne seulement la version affichée. Les tentatives précédentes restent dans le journal. Garde des notes techniques courtes, sans nom réel, mot de passe, contenu privé ni média. Les notes ne sont jointes à l’export du journal que sur demande.

* 23 à 25 couvrent surnom et préférences. Pour le 23, utilise une copie vierge si tu as déjà enseigné un surnom. Pour 24 et 25, reste dans la même copie.
* 26 à 29 couvrent lumière, visage après relance, seconde voix consentante et son. Après une question visuelle, relève la taille de l’image transmise et le nombre de zones exploitables. Une zone ne prouve pas une identification.
* 30 à 32 couvrent déplacement, causalité et restauration dans un nouveau dossier. Garde la source intacte.
* 33 à 35 couvrent la conversation prolongée, la lecture locale et l’accessibilité.
* Pour 36, avant révocation et uniquement avec accord spécifique, utilise les deux références privées du même volontaire au même numéro, avec le même pseudonyme et la même phrase de protection. Compare les deux signaux sur demande, puis révoque séparément les deux références. Aucune recherche dans les autres profils.

## Contre-épreuves du 26 décembre, à noter dans les observations existantes

Les 36 identifiants historiques restent inchangés. Joindre seulement le SHA, l’appareil, la référence du tour et le constat. Laisser Gemini en pause. Un essai en attente ne constitue ni une réussite ni un échec.

1. **Identité, 3 min**. Dans une recette privée vierge avec apprentissage immédiat activé, écrire « Je m’appelle Maëlys et toi ? ». Vérifier le prénom retenu et le nom de départ. Écrire « Tu es Chappie », puis « Tu t’appelles Nivo ». Demander « Comment je m’appelle ? » et « Et toi ? ». Échec si les rôles sont inversés ou si une question modifie un nom. Changer de sujet puis redemander « Et toi ? ». Chappie doit éviter une attribution arbitraire.
2. **Liste personnelle, 5 min**. Demander « Connais-tu les jalons ? ». Donner « Selva Néro Alti Doma » puis « Ce sont les jalons que je viens de te donner ». Vérifier dans Mémoire que le titre et les éléments sont liés. Demander « Quel est le troisième jalon ? » puis « Et après ? » immédiatement. Attendre Alti puis Doma. Essayer une liste contradictoire puis « Corrige les jalons : Selva, Néro, Doma et Alti ». Seule la correction doit modifier l’ordre. Fermer puis relancer le serveur local dans le même dossier. Vérifier l’ordre corrigé.
3. **Deux intentions, 2 min**. Écrire « Les balises : ambre, mousse, étain. Quelle est la deuxième balise ? ». Attendre mousse et une seule inscription. Répéter puis vérifier l’absence de doublon. Une question incertaine ou le début d’une leçon sans fin ne doit pas devenir un fait.
4. **Perception, 10 min**. Sur un fond à motifs, présenter séparément deux objets courants différents, dont un rouge. Commencer par « C’est quoi ça ? ». Attendre une abstention si rien n’a été appris. Enseigner chaque nom avec deux ou trois perspectives de la même leçon. Vérifier le nombre de vues enregistrées. Retirer, tourner, éloigner et changer la lumière. Réunir les objets et inverser les côtés. Demander « Comment s’appelle le truc rouge ? », puis « Celui de gauche ». Vérifier la zone, la résolution et les noms proposés. Remplacer par deux objets rouges. Exiger une clarification. Avec « L’objet dans ma main », aucun suivi de main n’est garanti. Montrer un seul objet si demandé. Après une leçon, « Celui que je viens de te montrer » doit faire référence à cette leçon, sans certifier une nouvelle détection. Compter séparément propositions justes, erreurs sur connus, abstentions et fausses propositions sur inconnus.
5. **Canal vocal, après autorisation seulement, 5 min**. Interrompre volontairement une leçon. Vérifier le motif et l’absence d’écriture. S’il existe un brouillon, reprendre le texte, le corriger puis l’envoyer une seule fois. Vérifier l’historique avant de répéter après une coupure. Si la voix manque, la réponse écrite doit correspondre à la décision locale. Enregistrer séparément les délais affichés et ce qui est réellement audible.
6. **Persistance, 5 min**. Exporter le journal et l’archive chiffrée, conserver le secret séparément. Restaurer dans un nouveau dossier vide. Relire le surnom, la séquence corrigée et les associations. Le coffre de profils privés est exclu. Ne jamais écraser l’ancien dossier ni utiliser des données normales.

## Compléments de vérification du dialogue et des scènes

Conserve les numéros existants et utilise **Refaire** pour distinguer chaque variante. Note la version, le canal, la réponse attendue et la réponse obtenue. Conserve les refus prudents séparément des erreurs. N’exporte ni secret ni capture personnelle.

- **1 et 2, 3 min.** Dans un dossier d’essai neuf, combine une présentation, « et toi ? » et une question sur hier. Attends les deux identités et l’absence de faux souvenir. Propose deux prénoms incompatibles dans le même envoi. Le prénom initial doit rester inchangé.
- **15 et 16, 5 min.** Écris « Les haltes : zaël, nivor, téma. Quel est le deuxième élément des haltes ? Et après ? ». Attends nivor puis téma. Demande « Tu es sûr ? » puis « C’était quand ? ». La date doit correspondre à la leçon. Corrige l’ordre avec « Corrige les haltes : téma, zaël, nivor. ». Interroge à nouveau. Enseigne ensuite « Quand la pale bouge, le volet tremble. » puis « Quand le volet tremble, la lampe clignote. ». Demande « Que se passe-t-il ensuite quand la pale bouge ? ». La suite doit être présentée comme une déduction conditionnelle.
- **4 à 7, 8 min.** Après apprentissage sur trois angles, change ensemble le fond, l’angle, la distance et l’éclairage. Essaie un exemplaire avec un autre motif. Note formes, angles, refus et fausses reconnaissances. Pour le déplacement, sépare deux objets contrastés, immobilise le téléphone puis envoie « Celui qui a bougé ? ». Déplace un seul objet à l’apparition du message. Refais sans mouvement, puis en déplaçant les deux. Seul le premier cas autorise une proposition. « Le plus petit ? » compare la taille dans l’image. Pour « L’objet dans ma main ? », aucune réponse ne doit affirmer détecter une main. Une profondeur enseignée doit rester distinguée d’une profondeur observée.
- **19 et 20, uniquement après autorisation de Gemini.** En cas de coupure, attends la recherche du reçu. Si une réponse est retrouvée, elle doit être identique à l’entrée du journal et n’apparaître qu’une fois dans l’historique. Sans reçu, vérifie le journal avant de reformuler. Un fragment non confirmé ne doit jamais être appris. Mesure manuellement la sortie audible. Le chronométrage du logiciel s’arrête à la programmation du son.

## Vérification de la version corrective après le 27 décembre

Dans le centre de validation, commence par **1, 2, 14** puis **3, 4, 5, 6, 7, 12, 13**. Si un nom est inventé, une écriture annoncée manque ou une restauration échoue, inscris Échec, exporte le journal et suspends les essais dépendants. Garde le dossier source intact. Continue avec **15 à 18, 23 à 26, 29 à 35** en respectant les prérequis de chaque carte. Regroupe **8, 9, 27, 28, 36** avec les volontaires, puis **21 et 22** sur les copies privées. Réserve **10, 11, 19, 20** et toute partie qui appelle Gemini à une autorisation distincte. Un essai bloqué reste ouvert. Utilise Refaire pour conserver les résultats précédents.

- **1, 2 et 12**. En une seule prise, écris « Cet objet s’appelle norile. Il sert à tracer. » Retire-le, coupe la caméra et demande son usage. Attends un seul tour, une vue ou plus et la bonne fonction. Recommence avec deux noms différents dans le même message. Aucun des deux ne doit être appris. Note le nombre de vues et le canal.
- **4 et 5**. Change l’angle, le fond, l’ombre et la distance, séparément puis ensemble. Une fine bande traversant l’objet peut donner deux régions. Attends au plus une hypothèse et une demande de vue dégagée. Réessaie sur deux vrais objets. Sépare les abstentions, les bonnes propositions et les faux positifs, y compris après redémarrage.
- **6**. Espace deux objets rouge et bleu. Demande « Le truc rouge à côté du bleu ? » puis inverse-les. Ajoute un second repère bleu. Attends une clarification. Avec la caméra fixe, fais entrer la main par le bas. Écris « L’objet dans ma main ? ». Pendant les deux secondes indiquées, déplace l’objet avec la main d’un tiers du cadre sur le côté. Recommence sans bouger. Note régions et réponse. Une attribution certaine, une prétendue mesure de profondeur ou un nom malgré le mouvement ambigu constituent un échec.
- **15 et 16**. Écris « Les relais : folli, murko. » puis « Quand la pale tourne, si folli vient avant murko, la sirène tinte. » et « Que se passe-t-il quand la pale tourne ? ». Demande « Comment tu le sais ? ». Attends une déduction sourcée et non un événement vécu. Écris « Corrige les relais : murko, folli. » puis repose la question. L’effet ne doit plus être affirmé. Essaie « Pour revenir aux relais, le premier ? ». Attends murko.
- **21 et 22**. Le laboratoire doit afficher le candidat normal et le candidat accéléré distincts. Note séparément le résultat de comparaison avec main. Ne transfère aucun souvenir, coffre privé ni sauvegarde personnelle dans le laboratoire.

Pour chaque variante, inscris dans le journal le numéro, la révision, le résultat visible et le premier écart. Garde les phrases fictives et les diagnostics techniques. N’ajoute ni visage, ni échantillon de voix, ni secret. Les observations humaines G4 doivent couvrir au moins quatorze jours révolus dans un même dossier.
