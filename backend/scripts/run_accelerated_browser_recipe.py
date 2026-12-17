"""Launch the isolated, provider-free browser recipe on PC localhost."""
import argparse
import re
import unicodedata
import sys
from getpass import getpass
from pathlib import Path
import uvicorn

# Direct execution sets sys.path[0] to scripts/, not the backend package root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment


def offline_assistant(message, context):
    term = unicodedata.normalize("NFC", message.strip().casefold()).replace("’", "'")
    term = re.sub(r"^(?:qu[' ]est-ce que (?:c[' ]est|tu sais sur)|que signifie|te souviens-tu de|tu connais)\s+", "", term)
    term = term.strip(' ?!.«»"')
    term = re.sub(r"^(?:un |une |le |la |les |l')", "", term)
    for entry in context["personal_definitions"]:
        if entry["word"].casefold() == term:
            return f"{entry['word']} : {entry['meaning']}"
    for label in context.get("personal_visual_labels", []):
        if label.casefold() == term:
            return f"Tu m’as montré une silhouette que tu as appelée « {label} »."
    return "Aucune définition personnelle trouvée pour ce message. Pour vérifier le rappel, saisis uniquement le mot."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    env = build_environment(args.workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    env["CHAPPIE_API_TOKEN"] = getpass("Jeton privé propre à cette recette (32 caractères minimum) : ").strip()
    app = create_recipe_app(env, offline_assistant)
    print(f"Ouvre http://127.0.0.1:{args.port}/recipe sur ce PC.")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
