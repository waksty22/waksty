"""Source-level contract tests for cognitive-cycle integration gates."""
import ast
from pathlib import Path

SERVER_PATH = Path(__file__).resolve().parents[1] / "server.py"


def _source_and_tree():
    source = SERVER_PATH.read_text(encoding="utf-8")
    return source, ast.parse(source)


def _call_lines(tree, function_name):
    return [
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == function_name
    ]


def _enclosing_function(tree, line):
    candidates = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.lineno <= line <= node.end_lineno
    ]
    return min(candidates, key=lambda node: node.end_lineno - node.lineno)


def _ancestor_ifs(function, line):
    found = []

    def visit(node, ancestors):
        if isinstance(node, ast.If) and node.lineno <= line <= node.end_lineno:
            ancestors = ancestors + [node]
        if getattr(node, "lineno", 0) == line:
            found.extend(ancestors)
        for child in ast.iter_child_nodes(node):
            visit(child, ancestors)

    visit(function, [])
    return found


def test_chat_cycle_is_recorded_only_after_turn_save_and_learning_success():
    source, tree = _source_and_tree()
    lines = _call_lines(tree, "record_completed_cognitive_cycle")
    chat_line = min(lines)
    function = _enclosing_function(tree, chat_line)
    assert function.name == "run_brain"

    save_lines = _call_lines(tree, "save_conversation_turn")
    assert any(function.lineno <= line < chat_line for line in save_lines)

    guards = _ancestor_ifs(function, chat_line)
    guard_text = [ast.unparse(node.test) for node in guards]
    assert any("cognitive_cycle_storage_enabled" in item for item in guard_text)
    assert any("learning_succeeded" in item for item in guard_text)
    assert any("saved_turn_id is not None" in item for item in guard_text)


def test_live_cycle_requires_confirmed_persisted_turn_and_successful_refresh():
    source, tree = _source_and_tree()
    lines = _call_lines(tree, "record_completed_cognitive_cycle")
    live_line = max(lines)
    function = _enclosing_function(tree, live_line)
    assert function.name != "run_brain"

    guards = _ancestor_ifs(function, live_line)
    combined = " ".join(ast.unparse(node.test) for node in guards)
    for required in (
        "refresh_succeeded", "live_turn_persisted",
        "confirmed_user_text", "cognitive_cycle_storage_enabled",
    ):
        assert required in combined


def test_cycle_storage_schema_remains_explicit_opt_in():
    _, tree = _source_and_tree()
    init_calls = _call_lines(tree, "init_cognitive_cycle_tables")
    assert len(init_calls) == 1
    function = _enclosing_function(tree, init_calls[0])
    assert function.name == "init_db"
    guards = _ancestor_ifs(function, init_calls[0])
    assert any(
        "cognitive_cycle_storage_enabled" in ast.unparse(node.test)
        for node in guards
    )
