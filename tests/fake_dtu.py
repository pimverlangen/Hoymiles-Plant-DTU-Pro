"""A fake DTU-Pro that answers holding-register reads like the real one (dtu_type 0)."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    import threading

DTU_SERIAL = "10f700000001"
PORT_RECORD_START = 0x1000
PORT_RECORD_STRIDE = 40
DTU_SERIAL_ADDRESS = 0x2000


@dataclass
class FakePort:
    """One port record, in the units the DTU uses."""

    serial_number: str
    port_number: int
    pv_voltage: float = 30.0
    pv_current: float = 5.0
    grid_voltage: float = 230.0
    grid_frequency: float = 50.0
    pv_power: float = 150.0
    today_production: int = 0
    total_production: int = 1_000_000
    temperature: float = 20.0
    operating_status: int = 3
    alarm_code: int = 0
    alarm_count: int = 0
    link_status: int = 1

    def to_bytes(self) -> bytes:
        """Pack the record the way the DTU sends it, 40 bytes."""
        return (
            struct.pack(">B", 0x3C)
            + bytes.fromhex(self.serial_number)
            + struct.pack(
                ">BHHHHHHIhHHHB",
                self.port_number,
                round(self.pv_voltage * 10),
                round(self.pv_current * 100),
                round(self.grid_voltage * 10),
                round(self.grid_frequency * 100),
                round(self.pv_power * 10),
                self.today_production,
                self.total_production,
                round(self.temperature * 10),
                self.operating_status,
                self.alarm_code,
                self.alarm_count,
                self.link_status,
            )
            + bytes(7)
        )


def make_ports(serials: list[str], ports_per_inverter: int = 4) -> list[FakePort]:
    """Return linked ports for inverters with the given serial numbers."""
    return [
        FakePort(serial_number=serial, port_number=port_number)
        for serial in serials
        for port_number in range(1, ports_per_inverter + 1)
    ]


class FakeReadResponse:
    """The parts of a pymodbus read response the client uses."""

    def __init__(self, data: bytes) -> None:
        """Hold the register bytes."""
        self._data = data

    def isError(self) -> bool:  # noqa: N802
        """Report success, like pymodbus does."""
        return False

    def encode(self) -> bytes:
        """Return the byte count followed by the register bytes."""
        return bytes([len(self._data)]) + self._data


@dataclass
class FakeDTU:
    """Serves port records and the DTU serial number, and counts what it was asked."""

    ports: list[FakePort]
    serial_number: str = DTU_SERIAL
    connections: int = 0
    requests: list[int] = field(default_factory=list)
    error: Exception | None = None
    block_until: threading.Event | None = None

    def create_client(self, *_args: object) -> FakeModbusClient:
        """Stand in for create_modbus_tcp_client."""
        return FakeModbusClient(self)

    def read(self, address: int, count: int) -> FakeReadResponse:
        """Answer a holding-register read."""
        self.requests.append(address)
        if self.block_until is not None:
            self.block_until.wait(timeout=5)
        if self.error is not None:
            raise self.error
        if address == DTU_SERIAL_ADDRESS:
            return FakeReadResponse(bytes.fromhex(self.serial_number))
        index = (address - PORT_RECORD_START) // PORT_RECORD_STRIDE
        if index >= len(self.ports):
            return FakeReadResponse(bytes(count * 2))
        return FakeReadResponse(self.ports[index].to_bytes()[: count * 2])


class FakeModbusClient:
    """The parts of pymodbus.client.ModbusTcpClient the client uses."""

    def __init__(self, dtu: FakeDTU) -> None:
        """Connect to the fake DTU."""
        self._dtu = dtu

    def __enter__(self) -> Self:
        """Open a connection."""
        self._dtu.connections += 1
        return self

    def __exit__(self, *_args: object) -> None:
        """Close the connection."""

    def read_holding_registers(
        self, address: int, *, count: int, device_id: int
    ) -> FakeReadResponse:
        """Read holding registers."""
        return self._dtu.read(address, count)
