"""Offline recipe process environment. No server launch or provider integration."""
from pathlib import Path
import json
import secrets

def build_environment(workspace: Path, inherited: dict[str, str]) -> dict[str, str]:
    workspace = workspace.resolve(strict=True)
    manifest_path = workspace / "recipe.json"
    if manifest_path.is_symlink() or not manifest_path.is_file() or manifest_path.stat().st_nlink != 1:
        raise ValueError("Recipe manifest must be an independent regular file")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("purpose") != "accelerated_validation" or manifest.get("database") != "recipe.sqlite3":
        raise ValueError("Invalid recipe workspace")
    database = workspace / "recipe.sqlite3"
    if database.is_symlink() or not database.is_file() or database.stat().st_nlink != 1:
        raise ValueError("Recipe database must be an independent regular file")
    env = {key: inherited[key] for key in ("PATH", "SystemRoot", "WINDIR") if key in inherited}
    env.update(CHAPPIE_STORAGE_BACKEND="sqlite",
               CHAPPIE_OWNER_ID="creator",
               CHAPPIE_DATA_DIR=str(workspace),
               CHAPPIE_SQLITE_PATH=str(database),
               CHAPPIE_TIMEZONE="UTC",
               CHAPPIE_API_TOKEN=secrets.token_urlsafe(32),
               PYTHON_DOTENV_DISABLED="1")
    return env
