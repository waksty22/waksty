"""Create an empty private recipe workspace; does not launch Chappie."""
import argparse
import json
import os
from pathlib import Path
import sqlite3

def initialize_workspace(destination: Path) -> Path:
    destination = destination.expanduser().absolute()
    # Never reuse an existing directory, database or symlink.
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    database = destination / "recipe.sqlite3"
    fd = os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA user_version = 0")
    manifest = destination / "recipe.json"
    with manifest.open("x", encoding="utf-8") as handle:
        json.dump({"purpose": "accelerated_validation", "database": database.name,
                   "production_access": False, "provider_calls": False,
                   "runtime_integration": False}, handle, indent=2)
    return database

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    initialize_workspace(args.destination)
    print("Empty recipe workspace created. Runtime integration not enabled.")

if __name__ == "__main__":
    main()
