"""Private, offline exercises. No production service or human verdict."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
LAB = ROOT / "laboratoire"
G4 = ROOT / "observations-G4"


def main(choice):
    sys.path.insert(0, str(ROOT / "backend/scripts"))
    from compare_recipe_profiles import NORMAL, compare

    if not __debug__:
        sys.exit("Les vérifications doivent être actives.")
    if choice == "1":
        candidate = (ROOT / "backend/scripts/accelerated_revision.txt").read_text().strip()
        for title, version in (("Main", NORMAL), ("Candidat normal", (LAB / "candidat.txt").read_text().strip())):
            report = StringIO()
            with redirect_stdout(report):
                compare(version, bundle=LAB, candidate=candidate)
            normal, recipe = json.loads(report.getvalue())
            print(f"\n{title} {version} • CEUI {candidate}")
            for item in (normal, recipe):
                print(item["profile"], "• première leçon", item["word"]["state"],
                      "• demi-tour", item["rotated_half_turn"] or "abstention",
                      "• causalité", item["causality"]["mixed_results"])
            print("Deux bases temporaires isolées. Les contrôles ciblés ont réussi.")
            print("Perception étendue comparée." if normal["extended"] else
                  "Série étendue absente de main. Ne pas transférer la validation du candidat.")
        print("Ces exercices sont automatiques. Aucune case humaine cochée.")
        return
    if choice not in ("2", "3", "4"):
        return
    # Import the real normal engine only in a dedicated local subprocess.
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(LAB / (NORMAL + ".zip")) as source:
            source.extractall(tmp)
        def run(action):
            subprocess.run(
                [sys.executable, "-I", "-X", "utf8", "backend/scripts/observe_g4_longitudinal.py",
                 action, str(G4)], cwd=tmp, check=True,
            )

        if choice == "2":
            if not G4.exists():
                run("init")
            print("Session sur main", NORMAL, "• données fictives uniquement.", flush=True)
            run("observe")
        elif choice == "3" and G4.exists():
            run("progress")
        elif choice == "4" and G4.exists():
            run("report")
        else:
            print("Commence par une première observation avec le choix 2.")


if __name__ == "__main__":
    print("Laboratoire privé • sans fournisseur • aucun envoi")
    print("1 Comparer les profils sur des données synthétiques")
    print("2 Ajouter une observation G4 du jour")
    print("3 Afficher la progression G4")
    print("4 Relire le rapport G4 privé")
    main(input("Choix (Entrée pour quitter) > ").strip())
