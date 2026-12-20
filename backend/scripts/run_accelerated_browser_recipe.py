"""Launch the isolated, browser recipe on PC localhost and optionally Android USB."""

import argparse
import re
import socket
import sys
import unicodedata
from contextlib import nullcontext
from getpass import getpass
from pathlib import Path

import uvicorn

# Direct execution sets sys.path[0] to scripts/, not the backend package root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accelerated_android import android_usb
from accelerated_live_turn import make_gemini_live_turn
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment


def offline_assistant(message, context):
    term = unicodedata.normalize("NFC", message.strip().casefold()).replace("’", "'")
    term = re.sub(
        r"^(?:qu[' ]est-ce que (?:c[' ]est|tu sais sur)|que signifie|te souviens-tu de|tu connais)\s+",
        "",
        term,
    )
    term = term.strip(' ?!.«»"')
    term = re.sub(r"^(?:un |une |le |la |les |l')", "", term)
    for entry in context["personal_definitions"]:
        if entry["word"].casefold() == term:
            return f"{entry['word']} : {entry['meaning']}"
    for label in context.get("personal_visual_labels", []):
        if label.casefold() == term:
            return f"Tu m’as montré une silhouette que tu as appelée « {label} »."
    return "Aucune définition personnelle trouvée pour ce message. Pour vérifier le rappel, saisis uniquement le mot."


def local_listener(port):
    # create_server uses SO_REUSEADDR on POSIX for TIME_WAIT, never SO_REUSEPORT.
    # Listen before setting up USB so an already active server always wins.
    return socket.create_server(("127.0.0.1", port))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--android-usb",
        action="store_true",
        help="Share this loopback port with one authorized Android device over USB",
    )
    parser.add_argument(
        "--live-model", help="Opt in to Gemini Live with a test-only API key"
    )
    parser.add_argument("--live-turns", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--identity", action="store_true")
    parser.add_argument("--conversation", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choisis un port compris entre 1024 et 65535.")
    env = build_environment(args.workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    env["CHAPPIE_API_TOKEN"] = getpass(
        "Jeton privé propre à cette recette (32 caractères minimum) : "
    ).strip()
    if not env["CHAPPIE_API_TOKEN"].isascii() or len(env["CHAPPIE_API_TOKEN"]) < 32:
        parser.error("Choisis une clé indépendante de 32 caractères ASCII au minimum.")
    live = stream = None
    if args.conversation and not args.live_model:
        parser.error("--conversation requires --live-model")
    if args.live_model:
        try:
            import google.genai  # noqa: F401 - check SDK before prompting for the key.
        except ImportError:
            parser.error("Gemini Live requires the optional google-genai package")
        key = getpass(
            "Clé Gemini dédiée aux essais Live (ne pas utiliser un secret de production) : "
        ).strip()
        if args.conversation:
            from accelerated_stream import connect_gemini

            stream = connect_gemini(key, args.live_model)
        else:
            live = make_gemini_live_turn(key, args.live_model)
    revision = Path(__file__).with_name("accelerated_revision.txt")
    app = create_recipe_app(
        env,
        offline_assistant,
        live_turn=live,
        live_turn_limit=args.live_turns,
        stream=stream,
        identity=args.identity,
        # Expanded by git archive. A loose checkout reports an unknown version.
        version=revision.read_text(encoding="ascii").strip() if revision.is_file() else None,
    )
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=args.port,
        access_log=False,
        proxy_headers=False,
        ws_max_size=160000,
        ws_max_queue=8,
    )
    # Reserve the actual loopback socket before forwarding anything on the phone.
    try:
        listener = local_listener(args.port)
    except OSError:
        parser.error("Port local occupé ou indisponible. Choisis un autre --port.")
    with listener as sock:
        try:
            with android_usb(args.port) if args.android_usb else nullcontext():
                target = (
                    "sur ce PC et sur Android par USB"
                    if args.android_usb
                    else "sur ce PC"
                )
                print(f"Ouvre http://127.0.0.1:{args.port}/recipe {target}.")
                uvicorn.Server(config).run(sockets=[sock])
        except KeyboardInterrupt:
            print("Serveur de recette arrêté.")
        except RuntimeError as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
