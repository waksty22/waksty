import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_recipe_environment import build_environment
from accelerated_runtime_guard import validate_runtime_environment

@pytest.fixture
def recipe(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    return workspace, env

def test_valid_recipe(recipe):
    workspace, env = recipe
    assert validate_runtime_environment(env) == workspace.resolve()

@pytest.mark.parametrize("key,value", [
    ("TURSO_AUTH_TOKEN", "synthetic"),
    ("LIBSQL_URL", "synthetic"),
    ("CHAPPIE_STORAGE_BACKEND", "turso"),
    ("PYTHON_DOTENV_DISABLED", "0"),
    ("CHAPPIE_PROFILE", "natural"),
    ("CHAPPIE_OWNER_ID", "other"),
])
def test_reject_unsafe_configuration(recipe, key, value):
    _, env = recipe
    env[key] = value
    with pytest.raises(ValueError):
        validate_runtime_environment(env)

def test_reject_other_database(recipe, tmp_path):
    _, env = recipe
    other = tmp_path / "other.sqlite3"
    other.touch()
    env["CHAPPIE_SQLITE_PATH"] = str(other)
    with pytest.raises(ValueError):
        validate_runtime_environment(env)
