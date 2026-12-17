import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_dialogue import respond
from accelerated_dialogue_context import personal_context

def test_dialogue_learning_and_recall(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    def assistant(message, context):
        assert context["personal_definitions"] == [{"word":"zibou","meaning":"un objet bleu"}]
        return "Zibou désigne un objet bleu."
    first = respond(workspace, "zibou désigne un objet bleu.", assistant, lesson=("zibou","un objet bleu"))
    assert first["personal_learning"]
    second = respond(workspace, "Que signifie zibou ?", assistant)
    assert not second["personal_learning"]
    assert second["reply"] == first["reply"]

def test_generated_claim_not_learned(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    respond(workspace, "Bonjour", lambda message, context: "Zibou désigne un objet rouge.")
    assert personal_context(workspace)["personal_definitions"] == []

def test_invalid_lesson_never_reaches_assistant(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    def assistant(*args):
        pytest.fail("Invalid lesson reached assistant")
    with pytest.raises(ValueError):
        respond(workspace, "zibou désigne un objet bleu ?", assistant, lesson=("zibou","un objet bleu"))
