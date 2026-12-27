"""Build the portable recipe from tracked, allowlisted files at HEAD only."""

import argparse
import io
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
MODULES = (
    "cognition",
    "learning",
    "memory",
    "world",
    "diagnostics",
    "storage",
    "utils",
)
ASSETS = (
    "backend/static/js/live-audio-vad.js",
    "backend/static/chappie-hero.png",
    "backend/scripts/accelerated_revision.txt",
    "backend/docs/chappie_objectifs.json",
    "backend/docs/CEUI_RECETTE_40.md",
    "backend/docs/RECETTE_ENFANT.md",
    "backend/docs/CEUI_CORRECTIFS_26.md",
    "backend/docs/RECETTE_AVANT_ROBOT.md",
    "backend/docs/ACCELERATED_VALIDATION.md",
    "backend/docs/G4_OBSERVATION_LONGITUDINALE.md",
    "backend/tests/__init__.py",
    "backend/tests/test_sound_events.py",
    "backend/tests/test_scene_context.py",
    "backend/tests/test_dialogue_plan.py",
    "backend/tests/test_sequence_questions.py",
    "backend/tests/test_volunteer_features.py",
    "backend/requirements-accelerated-hosted.txt",
)


def package(destination, *, normal_candidate=None):
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            sha,
            *ASSETS,
            *(f"backend/{name}/*.py" for name in MODULES),
            "backend/scripts/*accelerated*.py",
            "backend/scripts/accelerated_recipe_ui",
            "backend/tests/test_accelerated*.py",
            "backend/recipe_pc",
        ],
        cwd=ROOT,
    )
    files = {}
    if normal_candidate:
        from compare_recipe_profiles import NORMAL
        import re
        if not re.fullmatch("[0-9a-f]{40}", normal_candidate) or normal_candidate in (sha, NORMAL):
            raise ValueError("Distinct normal candidate SHA required")
        files["laboratoire/candidat.txt"] = normal_candidate.encode()
        for revision in (NORMAL, normal_candidate, sha):
            # Include only tracked code and a static asset required for mounting
            # FastAPI in the offline normal G4 harness. No private workspace.
            members = ["backend/server.py", "backend/static/chappie-hero.png",
                       *(f"backend/{name}/*.py" for name in MODULES)]
            if revision == NORMAL:
                members.append("backend/scripts/observe_g4_longitudinal.py")
            else:
                members.extend(("backend/tests/__init__.py", "backend/tests/test_sound_events.py"))
            if revision == sha:
                members.extend(("backend/scripts/*accelerated*.py", "backend/docs/chappie_objectifs.json",
                                "backend/scripts/accelerated_recipe_ui", "backend/static/js/live-audio-vad.js"))
            files[f"laboratoire/{revision}.zip"] = subprocess.check_output(
                ["git", "archive", "--format=zip", revision, *members], cwd=ROOT
            )
        for path in ("backend/recipe_pc/laboratoire.py", "backend/scripts/compare_recipe_profiles.py"):
            name = "laboratoire.py" if path.endswith("/laboratoire.py") else path
            files[name] = subprocess.check_output(["git", "show", f"{sha}:{path}"], cwd=ROOT)

    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        for member in source.infolist():
            if member.is_dir():
                continue
            path = PurePosixPath(member.filename)
            data = source.read(member)
            if path.parent == PurePosixPath("backend/recipe_pc"):
                if path.name == "Chappie-Laboratoire.cmd" and not normal_candidate:
                    continue
                if (
                    path.name
                    not in {"demarrer.py", "LIRE-MOI.txt", "ESSAIS-ANDROID.md"}
                    and path.suffix != ".cmd"
                ):
                    continue
                path = PurePosixPath(path.name)
                data = data.replace(b"@REVISION@", sha.encode())
                if path.suffix == ".cmd":
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            elif str(path) not in ASSETS and path.suffix not in {
                ".py",
                ".js",
                ".css",
                ".html",
            }:
                continue
            files[str(path)] = data

    if files["backend/scripts/accelerated_revision.txt"].decode().strip() != sha:
        raise RuntimeError("Missing or incorrect archive revision")
    if (
        len([name for name in files if name.endswith(".cmd")]) != (8 if normal_candidate else 7)
        or "demarrer.py" not in files
    ):
        raise RuntimeError("Incomplete launchers")
    guide = files["backend/docs/RECETTE_ENFANT.md"].decode()
    files["ESSAIS-ANDROID.md"] += guide[
        guide.index("## Essais ciblés") : guide.index("## Reprise vérifiable")
    ].encode()
    with zipfile.ZipFile(destination, "x") as output:
        for name, data in sorted(files.items()):
            # Fixed member timestamps for byte-for-byte reproduction on the same toolchain.
            info = zipfile.ZipInfo(f"Chappie-{sha[:10]}/{name}")
            output.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    print(f"{sha} · {len(files)} fichiers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--normal-candidate", help="Include standalone comparison and local G4 lab")
    args = parser.parse_args()
    package(args.destination, normal_candidate=args.normal_candidate)
