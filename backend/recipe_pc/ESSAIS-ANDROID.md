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

## Les 22 scénarios

Le menu **Campagne de 22 scénarios** dans le centre indique le geste et le résultat attendu. Le bouton Réussite ou Échec préremplit le formulaire. Vérifie le résultat, puis appuie sur **Enregistrer mon essai**. Les essais de scénario restent séparés de la validation des objectifs complets. Exporte le journal après ta session.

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
