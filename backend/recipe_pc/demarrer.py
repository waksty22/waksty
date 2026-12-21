"""Recette Chappie locale, sans fournisseur distant par défaut."""

import argparse
import os
import re
import subprocess
import sys
import venv
from pathlib import Path

root = Path(__file__).resolve().parent
os.chdir(root)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--android-usb",
    action="store_true",
    help="un seul appareil Android autorisé via ADB",
)
parser.add_argument(
    "--identity",
    action="store_true",
    help="afficher la comparaison volontaire et révocable",
)
parser.add_argument(
    "--workspace",
    type=Path,
    default=None,
    help="dossier privé de la recette",
)
parser.add_argument(
    "--gemini-manuel",
    action="store_true",
    help="conversation sur crédits de test après accord",
)
parser.add_argument("--restaurer", action="store_true", help="ouvrir une copie privée restaurée")
args = parser.parse_args()
if sys.version_info[:2] != (3, 11):
    sys.exit("Utilise Python 3.11 pour démarrer la recette.")
env = {
    k: v
    for k, v in os.environ.items()
    if not k.startswith(
        ("GOOGLE_", "GEMINI_", "TURSO_", "LIBSQL_", "CHAPPIE_", "PYTHON")
    )
    and k != "DATABASE_URL"
}
env["PYTHON_DOTENV_DISABLED"] = "1"
runtime = root / ".venv"
python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
if not python.exists():
    venv.create(runtime, with_pip=True)
if not (runtime / "installe").is_file():
    subprocess.run(
        [
            python,
            "-m",
            "pip",
            "install",
            "-r",
            "backend/requirements-accelerated-hosted.txt",
        ],
        env=env,
        check=True,
    )
    (runtime / "installe").touch()
db = args.workspace.absolute() if args.workspace else root / "ma-recette"
copy = root / "ma-recette-restauree"
if copy.is_symlink() or db.is_symlink():
    sys.exit("Utilise un dossier privé indépendant.")
if copy.exists() and not args.restaurer and args.workspace is None:
    choice = input("Mémoire à ouvrir • R pour la copie restaurée, O pour le dossier d’origine ").strip().upper()
    if choice not in ("R","O"):
        sys.exit("Lancement annulé.")
    if choice == "R":
        db = copy
if args.restaurer:
    db = copy
    if not db.exists():
        subprocess.run([python, "backend/scripts/accelerated_archive.py", db], env=env, check=True)
    else:
        print("Réouverture de la copie restaurée. Aucun fichier ne sera remplacé.")
if not db.exists():
    subprocess.run(
        [python, "backend/scripts/accelerated_recipe_workspace.py", db],
        env=env,
        check=True,
    )
flags = []
if args.gemini_manuel:
    if args.identity:
        sys.exit("Utilise un lancement séparé pour la reconnaissance volontaire.")
    if not sys.stdin.isatty():
        sys.exit("Une console privée est nécessaire pour cet essai.")
    print(
        "Gemini Live peut consommer tes crédits. Aucun montant garanti par un plafond de tours."
    )
    print(
        "Phrases, acquis de recette et images si la caméra est active peuvent être envoyés à Google."
    )
    print(
        "Ferme les autres onglets. Utilise uniquement des exemples fictifs, sans tiers ni données personnelles."
    )
    if (
        input(
            "Pour autoriser cet essai uniquement, saisis OUI ou quitte avec Entrée. "
        ).strip()
        != "OUI"
    ):
        sys.exit("Essai annulé.")
    model = input(
        "Nom du modèle Gemini Live disponible pour ton compte (aucune clé ici) "
    ).strip()
    if not re.fullmatch(r"gemini-[A-Za-z0-9._-]{1,100}", model):
        sys.exit("Nom de modèle invalide.")
    count = (
        input(
            "Nombre maximal de tours pour ce lancement, entre 1 et 5 (1 par défaut) "
        ).strip()
        or "1"
    )
    if count not in {"1", "2", "3", "4", "5"}:
        sys.exit("Plafond incorrect.")
    flags.extend(["--conversation", "--live-model", model, "--live-turns", count])
    print(
        "Après le jeton privé, la console demandera séparément la clé Gemini de test. Ne la colle jamais dans la page."
    )

if args.android_usb:
    flags.append("--android-usb")
    print("Un seul téléphone autorisé et les outils Android (adb) sont nécessaires.")
if args.identity:
    flags.append("--identity")
print(
    "Choisis un jeton de test de 32 caractères ASCII au minimum. La saisie restera invisible."
)
print("Après le démarrage, ouvre http://127.0.0.1:8765/recipe et colle le même jeton.")
command = [
    str(python),
    "backend/scripts/run_accelerated_browser_recipe.py",
    str(db),
    *flags,
]
if os.name == "posix":
    os.execve(python, command, env)
try:
    sys.exit(subprocess.call(command, env=env))
except KeyboardInterrupt:
    pass
