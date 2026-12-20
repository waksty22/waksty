"""Explicit entry point for an isolated, temporary HTTPS test deployment."""
from collections.abc import Mapping
from pathlib import Path
import os
import re
import sys
import tempfile

import uvicorn
from starlette.responses import Response

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accelerated_live_turn import make_gemini_live_turn
from accelerated_stream import connect_gemini
from accelerated_gemini_assistant import hosted_assistant
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from run_accelerated_browser_recipe import offline_assistant


def create_hosted_recipe(env: Mapping[str, str], parent: Path):
    # Fail closed if pointed at any normal service, or given a production secret.
    if env.get("CHAPPIE_RECIPE_HOSTED") != "isolated-ephemeral":
        raise ValueError("An explicit isolated deployment is required")
    if any(v for k, v in env.items() if k.startswith(("TURSO_", "LIBSQL_")) or
           k in {"GEMINI_API_KEY", "GOOGLE_API_KEY", "DATABASE_URL", "CHAPPIE_API_TOKEN"}):
        raise ValueError("Production-style credentials are not allowed in hosted recipe")
    if env.get("RENDER_SERVICE_NAME", "chappie-recette-mobile") != "chappie-recette-mobile":
        raise ValueError("Unexpected hosted service")
    token = env.get("CHAPPIE_RECIPE_ACCESS_TOKEN", "").strip()
    if len(token) < 32 or not token.isascii():
        raise ValueError("Set a new independent recipe access token in the hosting dashboard")
    key = env.get("CHAPPIE_RECIPE_GEMINI_TEST_KEY", "").strip()
    model = env.get("CHAPPIE_RECIPE_LIVE_MODEL", "").strip()
    mode = env.get("CHAPPIE_RECIPE_ENABLE_LIVE", "")
    text = env.get("CHAPPIE_RECIPE_TEXT_MODEL", "").strip()
    if (mode not in ("", "one-turn", "conversation") or bool(mode) != bool(model)
            or bool(key) != bool(mode or text)):
        raise ValueError("Explicit mode, dedicated key and corresponding model required")
    raw_live_limit = env.get("CHAPPIE_RECIPE_LIVE_LIMIT", "1")
    live_limit = None if mode == "conversation" and raw_live_limit == "unlimited" else int(raw_live_limit)
    text_limit = int(env.get("CHAPPIE_RECIPE_TEXT_LIMIT", "1"))
    if (not 1 <= text_limit <= 5 or (live_limit is not None and not 1 <= live_limit <= 5)
            or (mode != "conversation" and live_limit != 1)):
        raise ValueError("Invalid trial limit")
    work = Path(tempfile.mkdtemp(prefix="chappie-hosted-recipe-", dir=parent)) / "recipe"
    initialize_workspace(work)
    isolated = build_environment(work, {})
    isolated.update(CHAPPIE_PROFILE="ultra_intelligent_recipe", CHAPPIE_API_TOKEN=token)
    live_turn = make_gemini_live_turn(key, model) if mode == "one-turn" else None
    app = create_recipe_app(isolated, offline_assistant, live_turn=live_turn, live_turn_limit=live_limit,
                            stream=connect_gemini(key, model) if mode == "conversation" else None,
                            text_provider=hosted_assistant(key, text) if text else None,
                            text_limit=text_limit, version=env.get("RENDER_GIT_COMMIT"), hosted=True,
                            identity=env.get("CHAPPIE_RECIPE_ENABLE_IDENTITY") == "consented")

    @app.get("/healthz")
    def health():
        headers = {"Cache-Control": "no-store"}
        commit = env.get("RENDER_GIT_COMMIT", "")
        if re.fullmatch(r"[a-f0-9]{40}", commit):
            headers["X-Recipe-Commit"] = commit
        return Response(status_code=204, headers=headers)

    return app


def main():
    app = create_hosted_recipe(os.environ, Path(tempfile.gettempdir()))
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "10000")),
                access_log=False, proxy_headers=False, ws_max_size=160000, ws_max_queue=8)


if __name__ == "__main__":
    main()
