import sys
import sqlite3
from pathlib import Path
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_lexical_exercise import acquire_definition

def test_one_confirmed_exposure_persists(tmp_path):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    result = acquire_definition(workspace, "zibou", "objet fictif bleu", confirmed=True)
    assert result["state"] == "usable"
    assert result["exposure_count"] == 1
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT word, meaning, state, exposure_count FROM personal_vocabulary").fetchall() == [
            ("zibou", "objet fictif bleu", "usable", 1)]
    with pytest.raises(ValueError):
        acquire_definition(workspace, "zibou", "autre définition", confirmed=True)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT meaning FROM personal_vocabulary").fetchone()[0] == "objet fictif bleu"

def test_unconfirmed_teaching_rejected(tmp_path):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    with pytest.raises(ValueError):
        acquire_definition(workspace, "zibou", "objet fictif", confirmed=False)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
