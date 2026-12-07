"""Today's production per port, held so it does not go down within a day."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import date


class PortTodayProduction(Protocol):
    """The fields of a port record the tracker reads."""

    serial_number: str
    port_number: int
    today_production: int


class TodayProductionTracker:
    """
    Keep the highest today production each port reported on the current day.

    The DTU reports 0 for a port when its inverter shuts down at dusk, hours
    before the day ends.
    """

    def __init__(self) -> None:
        """Start without held values."""
        self._day: date | None = None
        self._highest_today_production: dict[tuple[str, int], int] = {}

    def update(self, day: date, ports: list[PortTodayProduction]) -> list[int]:
        """Return today's production per port [Wh], in the order of `ports`."""
        if day != self._day:
            self._day = day
            self._highest_today_production = {}
        held_today_production = []
        for port in ports:
            port_key = (port.serial_number, port.port_number)
            highest = max(
                self._highest_today_production.get(port_key, 0),
                port.today_production,
            )
            self._highest_today_production[port_key] = highest
            held_today_production.append(highest)
        return held_today_production
