"""Sensors for the plant and each port of a Hoymiles DTU."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.components.sensor import (
    PLATFORM_SCHEMA as SENSOR_PLATFORM_SCHEMA,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_MONITORED_CONDITIONS,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import callback
from homeassistant.exceptions import PlatformNotReady
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import HoymilesDTUCoordinator, HoymilesDTUData

if TYPE_CHECKING:
    from decimal import Decimal

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

CONF_MONITORED_CONDITIONS_PV = "monitored_conditions_pv"
CONF_PANELS = "panels"
CONF_DTU_TYPE = "dtu_type"

DEFAULT_NAME = "Hoymiles DTU"
DEFAULT_SCAN_INTERVAL = timedelta(minutes=2)

TOTAL_PRODUCTION_MAX_STEP_PER_PANEL_KWH = 0.5


@dataclass(frozen=True, kw_only=True)
class HoymilesSensorType:
    """How a DTU value is shown as a sensor."""

    unit: str
    device_class: str | None
    state_class: SensorStateClass | None
    divisor: int


SENSOR_TYPES = {
    "pv_power": HoymilesSensorType(
        unit=UnitOfPower.KILO_WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=None,
        divisor=1000,
    ),
    "today_production": HoymilesSensorType(
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        divisor=1000,
    ),
    "total_production": HoymilesSensorType(
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        divisor=1000,
    ),
    "alarm_flag": HoymilesSensorType(
        unit=" ", device_class="alarm_flag", state_class=None, divisor=1
    ),
}

PV_TYPES = {
    "pv_voltage": HoymilesSensorType(
        unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=None,
        divisor=1,
    ),
    "pv_current": HoymilesSensorType(
        unit=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=None,
        divisor=1,
    ),
    "grid_voltage": HoymilesSensorType(
        unit=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=None,
        divisor=1,
    ),
    "grid_frequency": HoymilesSensorType(
        unit=UnitOfFrequency.HERTZ, device_class=None, state_class=None, divisor=1
    ),
    "pv_power": HoymilesSensorType(
        unit=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=None,
        divisor=1,
    ),
    "today_production": HoymilesSensorType(
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        divisor=1000,
    ),
    "total_production": HoymilesSensorType(
        unit=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        divisor=1000,
    ),
    "temperature": HoymilesSensorType(
        unit=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=None,
        divisor=1,
    ),
    "operating_status": HoymilesSensorType(
        unit=" ", device_class="operating_status", state_class=None, divisor=1
    ),
    "alarm_code": HoymilesSensorType(
        unit=" ", device_class="alarm_code", state_class=None, divisor=1
    ),
    "alarm_count": HoymilesSensorType(
        unit=" ", device_class="alarm_count", state_class=None, divisor=1
    ),
    "link_status": HoymilesSensorType(
        unit=" ", device_class="link_status", state_class=None, divisor=1
    ),
}

PLATFORM_SCHEMA = SENSOR_PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_HOST): cv.string,
        vol.Optional(CONF_MONITORED_CONDITIONS, default=[]): vol.All(
            cv.ensure_list, [vol.In(SENSOR_TYPES)]
        ),
        vol.Optional(CONF_MONITORED_CONDITIONS_PV, default=[]): vol.All(
            cv.ensure_list, [vol.In(PV_TYPES)]
        ),
        vol.Optional(CONF_PANELS, default=0): cv.byte,
        vol.Optional(CONF_DTU_TYPE, default=0): cv.byte,
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): cv.string,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): cv.time_period,
    }
)

type SensorValue = Decimal | float | int | None


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up the sensors from the YAML platform configuration."""
    name = config[CONF_NAME]
    panels = config[CONF_PANELS]
    coordinator = HoymilesDTUCoordinator(
        hass,
        name=name,
        host=config[CONF_HOST],
        dtu_type=config[CONF_DTU_TYPE],
        panels=panels,
        update_interval=config[CONF_SCAN_INTERVAL],
    )
    await coordinator.async_refresh()
    if not coordinator.last_update_success:
        raise PlatformNotReady(str(coordinator.last_exception)) from (
            coordinator.last_exception
        )

    entities: list[HoymilesSensor] = [
        HoymilesDTUSensor(
            coordinator, name=name, sensor_type=sensor_type, panels=panels
        )
        for sensor_type in config[CONF_MONITORED_CONDITIONS]
    ]
    entities.extend(
        HoymilesPVSensor(
            coordinator, name=name, sensor_type=sensor_type, port_index=port_index
        )
        for sensor_type in config[CONF_MONITORED_CONDITIONS_PV]
        for port_index in range(panels)
    )
    async_add_entities(entities)


