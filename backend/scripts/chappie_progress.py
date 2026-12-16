"""Generate the French acceptance tables from the two independent rubrics."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "backend/docs"
REGISTRY = DOCS / "chappie_objectifs.json"
TRACKER = DOCS / "CHAPPIE_SUIVI_FINALISATION.md"
START = "<!-- début des tableaux générés -->"
END = "<!-- fin des tableaux générés -->"
SECTIONS = (
    "Architecture cognitive", "Mémoire autobiographique", "Apprentissage et langage",
    "Communication et fluidité (pause)", "Vision et audition", "Environnement et raisonnement",
    "Personnalité et émotions", "Autonomie cognitive", "Interface et préparation robotique",
)
SIZES = (5, 6, 6, 7, 5, 5, 5, 5, 6)
DONE = {"auto", "simulation", "réel"}


def percent(count, total):
    return f"{100 * count / total:.1f} %".replace(".", ",")


def require(ok, label):
    if not ok:
        raise ValueError(f"Registre incohérent pour {label}")


def render(data):
    entries = data["objectives"]
    expected = [f"{letter}{i}" for letter, size in zip("ABCDEFGHI", SIZES)
                for i in range(1, size + 1)]
    require([entry["id"] for entry in entries] == expected, "identifiants")
    baseline = data["baseline"]
    require(baseline == [2, 4, 3, 3, 1, 3, 2, 4, 1], "point de départ")
    completed = set()
    for entry in entries:
        key = entry["id"]
        require(entry["state"] in DONE | {"pause", "partiel", "à faire", "bloqué"}, key)
        require(entry["description"] and entry["acceptance"] and type(entry["human_required"]) is bool, key)
        require(entry["real_world_verified"] == (entry["state"] == "réel"), key)
        for path in entry["evidence"]:
            require(path.startswith("backend/") and ".." not in Path(path).parts and (ROOT/path).is_file(), key)
        require(set(entry["tests"]) <= set(entry["evidence"]), key)
        if entry["state"] in DONE:
            require(entry["tests"] and re.fullmatch("[0-9a-f]{40}", entry["validated_commit"] or "")
                    and entry["pull_request"] > 0 and not entry["dependencies"], key)
            completed.add(key)
        else:
            require(entry["dependencies"], key)
    lines = [START, "## Checklist de finalisation", "",
             "| Étape | Validés | Progression | Évolution |", "|---|---:|---:|---:|"]
    for letter, name, size, before in zip("ABCDEFGHI", SECTIONS, SIZES, baseline):
        n = sum(key[0] == letter for key in completed)
        delta = n - before
        lines.append(f"| {name} | {n}/{size} | {percent(n,size)} | {delta:+d} |".replace("+0 |", "0 |"))
    n = len(completed)
    lines += [f"| **GLOBAL CHECKLIST** | **{n}/50** | **{percent(n,50)}** | **{n-sum(baseline):+d}** |",
              "", "## Référentiel officiel avant robot", "",
              f"[Preuves du socle de 69 critères](https://github.com/waksty22/waksty/blob/{data['official']['source']}/backend/docs/CHAPPIE_SUIVI_FINALISATION.md). "
              "Les compléments ci-dessous sont comptés une seule fois dans ce référentiel.", "",
              "| Domaine | Validés | Progression | Preuves complémentaires | Reste à valider |",
              "|---|---:|---:|---|---|"]
    rows = data["official"]["rows"]
    require(len(rows) == 12 and sum(r["baseline"] for r in rows) == 69
            and sum(r["total"] for r in rows) == 84, "référentiel officiel")
    total = 0
    for row in rows:
        extra = row["extra"]
        n = row["baseline"] + len(extra)
        require(n + len(row["remaining"]) == row["total"], row["title"])
        require(all(item["objective"] in completed and item["result"] for item in extra), row["title"])
        total += n
        evidence = " · ".join(f"{e['objective']} {e['result']}" for e in extra) or "—"
        remaining = " · ".join(row["remaining"]) or "—"
        lines.append(f"| {row['title']} | {n}/{row['total']} | {percent(n,row['total'])} | {evidence} | {remaining} |")
    lines += [f"| **TOTAL** | **{total}/84** | **{percent(total,84)}** | **{total-69:+d}** | |",
              "", "## Décisions par objectif", "",
              "| ID | Objectif | État | Tests du lot ou source | Dépendance restante |",
              "|---|---|---|---|---|"]
    for e in entries:
        links = " · ".join(f"[{Path(p).name.removeprefix('test_')}](../{p[8:]})" for p in e["evidence"])
        lines.append(f"| {e['id']} | {e['description']} | {e['state']} | {links or '—'} | {e['dependencies'] or '—'} |")
    return "\n".join([*lines, END])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    body = TRACKER.read_text(encoding="utf-8")
    require(body.count(START) == body.count(END) == 1 and body.index(START) < body.index(END), "balises")
    tables = render(json.loads(REGISTRY.read_text(encoding="utf-8")))
    new = body.split(START)[0] + tables + body.split(END)[1]
    if args.check:
        require(body == new, "tableaux périmés")
    else:
        TRACKER.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    main()
