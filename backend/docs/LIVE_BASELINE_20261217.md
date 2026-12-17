# D2 / D5 — référence réelle du 17 décembre 2026

Relevé Render UTC 12:30–12:33 après rétablissement du fournisseur. Aucun appel supplémentaire effectué pour ce relevé. Mesures serveur, pas microphone ni haut-parleur. Version déployée exacte non vérifiée.

| Tour | Première sortie (s) | Libération audio (s) | Fin du tour vers prêt (s) |
|---|---:|---:|---:|
| 1 | 7.57 | 15.69 | 17.10 |
| 2 | 22.75 | 30.49 | 14.31 |
| 3 | 14.92 | 22.75 | 14.12 |
| 4 | 8.36 | 16.07 | 13.99 |
| 5 | 8.52 | 17.59 | 17.32 |

Moyenne libération 20.518 s, médiane 17.59 s. Un autre tour a été bloqué par newborn_length et exclu de ces cinq réponses autorisées. Le délai de première sortie inclut la durée d'entrée et ne mesure pas uniquement le fournisseur. Les mesures après fin audio utilisateur sont 13.73, 13.28, 6.85, 8.74 et 12.68 s. Initialisation avant rétablissement : 13.49–13.77 s de préparation identité.

## Comparaison à réaliser

D2 : même modèle, configuration, entrées et durée de parole, mesurer fin audio vers sortie fournisseur et libération serveur séparément. Consigner version, nombre de tours, erreurs et coût. Aucun appel payant automatique.

D5 : utiliser la même charge synthétique Chat/Live et les mêmes invariants de durabilité sur SQLite local et instance Turso isolée autorisée. Fournisseur simulé identique, volumes identiques, p50/p95, démarrage et réponse, cycles et messages durables. Le banc benchmark_live_recall.py actuel est local uniquement. Ne jamais utiliser la production pour ce comparatif.

Aucune clôture D2/D5 ni amélioration revendiquée par ce relevé.
