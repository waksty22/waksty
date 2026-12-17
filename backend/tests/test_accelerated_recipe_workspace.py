import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "accelerated_recipe_workspace.py"
spec = importlib.util.spec_from_file_location("accelerated_recipe_workspace", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def test_creates_empty_independent_database(tmp_path):
    source = tmp_path / "source.sqlite3"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE memories (value TEXT)")
        connection.execute("INSERT INTO memories VALUES ('original')")
    original = source.read_bytes()
    database = module.initialize_workspace(tmp_path / "recipe")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
    assert source.read_bytes() == original
    manifest = json.loads((database.parent / "recipe.json").read_text())
    assert manifest["runtime_integration"] is False
    assert manifest["provider_calls"] is False

def test_refuses_existing_workspace(tmp_path):
    existing = tmp_path / "recipe"
    existing.mkdir()
    marker = existing / "keep"
    marker.write_text("unchanged")
    with pytest.raises(FileExistsError):
        module.initialize_workspace(existing)
    assert marker.read_text() == "unchanged"
