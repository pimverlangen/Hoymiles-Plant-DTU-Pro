"""Tests for the Modbus client reading the DTU."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

from custom_components.hoymiles_dtu.hoymiles.client import HoymilesModbusTCP

from .fake_dtu import DTU_SERIAL, DTU_SERIAL_ADDRESS, FakeDTU, make_ports


def test_plant_data_reads_each_poll_over_one_connection() -> None:
    """A poll opens one connection, and the DTU serial number is read only once."""
    dtu = FakeDTU(ports=make_ports(["116400000001", "116400000002"]))
    client = HoymilesModbusTCP("dtu.local")

    with patch(
        "custom_components.hoymiles_dtu.hoymiles.client.create_modbus_tcp_client",
        dtu.create_client,
    ):
        first = client.plant_data
        second = client.plant_data

    assert dtu.connections == 2
    assert dtu.requests.count(DTU_SERIAL_ADDRESS) == 1
    assert first.dtu == DTU_SERIAL
    assert second.dtu == DTU_SERIAL


def test_plant_data_decodes_ports() -> None:
    """Every port up to the empty record is decoded."""
    ports = make_ports(["116400000001"])
    ports[2].pv_power = 212.5
    ports[2].today_production = 210
    ports[2].total_production = 1_166_008
    dtu = FakeDTU(ports=ports)

    with patch(
        "custom_components.hoymiles_dtu.hoymiles.client.create_modbus_tcp_client",
        dtu.create_client,
    ):
        plant = HoymilesModbusTCP("dtu.local").plant_data

    assert len(plant.inverters) == 4
    port = plant.inverters[2]
    assert port.serial_number == "116400000001"
    assert port.port_number == 3
    assert port.pv_power == Decimal("212.5")
    assert port.today_production == 210
    assert port.total_production == 1_166_008
