"""Offline dialogue adapter. No external provider is invoked by this module."""
from pathlib import Path
from typing import Callable
from accelerated_dialogue_context import personal_context
from accelerated_confirmed_teaching import teach_confirmed_turn

def respond(workspace: Path, message: str, assistant: Callable, *, lesson: tuple[str, str] | None = None):
    if not isinstance(message, str) or not message.strip():
        raise ValueError("A message is required")
    if lesson is not None:
        teach_confirmed_turn(workspace, message, lesson[0], lesson[1], confirmed=True)
    context = personal_context(workspace)
    answer = assistant(message, context)
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("Language assistance returned no response")
    return {"reply": answer, "profile": "ultra_intelligent_recipe", "personal_learning": lesson is not None}
