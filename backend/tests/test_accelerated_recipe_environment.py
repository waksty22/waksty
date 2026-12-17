import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "accelerated_recipe_environment.py"
spec = importlib.util.spec_from_file_location("accelerated_recipe_environment", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def test_environment_excludes_production_credentials(tmp_path):
    (tmp_path / "recipe.json").write_text(json.dumps({"purpose": "accelerated_validation", "database": "recipe.sqlite3"}))
    (tmp_path / "recipe.sqlite3").touch()
    inherited = {"PATH": "example", "TURSO_DATABASE_URL": "production",
                 "TURSO_AUTH_TOKEN": "secret", "GEMINI_API_KEY": "secret",
                 "CHAPPIE_API_TOKEN": "production", "CHAPPIE_SQLITE_PATH": "production"}
    env = module.build_environment(tmp_path, inherited)
    assert env["CHAPPIE_STORAGE_BACKEND"] == "sqlite"
    assert env["CHAPPIE_SQLITE_PATH"] == str(tmp_path.resolve() / "recipe.sqlite3")
    assert env["CHAPPIE_API_TOKEN"] != inherited["CHAPPIE_API_TOKEN"]
    assert not {"TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "GEMINI_API_KEY"} & env.keys()

def test_rejects_manifest_pointing_outside_workspace(tmp_path):
    (tmp_path / "recipe.json").write_text(json.dumps({"purpose": "accelerated_validation", "database": "../production.sqlite3"}))
    with pytest.raises(ValueError):
        module.build_environment(tmp_path, {})
