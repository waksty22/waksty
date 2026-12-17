import sys
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_gemini_assistant import create_gemini_assistant

def test_disabled_provider():
    with pytest.raises(ValueError):
        create_gemini_assistant(None, "test-model")

def test_provider_payload(monkeypatch):
    types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
    monkeypatch.setitem(sys.modules, "google", SimpleNamespace(genai=SimpleNamespace(types=types)))
    monkeypatch.setitem(sys.modules, "google.genai", SimpleNamespace(types=types))
    calls = []
    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text="Bonjour")
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    assistant = create_gemini_assistant(client, "test-model", enabled=True)
    assert assistant("Salut", {"personal_definitions":[]}) == "Bonjour"
    assert len(calls) == 1
    assert calls[0]["model"] == "test-model"
    assert json.loads(calls[0]["contents"]) == {"user_message":"Salut","personal_definitions":[]}
    assert calls[0]["config"]["max_output_tokens"] == 256
    assert "tools" not in calls[0]["config"]
