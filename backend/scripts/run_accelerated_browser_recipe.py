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
from accelerated_live_turn import make_gemini_live_turn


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
    parser.add_argument("--live-model", help="Opt in to Gemini Live with a test-only API key")
    parser.add_argument("--live-turns", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--identity", action="store_true")
    parser.add_argument("--conversation", action="store_true")
    args = parser.parse_args()
    env = build_environment(args.workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    env["CHAPPIE_API_TOKEN"] = getpass("Jeton privé propre à cette recette (32 caractères minimum) : ").strip()
    live = stream = None
    if args.conversation and not args.live_model:
        parser.error("--conversation requires --live-model")
    if args.live_model:
        try:
            from google import genai  # Verify optional SDK is installed before prompting for its key.
        except ImportError:
            parser.error("Gemini Live requires the optional google-genai package")
        key = getpass("Clé Gemini dédiée aux essais Live (ne pas utiliser un secret de production) : ").strip()
        if args.conversation:
            from accelerated_stream import connect_gemini
            stream = connect_gemini(key, args.live_model)
        else:
            live = make_gemini_live_turn(key, args.live_model)
    app = create_recipe_app(env, offline_assistant, live_turn=live, live_turn_limit=args.live_turns,
                            stream=stream, identity=args.identity)
    print(f"Ouvre http://127.0.0.1:{args.port}/recipe sur ce PC.")
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
