"""Prototype contract for future peripheral adapters; no hardware or network."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.simulation import (
    Observation, Peripheral, SimulatedPeripheral, SimulatedActuator, Actuator,
    MotorCommand, store_simulated_receipt,
)
from cognition.shared_brain import get_shared_brain_snapshot
from learning.sensory import init_sensory_tables, list_observations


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


def test_reconnected_devices_feed_shared_memory_without_teaching_or_storing_bytes(tmp_path):
    path = tmp_path / "device.sqlite"
    db = sqlite3.connect(path)
    init_sensory_tables(db)
    for name in ("camera", "microphone"):
        device = SimulatedPeripheral(name)
        for _ in range(2):
            device.connect()
            store_simulated_receipt(db, "simulation", device.read())
            device.disconnect()
    db.commit()
    db.close()
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        observations = list_observations(db, "simulation")
        assert {(item["modality"], item["metadata"]["sequence"]) for item in observations} == {
            ("vision", 1), ("vision", 2), ("audio", 1), ("audio", 2),
        }
        brain = get_shared_brain_snapshot(db, "simulation")
        assert len(brain["sensory_observations"]) == 4
        assert not brain["world_entities"] and not brain["vocabulary"]
        assert not get_shared_brain_snapshot(db, "creator")["sensory_observations"]
        assert not any("synthetic" in line for line in db.iterdump())
    finally:
        db.close()


@pytest.mark.parametrize("sample", [
    Observation("camera", True, b"x"), Observation("camera", 0, b"x"),
    Observation("unknown", 1, b"x"), Observation("microphone", 1, b""),
    Observation("camera", 1, b"x" * 1_048_577),
])
def test_bad_input_rejected_before_storage(sample):
    with pytest.raises(ValueError):
        store_simulated_receipt(None, "owner", sample)


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), -1.01, 1.01, "0"])
def test_virtual_actuator_stop_replay_and_bounds(value):
    drive: Actuator = SimulatedActuator()
    with pytest.raises(RuntimeError):
        drive.apply(MotorCommand(1, 0.5))
    drive.enable()
    for seq, position in [(True, 0.0), (1, value), (2, 0.1)]:
        with pytest.raises(ValueError):
            drive.apply(MotorCommand(seq, position))
    assert drive.apply(MotorCommand(1, -0.5)).position == -0.5
    assert not drive.stop().enabled
    with pytest.raises(RuntimeError):
        drive.apply(MotorCommand(2, 1))
    assert drive.enable().position == -0.5
    with pytest.raises(ValueError):
        drive.apply(MotorCommand(1, -0.5))
    assert drive.apply(MotorCommand(2, 0.75)).sequence == 2
