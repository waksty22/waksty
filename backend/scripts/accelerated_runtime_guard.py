"""Configuration checks for an isolated recipe runtime; not a sandbox."""
from pathlib import Path
from accelerated_recipe_environment import build_environment

def validate_runtime_environment(env: dict[str, str]) -> Path:
    if env.get("CHAPPIE_PROFILE") != "ultra_intelligent_recipe":
        raise ValueError("Explicit recipe profile required")
    if any(value for key, value in env.items() if key.upper().startswith(("TURSO_", "LIBSQL_"))):
        raise ValueError("Remote storage credentials forbidden")
    if env.get("CHAPPIE_STORAGE_BACKEND") != "sqlite":
        raise ValueError("Local SQLite required")
    if env.get("PYTHON_DOTENV_DISABLED") != "1":
        raise ValueError("Dotenv loading must be disabled")
    workspace = Path(env["CHAPPIE_DATA_DIR"]).resolve(strict=True)
    expected = build_environment(workspace, {})
    if Path(env["CHAPPIE_SQLITE_PATH"]).resolve(strict=True) != Path(expected["CHAPPIE_SQLITE_PATH"]):
        raise ValueError("Database must match recipe workspace")
    if env.get("CHAPPIE_OWNER_ID") != "creator":
        raise ValueError("Unexpected recipe identity")
    return workspace
