# Recette corrective du 26 décembre 2026

Point de départ vérifié sur la fusion #674 (3b888903). Les retours humains portent sur cette version antérieure. Le journal de 36 essais reste intact. Ces identifiants correctifs sont distincts des objectifs du registre de Chappie normal.

| ID | Capacité | Contrôle à reproduire | Jalons | Résultat et réserve | Preuve dans backend/tests |
|---|---|---|---|---|---|
| A1 | Intentions combinées | Présentation et question réciproque | 50,0 % | Présentation et question de rang après une leçon. Autres combinaisons limitées. | `test_accelerated_december.py` |
| A2 | Paraphrases | Formulations inconnues et accents | 50,0 % | Variantes françaises explicites. Paraphrases libres encore limitées. | `test_accelerated_december.py` |
| A3 | Références | Pronoms et changement de sujet | 50,0 % | Références récentes typées. Pas de résolution générale des tiers. | `test_accelerated_december.py` |
| A4 | Actes de langage | Question, correction et assertion | 100,0 % | Leçon, question, correction et refus d’une liste contradictoire. | `test_accelerated_december.py` |
| A5 | Mots grammaticaux | Déictique sans acquisition lexicale | 100,0 % | Pointage et articles sans entrée lexicale automatique. | `test_accelerated_december.py` |
| B1 | Identité initiale | Chappie sans surnom | 100,0 % | Nom configuré distinct du surnom appris. | `test_accelerated_december.py` |
| B2 | Rôles | Interlocuteur, assistant et tiers | 100,0 % | Séparation des rôles et confirmation des changements de nom. | `test_accelerated_december.py` |
| B3 | Ellipses | Et toi, lequel, pourquoi | 50,0 % | Et toi et ellipses de rang. Pourquoi reste lié à certains sujets. | `test_accelerated_december.py` |
| B4 | Continuité | Alternance oral et écrit | 100,0 % | Curseur transactionnel intercanal, expiration et annulation testées. | `test_accelerated_december.py` |
| C1 | Énumération | Liste arbitraire en une leçon | 100,0 % | Énumération nommée ou rattachée, mémoire initialement vide. | `test_accelerated_december.py` |
| C2 | Catégories | Appartenance directe et indirecte | 100,0 % | Appartenance et sous-catégories explicites, sans ajout de connaissances externes. | `test_accelerated_december.py` |
| C3 | Séquence | Rang et voisins | 100,0 % | Position et voisins avant ou après, même après restauration. | `test_accelerated_december.py` |
| C4 | Correction | Conflit et rectification explicite | 100,0 % | Correction supervisée, conflit, répétition et ancien ordre invalidé. | `test_accelerated_december.py` |
| C5 | Réutilisation | Reprise après restauration | 50,0 % | Transfert entre canaux exercé. Déduction générale hors du périmètre démontré. | `test_accelerated_december.py` |
| D1 | Résolution | Taille, coût et ancien format | 100,0 % | Plafond 192, économie 128, mémoire historique normalisée. | `test_accelerated_december.py` |
| D2 | Détourage | Bord à plusieurs couleurs | 50,0 % | Palette récurrente sur les bords. Fonds libres encore incertains. | `test_accelerated_december.py` |
| D3 | Régions | Plusieurs cibles et ambiguïté | 100,0 % | Deux zones séparées et abstention si deux cibles de même couleur. | `test_accelerated_december.py` |
| D4 | Descripteurs | Motifs, textures et proportions | 100,0 % | Contraste radial et marques colorées en complément du contour. | `test_accelerated_shared_perception.py` |
| D5 | Langage visuel | Couleur, côté et incertitude | 50,0 % | Pointage, couleur, position et leçon précédente. Pas de localisation de main. | `test_accelerated_december.py` |
| E1 | Multivue | Sélection, diversité et annulation | 100,0 % | Vues explicites, filtrage et suppression individuels. Une vue si une seule est utile. | `test_accelerated_live_contour_lesson.py` |
| E2 | Orientation | Rotation et projection | 50,0 % | Rotation plane exercée. Pas de reconstruction 3D. | `test_accelerated_shared_perception.py` |
| E3 | Environnement | Échelle, luminosité et fond | 50,0 % | Distances et fonds synthétiques. Occultations fortes non garanties. | `test_accelerated_shared_perception.py` |
| E4 | Discrimination | Contre-exemples et abstentions | 50,0 % | Contre-exemples testés. Pas de garantie pour des objets quasi identiques. | `test_accelerated_december.py` |
| F1 | Secours vocal | Silence et interruption | 50,0 % | Secours écrit et brouillon. Une coupure avant transcription peut perdre le tour. | `test_accelerated_brain_voice.py` |
| F2 | Transcription | Fragment tardif et absence de texte | 100,0 % | Pas de leçon sur fragment explicitement incomplet. Récupération manuelle. | `test_accelerated_december.py` |
| F3 | Synchronisation | Tour, caméra et intention | 100,0 % | Ancrage du tour testé avec et sans caméra. Décision locale vérifiée. | `test_accelerated_live_contour_lesson.py` |
| F4 | Temps | Mesures par composant sans fournisseur réel | 50,0 % | Mesures hors ligne par composant. Aucun gain audible établi. | `test_accelerated_december.py` |
| G1 | Mécanismes communs | Comparer les candidats et main séparément | 50,0 % | Sources alignées sur le candidat #672. Pas sur main, interfaces distinctes. | `test_ordered_concepts.py` |
| G2 | Régressions | Rejeu du 26 et variantes | 100,0 % | Rejeu des anomalies et variantes inédites, avec articles synthétiques. | `test_accelerated_december.py` |
| G3 | Livraison | Sécurité, persistance, CI et publication | 50,0 % | Contrôles locaux et sauvegarde. Publication et mémoire Render non certifiées. | `test_accelerated_archive.py` |

## Lecture de la grille

Chaque objectif reçoit un point pour une capacité exercée et un second pour la contre-épreuve du périmètre indiqué sans limite logicielle majeure connue. Total de 46/60, soit 76,7 % sur cette grille corrective. Une ligne à 50 % est partielle. Une ligne à 100 % concerne uniquement les cas logiciels décrits. Toutes les mesures de vision et de voix de ce lot sont synthétiques. F4 s’appuie aussi sur les mesures du banc et du navigateur. Les CI finales sont à vérifier sur la tête exacte de la PR #675.

## Point de reprise

La PR #675 conserve les travaux récupérés en 4966cf27. La première CI a révélé trois régressions de contrat caméra et parole, corrigées en ee8a47ae. La CI de ce correctif et celle de df283699 sont vertes. Le suivi du rang et la correction progressive sont en 4ede38af. Le candidat normal correspondant est 575d9fb8, non fusionné. Les 44 contrôles locaux de parole, dialogue et cadrage passent avant conditionnement. Voir les contre-épreuves dans ESSAIS-ANDROID.md. Ne jamais déployer avant contrôle des quotas, du retour arrière et de la conservation des données actives.