class HoymilesSensor(CoordinatorEntity[HoymilesDTUCoordinator], SensorEntity):
    """A sensor whose value comes from the latest DTU reading."""

    def __init__(
        self,
        coordinator: HoymilesDTUCoordinator,
        *,
        sensor_type: str,
        sensor: HoymilesSensorType,
    ) -> None:
        """Describe the sensor."""
        super().__init__(coordinator)
        self._sensor_type = sensor_type
        self._divisor = sensor.divisor
        self._attr_native_unit_of_measurement = sensor.unit
        self._attr_device_class = sensor.device_class
        self._attr_state_class = sensor.state_class
        self._attr_native_value = None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Take the value from the new DTU reading."""
        self._attr_native_value = self._read_value(self.coordinator.data)
        super()._handle_coordinator_update()

    def _read_value(self, data: HoymilesDTUData) -> SensorValue:
        raise NotImplementedError


class HoymilesDTUSensor(HoymilesSensor):
    """A value for the whole plant."""

    def __init__(
        self,
        coordinator: HoymilesDTUCoordinator,
        *,
        name: str,
        sensor_type: str,
        panels: int,
    ) -> None:
        """Set up a plant sensor."""
        super().__init__(
            coordinator, sensor_type=sensor_type, sensor=SENSOR_TYPES[sensor_type]
        )
        self._panels = panels
        self._attr_name = f"{name} {sensor_type}"
        self._attr_unique_id = f"dtu-{name.lower()}-{sensor_type.lower()}"
        self._attr_native_value = self._read_value(coordinator.data)

    def _read_value(self, data: HoymilesDTUData) -> SensorValue:
        if self._sensor_type == "today_production":
            return data.today_production / self._divisor
        if self._sensor_type == "total_production":
            return self._guard_total_production(data.total_production / self._divisor)
        if not data.any_port_linked:
            return 0
        return getattr(data, self._sensor_type) / self._divisor

    def _guard_total_production(self, total_production: float) -> SensorValue:
        previous = self._attr_native_value
        if total_production <= 0:
            return previous
        if previous is None:
            return total_production
        if total_production < previous:
            return previous
        largest_step = self._panels * TOTAL_PRODUCTION_MAX_STEP_PER_PANEL_KWH
        if total_production > previous + largest_step:
            return previous
        return total_production


class HoymilesPVSensor(HoymilesSensor):
    """A value for one port, which is one PV panel."""

    def __init__(
        self,
        coordinator: HoymilesDTUCoordinator,
        *,
        name: str,
        sensor_type: str,
        port_index: int,
    ) -> None:
        """Set up a port sensor for the port at `port_index` in DTU order."""
        super().__init__(
            coordinator, sensor_type=sensor_type, sensor=PV_TYPES[sensor_type]
        )
        port = coordinator.data.ports[port_index]
        self._port_index = port_index
        self._attr_name = (
            f"{name} {port.serial_number} PV {port.port_number} {sensor_type}"
        )
        self._attr_unique_id = (
            f"dtu-pv-{name}-{port.serial_number}-{port.port_number}"
            f"-{sensor_type.lower()}"
        )
        self._attr_native_value = self._read_value(coordinator.data)

    def _read_value(self, data: HoymilesDTUData) -> SensorValue:
        if self._sensor_type == "today_production":
            return data.port_today_production[self._port_index] / self._divisor
        if not data.any_port_linked:
            if self._sensor_type == "total_production":
                return self._attr_native_value
            return 0
        port = data.ports[self._port_index]
        return getattr(port, self._sensor_type) / self._divisor
