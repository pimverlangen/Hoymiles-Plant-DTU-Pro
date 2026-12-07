"""Tests for the hoymiles_dtu sensors, set up from YAML like a live installation."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from homeassistant.components.sensor import ATTR_STATE_CLASS, SensorStateClass
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pymodbus.exceptions import ConnectionException
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .fake_dtu import FakeDTU, make_ports

if TYPE_CHECKING:
    from collections.abc import Iterator

    from freezegun.api import FrozenDateTimeFactory
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import entity_registry as er

SERIALS = ["116400000001", "116400000002", "116400000003"]
FIRST_PORT = "sensor.hoymiles_pv_116400000001_pv_1"
SCAN_INTERVAL = timedelta(minutes=2)

CONFIG = {
    "sensor": [
        {
            "platform": "hoymiles_dtu",
            "name": "Hoymiles PV",
            "host": "192.0.2.10",
            "dtu_type": 0,
            "panels": 12,
            "scan_interval": "00:02:00",
            "monitored_conditions": [
                "pv_power",
                "today_production",
                "total_production",
                "alarm_flag",
            ],
            "monitored_conditions_pv": [
                "pv_power",
                "today_production",
                "total_production",
                "pv_voltage",
                "link_status",
            ],
        }
    ]
}


@pytest.fixture
def dtu() -> Iterator[FakeDTU]:
    """Serve 3 inverters with 4 ports each, producing 1 kWh today per port."""
    dtu = FakeDTU(ports=make_ports(SERIALS))
    for port in dtu.ports:
        port.today_production = 1000
    with patch(
        "custom_components.hoymiles_dtu.hoymiles.client.create_modbus_tcp_client",
        dtu.create_client,
    ):
        yield dtu


@pytest.fixture
def daytime(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Start at noon local time."""
    freezer.move_to(
        datetime(
            2026, 12, 6, 12, 0, tzinfo=dt_util.get_time_zone(hass.config.time_zone)
        )
    )


async def setup_integration(hass: HomeAssistant) -> None:
    """Set up the sensor platform from YAML."""
    assert await async_setup_component(hass, "sensor", CONFIG)
    await hass.async_block_till_done()


