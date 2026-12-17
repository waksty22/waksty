"""Run the isolated lexical recipe without contacting a provider."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_recipe_environment import build_environment
from accelerated_lexical_exercise import acquire_definition

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    teach = sub.add_parser("teach")
    teach.add_argument("word")
    teach.add_argument("meaning")
    teach.add_argument("--confirm", action="store_true", required=True)
    recall = sub.add_parser("recall")
    recall.add_argument("word")
    args = parser.parse_args()
    if args.action == "init":
        initialize_workspace(args.workspace)
        print(json.dumps({"initialized": True, "provider_calls": False}))
        return
    if args.action == "teach":
        result = acquire_definition(args.workspace, args.word, args.meaning, confirmed=args.confirm)
    else:
        from learning.language import normalize_word
        env = build_environment(args.workspace, {})
        uri = Path(env["CHAPPIE_SQLITE_PATH"]).as_uri() + "?mode=ro"
        with sqlite3.connect(uri, uri=True) as db:
            db.row_factory = sqlite3.Row
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_vocabulary'").fetchone()
            row = db.execute("SELECT word, meaning, state, exposure_count FROM personal_vocabulary WHERE user_id=? AND word=?", ("creator", normalize_word(args.word))).fetchone() if exists else None
            result = dict(row) if row else {"known": False}
    print(json.dumps(result, ensure_ascii=False))

if __name__ == "__main__":
    main()
