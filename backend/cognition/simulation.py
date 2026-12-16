"""Offline peripheral contracts. Contains no driver, network or physical output."""
from dataclasses import dataclass
from typing import Protocol

from learning.sensory import record_observation


@dataclass(frozen=True)
class Observation:
    source: str
    sequence: int
    payload: bytes


class Peripheral(Protocol):
    def connect(self) -> None: ...
    def disconnect(self) -> None: ...
    def read(self) -> Observation | None: ...


class SimulatedPeripheral:
    def __init__(self, source: str):
        if source not in ("camera", "microphone"):
            raise ValueError("Source de simulation inconnue.")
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


def store_simulated_receipt(db, user_id: str, sample: Observation):
    """The caller owns the transaction. Raw sensor bytes never leave the adapter."""
    if (not isinstance(sample, Observation) or sample.source not in ("camera", "microphone")
            or type(sample.sequence) is not int or not 1 <= sample.sequence < 2**63
            or not isinstance(sample.payload, bytes) or not 0 < len(sample.payload) <= 1_048_576):
        raise ValueError("Observation simulée invalide.")
    return record_observation(
        db, user_id, "vision" if sample.source == "camera" else "audio",
        "Réception simulée sans interprétation.", "simulated_peripheral", confidence=0.0,
        metadata={"simulated": True, "device": sample.source, "sequence": sample.sequence,
                  "semantic_analysis_performed": False, "is_learned_fact": False},
    )


@dataclass(frozen=True)
class MotorCommand:
    sequence: int
    position: float  # normalized virtual joint position, from -1 to 1


@dataclass(frozen=True)
class MotorState:
    sequence: int
    position: float
    enabled: bool


class Actuator(Protocol):
    def enable(self) -> MotorState: ...
    def apply(self, command: MotorCommand) -> MotorState: ...
    def stop(self) -> MotorState: ...


class SimulatedActuator:
    """One virtual joint. Stop is latched until explicit reactivation."""

    def __init__(self):
        self._state = MotorState(0, 0.0, False)

    def enable(self) -> MotorState:
        self._state = MotorState(self._state.sequence, self._state.position, True)
        return self._state

    def stop(self) -> MotorState:
        self._state = MotorState(self._state.sequence, self._state.position, False)
        return self._state

    def apply(self, command: MotorCommand) -> MotorState:
        if not self._state.enabled:
            raise RuntimeError("Simulateur arrêté.")
        if (not isinstance(command, MotorCommand)
                or type(command.sequence) is not int
                or command.sequence != self._state.sequence + 1
                or type(command.position) not in (int, float)
                or not -1 <= command.position <= 1):
            raise ValueError("Commande simulée invalide ou hors séquence.")
        self._state = MotorState(command.sequence, float(command.position), True)
        return self._state