async def next_poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let one scan interval pass."""
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def state_of(hass: HomeAssistant, entity_id: str) -> str:
    """Return the state of an entity that exists."""
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


@pytest.mark.usefixtures("daytime")
async def test_entities_keep_their_ids(
    hass: HomeAssistant, dtu: FakeDTU, entity_registry: er.EntityRegistry
) -> None:
    """Entity IDs and unique IDs match the ones version 0.8.1 created."""
    await setup_integration(hass)

    expected_unique_ids = {
        "sensor.hoymiles_pv_pv_power": "dtu-hoymiles pv-pv_power",
        "sensor.hoymiles_pv_today_production": "dtu-hoymiles pv-today_production",
        "sensor.hoymiles_pv_total_production": "dtu-hoymiles pv-total_production",
        "sensor.hoymiles_pv_alarm_flag": "dtu-hoymiles pv-alarm_flag",
        f"{FIRST_PORT}_pv_power": "dtu-pv-Hoymiles PV-116400000001-1-pv_power",
        "sensor.hoymiles_pv_116400000003_pv_4_total_production": (
            "dtu-pv-Hoymiles PV-116400000003-4-total_production"
        ),
    }
    for entity_id, unique_id in expected_unique_ids.items():
        entry = entity_registry.async_get(entity_id)
        assert entry is not None, entity_id
        assert entry.unique_id == unique_id

    assert len(hass.states.async_entity_ids("sensor")) == 4 + 12 * 5


@pytest.mark.usefixtures("daytime")
async def test_states_and_units(hass: HomeAssistant, dtu: FakeDTU) -> None:
    """Plant and port sensors show the DTU values in their units."""
    await setup_integration(hass)

    power = hass.states.get("sensor.hoymiles_pv_pv_power")
    assert power.state == "1.8"
    assert power.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kW"

    today = hass.states.get("sensor.hoymiles_pv_today_production")
    assert today.state == "12.0"
    assert today.attributes[ATTR_STATE_CLASS] == SensorStateClass.TOTAL_INCREASING

    total = hass.states.get("sensor.hoymiles_pv_total_production")
    assert total.state == "12000.0"
    assert total.attributes[ATTR_STATE_CLASS] == SensorStateClass.TOTAL
    assert total.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kWh"

    assert state_of(hass, "sensor.hoymiles_pv_alarm_flag") == "0.0"
    assert state_of(hass, f"{FIRST_PORT}_pv_power") == "150"
    assert state_of(hass, f"{FIRST_PORT}_today_production") == "1.0"
    assert state_of(hass, f"{FIRST_PORT}_link_status") == "1.0"


@pytest.mark.usefixtures("daytime")
async def test_the_dtu_is_read_once_per_scan_interval(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """All sensors share one read per interval, the sensors are not polled."""
    await setup_integration(hass)
    assert dtu.connections == 1

    freezer.tick(timedelta(seconds=90))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert dtu.connections == 1

    dtu.ports[0].pv_power = 300
    await next_poll(hass, freezer)
    assert dtu.connections == 2
    assert state_of(hass, f"{FIRST_PORT}_pv_power") == "300"
    assert state_of(hass, "sensor.hoymiles_pv_pv_power") == "1.95"


@pytest.mark.usefixtures("daytime")
async def test_today_production_ignores_ports_reported_as_unlinked(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """The DTU sometimes marks 11 of 12 ports unlinked while their values are fine."""
    await setup_integration(hass)

    for port in dtu.ports[1:]:
        port.link_status = 0
        port.today_production = 1010
    await next_poll(hass, freezer)

    assert state_of(hass, "sensor.hoymiles_pv_today_production") == "12.11"


@pytest.mark.usefixtures("daytime")
async def test_today_production_holds_at_dusk_and_resets_after_midnight(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """Ports report 0 when their inverter shuts down, the plant keeps the value."""
    await setup_integration(hass)

    for port in dtu.ports[:4]:
        port.today_production = 0
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_today_production") == "12.0"
    assert state_of(hass, f"{FIRST_PORT}_today_production") == "1.0"

    for port in dtu.ports:
        port.today_production = 0
        port.link_status = 0
        port.pv_power = 0
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_today_production") == "12.0"
    assert state_of(hass, "sensor.hoymiles_pv_pv_power") == "0"

    freezer.move_to(
        datetime(2026, 12, 7, 0, 1, tzinfo=dt_util.get_time_zone(hass.config.time_zone))
    )
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_today_production") == "0.0"
    assert state_of(hass, f"{FIRST_PORT}_today_production") == "0.0"


@pytest.mark.usefixtures("daytime")
async def test_ports_at_night(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """With no port linked, measurements read 0 and totals keep their value."""
    await setup_integration(hass)

    for port in dtu.ports:
        port.link_status = 0
        port.total_production = 0
    await next_poll(hass, freezer)

    assert state_of(hass, f"{FIRST_PORT}_pv_voltage") == "0"
    assert state_of(hass, f"{FIRST_PORT}_total_production") == "1000.0"
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.0"


@pytest.mark.usefixtures("daytime")
async def test_total_production_does_not_go_down_or_jump(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """A lower total or a jump over 0.5 kWh per panel keeps the last total."""
    await setup_integration(hass)

    dtu.ports[0].total_production = 999_000
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.0"

    dtu.ports[0].total_production = 1_000_000 + 6_001_000
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.0"

    dtu.ports[0].total_production = 1_000_500
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.5"


@pytest.mark.usefixtures("daytime")
async def test_a_failed_read_is_logged_once_and_recovers(
    hass: HomeAssistant,
    dtu: FakeDTU,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Sensors are unavailable while the DTU does not answer, and come back."""
    await setup_integration(hass)

    dtu.error = ConnectionException("Failed to connect")
    await next_poll(hass, freezer)
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == STATE_UNAVAILABLE
    assert caplog.text.count("Error fetching Hoymiles PV data") == 1

    dtu.error = None
    await next_poll(hass, freezer)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.0"
    assert "Fetching Hoymiles PV data recovered" in caplog.text
    assert "is taking over" not in caplog.text


@pytest.mark.usefixtures("daytime")
async def test_fewer_ports_than_panels_is_a_failed_read(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """A reading that misses ports does not shift values onto other sensors."""
    await setup_integration(hass)

    del dtu.ports[11]
    await next_poll(hass, freezer)

    assert state_of(hass, f"{FIRST_PORT}_pv_power") == STATE_UNAVAILABLE


@pytest.mark.usefixtures("daytime")
async def test_setup_is_retried_while_the_dtu_is_unreachable(
    hass: HomeAssistant, dtu: FakeDTU, freezer: FrozenDateTimeFactory
) -> None:
    """Without a first reading there are no sensors yet, they appear once it answers."""
    dtu.error = ConnectionException("Failed to connect")
    await setup_integration(hass)
    assert hass.states.get("sensor.hoymiles_pv_total_production") is None

    dtu.error = None
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert state_of(hass, "sensor.hoymiles_pv_total_production") == "12000.0"
