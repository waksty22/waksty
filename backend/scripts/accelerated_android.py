"""Optional local route for an explicitly authorized Android USB device."""

import shutil
import subprocess
import sys
from contextlib import contextmanager


def _adb(*args):
    path = shutil.which("adb")
    if not path:
        raise FileNotFoundError("Android Platform Tools")
    return subprocess.run(
        [path, *args], check=True, capture_output=True, timeout=10, text=True
    ).stdout.strip()


@contextmanager
def android_usb(port):
    """Use one attached USB device. Never overwrite or remove another tunnel."""
    endpoint = f"tcp:{port}"
    try:
        # Capture one specific serial so reconnection cannot switch the target.
        serial = _adb("-d", "get-serialno")
        if not serial or serial == "unknown" or any(c.isspace() for c in serial):
            raise ValueError("Missing USB device")
        device = ("-s", serial, "reverse")
        _adb(*device, "--no-rebind", endpoint, endpoint)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError(
            "Accès USB indisponible. Vérifie Android Platform Tools, l’autorisation "
            "du PC, le câble, la présence d’un seul téléphone et le port choisi."
        ) from error
    try:
        yield
    finally:
        try:
            routes = _adb(*device, "--list").splitlines()
            if any(row.split()[-2:] == [endpoint, endpoint] for row in routes):
                _adb(*device, "--remove", endpoint)
        except (OSError, subprocess.SubprocessError):
            print(
                "Fermeture du lien USB non confirmée. Débranche le câble.",
                file=sys.stderr,
            )
