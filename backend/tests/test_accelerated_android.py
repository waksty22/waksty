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


def test_real_loopback_immediate_restart_without_stealing_active_socket():
    import socket

    from run_accelerated_browser_recipe import local_listener

    with local_listener(0) as listener:
        address = listener.getsockname()
        assert address[0] == "127.0.0.1"
        with pytest.raises(OSError):
            local_listener(address[1]).close()
        with socket.create_connection(address, timeout=2) as client:
            conn, _ = listener.accept()
            with conn:
                # The server closes first and leaves a TCP connection in TIME_WAIT.
                conn.shutdown(socket.SHUT_WR)
                assert client.recv(1) == b""
    with local_listener(address[1]) as reopened:
        assert reopened.getsockname() == address


def test_launcher_ctrl_c_closes_route_and_socket(tmp_path, monkeypatch):
    import socket

    import run_accelerated_browser_recipe as launcher
    from accelerated_recipe_workspace import initialize_workspace

    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    with launcher.local_listener(0) as listener:
        port = listener.getsockname()[1]
    calls = []

    def adb(*args):
        calls.append(args)
        return "mock" if args[0] == "-d" else f"UsbFfs tcp:{port} tcp:{port}"

    def interrupt(server, *, sockets):
        assert sockets[0].getsockname() == ("127.0.0.1", port)
        assert sockets[0].getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
        raise KeyboardInterrupt

    monkeypatch.setattr(usb, "_adb", adb)
    monkeypatch.setattr(launcher, "getpass", lambda prompt: "x" * 40)
    monkeypatch.setattr(
        sys, "argv", ["recipe", str(workspace), "--android-usb", "--port", str(port)]
    )
    monkeypatch.setattr(launcher.uvicorn.Server, "run", interrupt)
    launcher.main()
    assert calls[-1] == ("-s", "mock", "reverse", "--remove", f"tcp:{port}")
    with launcher.local_listener(port):
        pass
