import sys
import sqlite3
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_confirmed_teaching import teach_confirmed_turn

def test_confirmed_turn(tmp_path):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    row = teach_confirmed_turn(workspace, "zibou désigne un objet bleu.", "zibou", "un objet bleu", confirmed=True)
    assert row["state"] == "usable"
    assert row["exposure_count"] == 1
    with pytest.raises(ValueError):
        teach_confirmed_turn(workspace, "zibou désigne un objet rouge.", "zibou", "un objet rouge", confirmed=True)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT meaning FROM personal_vocabulary WHERE word='zibou'").fetchone()[0] == "un objet bleu"

@pytest.mark.parametrize("text", ["zibou désigne un objet bleu ?", "zibou désigne peut-être un objet bleu.", "zibou désigne un objet rouge."])
def test_invalid_lesson_rolls_back(tmp_path, text):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    with pytest.raises(ValueError):
        teach_confirmed_turn(workspace, text, "zibou", "un objet bleu", confirmed=True)
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM personal_vocabulary").fetchone()[0] == 0
