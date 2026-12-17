import sys
from pathlib import Path
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_lexical_exercise import acquire_definition
from accelerated_dialogue_context import personal_context

def test_context_contains_only_taught_definitions(tmp_path):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    assert personal_context(workspace)["personal_definitions"] == []
    acquire_definition(workspace, "zibou", "objet fictif bleu", confirmed=True)
    before = database.read_bytes()
    assert personal_context(workspace)["personal_definitions"] == [
        {"word": "zibou", "meaning": "objet fictif bleu"}]
    assert database.read_bytes() == before
