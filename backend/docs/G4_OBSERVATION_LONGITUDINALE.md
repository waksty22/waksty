# G4 — Recette humaine longitudinale hors ligne

## Ce que le logiciel mesure

L'état affectif courant et la disposition récente ne sont pas un trait durable.
`/api/cognition/initiative` expose les deux échelles distinctement :

- `disposition` : les douze dernières observations appariées valides au plus,
  avec le seuil récent existant. Une proposition reste en lecture seule et
  requiert l'accord du superviseur.
- `longitudinal_disposition` : fenêtre glissante de 28 jours UTC, un vote par
  jour (au plus douze observations récentes de cette journée, deux tiers dans
  le même sens), au moins six jours valides répartis sur au moins quatorze
  jours, dernière observation datant de sept jours au plus. Deux tiers des
  jours doivent soutenir une tendance directionnelle ; sinon elle est mixte
  ou indéterminée. Un jour très actif ne compte que pour un jour. Une mesure
  incomplète ou une date invalide n'est pas transformée en preuve.
- `initiative_basis` : `recent_only` quand les données longues ne suffisent
  pas, `longitudinal_confirmed` lorsque les deux échelles concordent. En cas
  de désaccord ou de tendance longue mixte, aucune question n'est proposée
  (`conflicting_or_mixed_evidence`). Une tendance cesse d'être étayée si les
  preuves deviennent trop anciennes. Ce n'est jamais un trait permanent.

Ce calcul est à la demande : ni lecture supplémentaire dans le chemin chat
ou Gemini Live, ni migration, ni écriture de profil. Les seuils sont des
règles explicites de ce logiciel, pas des normes psychologiques.

## Préparation sur PC (aucun service externe)

Depuis le dépôt, avec les dépendances Python de Chappie déjà installées :

```shell
python backend/scripts/observe_g4_longitudinal.py init ../g4-recette-locale
python backend/scripts/observe_g4_longitudinal.py observe ../g4-recette-locale
python backend/scripts/observe_g4_longitudinal.py report ../g4-recette-locale
```

Choisir un nouveau répertoire privé, ne jamais réutiliser la base personnelle
ou de production. `init` refuse un répertoire existant ; les commandes
suivantes vérifient le marqueur de cette session et utilisent uniquement son
SQLite local. Le moteur `update_emotions_once`, l'historique affectif et la
proposition d'initiative sont les fonctions applicatives ; aucun appel vocal,
LLM, réseau Turso ou robot. Ne pas saisir de données personnelles ; un sujet
et un résultat réellement observés peuvent être indiqués pour fournir une
source de question supervisée. Le texte d'interaction n'est pas conservé
par cette recette, mais le sujet et résultat facultatifs le sont localement.
Aucun de ces fichiers de session ne doit être commité ou publié.

## Recette à réaliser avec un observateur

1. Répéter une interaction non personnelle dans un même contexte au moins six
   jours distincts sur quatorze jours révolus, par exemple J0, J3, J6, J9, J12,
   J14. Conserver le répertoire, sans avancer artificiellement l'horloge.
   Noter date réelle, situation, état récent, tendance longue, choix de question
   (ou abstention), et vérifier les preuves indiquées par le rapport.
2. Après une séance, lancer `report` dans un nouveau processus : à historique
   inchangé, la tendance et le choix doivent être identiques (hors date du
   rapport et vieillissement normal pendant le passage d'un jour UTC).
3. Ajouter une séance nettement différente ; une rafale dans un même jour ne
   doit pas créer plusieurs votes. Si état récent et tendance longue divergent,
   vérifier qu'aucune question n'est proposée. Noter le résultat observé, pas
   seulement celui attendu.
4. Sur les jours suivants, changer volontairement le contexte d'interaction,
   toujours avec des observations réelles, jusqu'à ce que le rapport montre
   une adaptation progressive ou une insuffisance de preuves, sans trait
   définitif. Vérifier le basculement seulement lorsque les jours datés le
   justifient et non par un grand nombre de messages concentrés le même jour.
   Refaire une observation de reprise. Si aucune adaptation n'est observée,
   conserver le résultat négatif et poursuivre l'étude ; ne pas forcer une
   conclusion par modification de l'historique.
5. L'observateur transmet uniquement les dates, les comptes de jours, les
   tendances et les résultats de comparaison nécessaires, sans texte personnel
   ni base de données. Le superviseur vérifie le protocole et les résultats
   avant toute clôture G4 (et du critère officiel 9 correspondant).

L'échantillonnage initial demande au minimum quatorze jours révolus ; la phase
d'adaptation peut demander des jours ou semaines supplémentaires. Le programme
indique toujours `human_acceptance_verified: false` : ni son exécution ni les
tests avec dates synthétiques ne sont une attestation humaine. Le fonctionnement
du moteur sur ce banc local est distinct d'une validation conversationnelle
vocale, qui reste en pause.
