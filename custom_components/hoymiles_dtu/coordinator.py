"""Reads the DTU on a schedule, once for all sensors."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from plum.exceptions import UnpackError
from pymodbus.exceptions import ModbusException

from .hoymiles.client import HoymilesModbusTCP
from .production import TodayProductionTracker

if TYPE_CHECKING:
    from datetime import timedelta
    from decimal import Decimal

    from homeassistant.core import HomeAssistant

    from .hoymiles.datatypes import InverterData, PlantData

_LOGGER = logging.getLogger(__name__)

# A read that never returns would keep the coordinator from scheduling the next one
READ_TIMEOUT_SECONDS = 60


@dataclass(frozen=True, kw_only=True)
class HoymilesDTUData:
    """One reading of the DTU."""

    ports: list[InverterData]
    """Port records in DTU order."""
    port_today_production: list[int]
    """Today's production per port [Wh], held within the day, in DTU order."""
    pv_power: Decimal
    """Current production of the linked ports [W]."""
    alarm_flag: bool
    """True when a linked port reports an alarm."""

    @property
    def any_port_linked(self) -> bool:
        """Return whether the DTU reaches at least one port."""
        return any(port.link_status for port in self.ports)

    @property
    def today_production(self) -> int:
        """Return today's production of all ports [Wh]."""
        return sum(self.port_today_production)

    @property
    def total_production(self) -> int:
        """Return the total production of all ports [Wh]."""
        return sum(port.total_production for port in self.ports)


class HoymilesDTUCoordinator(DataUpdateCoordinator[HoymilesDTUData]):
    """Read all ports of the DTU in one poll, outside the sensors' updates."""

    def __init__(  # noqa: PLR0913
        self,
        hass: HomeAssistant,
        *,
        name: str,
        host: str,
        dtu_type: int,
        panels: int,
        update_interval: timedelta,
    ) -> None:
        """Set up the coordinator for one DTU."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=None,
            name=name,
            update_interval=update_interval,
        )
        self._client = HoymilesModbusTCP(host, dtu_type=dtu_type)
        self._panels = panels
        self._today_production_tracker = TodayProductionTracker()

    async def _async_update_data(self) -> HoymilesDTUData:
        """Read the DTU and hold today's production per port."""
        try:
            async with asyncio.timeout(READ_TIMEOUT_SECONDS):
                plant = await self.hass.async_add_executor_job(self._read_plant_data)
        except TimeoutError as err:
            message = f"DTU did not answer within {READ_TIMEOUT_SECONDS} seconds"
            raise UpdateFailed(message) from err
        except (ModbusException, OSError, RuntimeError, UnpackError) as err:
            raise UpdateFailed(str(err)) from err
        if len(plant.inverters) < self._panels:
            message = (
                f"DTU returned {len(plant.inverters)} ports, "
                f"{self._panels} are configured as panels"
            )
            raise UpdateFailed(message)
        port_today_production = self._today_production_tracker.update(
            dt_util.now().date(), plant.inverters
        )
        return HoymilesDTUData(
            ports=plant.inverters,
            port_today_production=port_today_production,
            pv_power=plant.pv_power,
            alarm_flag=plant.alarm_flag,
        )

    def _read_plant_data(self) -> PlantData:
        return self._client.plant_data
