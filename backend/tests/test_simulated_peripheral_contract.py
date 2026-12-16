"""Prototype contract for future peripheral adapters; no hardware or network."""
from dataclasses import dataclass
from typing import Protocol

import pytest


@dataclass(frozen=True)
class Observation:
    source: str
    sequence: int
    payload: bytes


class Peripheral(Protocol):
    def read(self) -> Observation | None: ...


class SimulatedPeripheral:
    def __init__(self, source: str):
        self.source = source
        self.connected = False
        self.sequence = 0

    def connect(self):
        self.connected = True

    def disconnect(self):
        self.connected = False

    def read(self):
        if not self.connected:
            return None
        self.sequence += 1
        return Observation(self.source, self.sequence, b"synthetic")


@pytest.mark.parametrize("source", ["camera", "microphone"])
def test_disconnect_and_reconnect(source):
    device = SimulatedPeripheral(source)
    assert device.read() is None
    device.connect()
    assert device.read() == Observation(source, 1, b"synthetic")
    device.disconnect()
    assert device.read() is None
    device.connect()
    assert device.read() == Observation(source, 2, b"synthetic")


def test_disconnected_device_does_not_prevent_other_observations():
    camera = SimulatedPeripheral("camera")
    microphone = SimulatedPeripheral("microphone")
    camera.connect()
    microphone.connect()
    camera.disconnect()
    devices: list[Peripheral] = [camera, microphone]
    observations = [item for device in devices if (item := device.read()) is not None]
    assert observations == [Observation("microphone", 1, b"synthetic")]
