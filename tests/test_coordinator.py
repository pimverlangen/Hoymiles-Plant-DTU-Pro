"""Tests for the coordinator that reads the DTU."""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

from custom_components.hoymiles_dtu.coordinator import HoymilesDTUCoordinator

from .fake_dtu import FakeDTU, make_ports

if TYPE_CHECKING:
    import pytest
    from homeassistant.core import HomeAssistant


async def test_a_read_that_does_not_return_fails_the_poll(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """A hanging read is given up, so the next poll can open a new connection."""
    dtu = FakeDTU(ports=make_ports(["116400000001"]))
    dtu.block_until = threading.Event()
    coordinator = HoymilesDTUCoordinator(
        hass,
        name="Hoymiles PV",
        host="192.0.2.10",
        dtu_type=0,
        panels=4,
        update_interval=timedelta(minutes=2),
    )

    try:
        with (
            patch(
                "custom_components.hoymiles_dtu.hoymiles.client.create_modbus_tcp_client",
                dtu.create_client,
            ),
            patch(
                "custom_components.hoymiles_dtu.coordinator.READ_TIMEOUT_SECONDS", 0.05
            ),
        ):
            await coordinator.async_refresh()
    finally:
        dtu.block_until.set()

    assert not coordinator.last_update_success
    assert "DTU did not answer within 0.05 seconds" in caplog.text
