"""No device required. Only the local USB routing contract is simulated."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import accelerated_android as usb


@pytest.mark.parametrize(
    "route,cleanup",
    [
        ("UsbFfs tcp:8765 tcp:8765", True),
        ("UsbFfs tcp:8765 tcp:9876", False),
        ("UsbFfs tcp:9999 tcp:8765", False),
        ("", False),
    ],
)
def test_forwarding_never_replaces_other_routes(monkeypatch, route, cleanup):
    calls = []

    def adb(*args):
        calls.append(args)
        return "synthetic" if args[0] == "-d" else route

    monkeypatch.setattr(usb, "_adb", adb)
    device = ("-s", "synthetic", "reverse")
    with pytest.raises(KeyboardInterrupt), usb.android_usb(8765):
        assert calls == [
            ("-d", "get-serialno"),
            (*device, "--no-rebind", "tcp:8765", "tcp:8765"),
        ]
        raise KeyboardInterrupt
    assert calls[2] == (*device, "--list")
    assert calls[3:] == ([(*device, "--remove", "tcp:8765")] if cleanup else [])


@pytest.mark.parametrize("serial", ["", "unknown", "many devices", "occupied"])
def test_failed_usb_setup_fails_closed(monkeypatch, serial):
    def adb(*args):
        if args[0] == "-d":
            return serial
        assert serial == "occupied" and "--no-rebind" in args
        raise subprocess.CalledProcessError(1, "adb")

    monkeypatch.setattr(usb, "_adb", adb)
    with pytest.raises(RuntimeError, match="USB"), usb.android_usb(8765):
        pytest.fail("No authorized phone or unavailable route")
