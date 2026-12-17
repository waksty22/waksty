"""Boot the existing portability acceptance exercise with recipe isolation."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from accelerated_recipe_workspace import initialize_workspace
from accelerated_recipe_environment import build_environment

def verify():
    backend = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="chappie-accelerated-") as root:
        workspace = Path(root) / "recipe"
        initialize_workspace(workspace)
        env = build_environment(workspace, dict(os.environ))
        # Existing portability exercise uses its own isolated child databases.
        result = subprocess.run(
            [sys.executable, "-I", str(backend / "scripts" / "verify_local_portability.py")],
            cwd=workspace, env=env, timeout=180, check=False,
        )
        if result.returncode:
            raise RuntimeError("Isolated portability exercise failed")
        print("Offline portability exercise passed; accelerated runtime not yet integrated.")

if __name__ == "__main__":
    verify()
