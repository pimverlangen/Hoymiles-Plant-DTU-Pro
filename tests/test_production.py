"""Tests for holding today's production per port."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from custom_components.hoymiles_dtu.production import TodayProductionTracker

DAY = date(2026, 12, 6)
NEXT_DAY = date(2026, 12, 7)


def ports(*today_production: int) -> list[SimpleNamespace]:
    """Return ports of one inverter with the given today production."""
    return [
        SimpleNamespace(
            serial_number="116400000001",
            port_number=number,
            today_production=value,
        )
        for number, value in enumerate(today_production, start=1)
    ]


def test_reports_rising_values_as_they_are() -> None:
    """Values that go up are passed on."""
    tracker = TodayProductionTracker()

    assert tracker.update(DAY, ports(10, 20)) == [10, 20]
    assert tracker.update(DAY, ports(15, 25)) == [15, 25]


def test_holds_a_port_that_drops_within_the_day() -> None:
    """At dusk the DTU reports 0 for a port, the port keeps its highest value."""
    tracker = TodayProductionTracker()
    tracker.update(DAY, ports(93, 94))

    assert tracker.update(DAY, ports(0, 94)) == [93, 94]
    assert tracker.update(DAY, ports(0, 0)) == [93, 94]


def test_starts_from_the_reported_values_on_a_new_day() -> None:
    """After midnight the held values are dropped."""
    tracker = TodayProductionTracker()
    tracker.update(DAY, ports(93, 94))

    assert tracker.update(NEXT_DAY, ports(0, 0)) == [0, 0]
    assert tracker.update(NEXT_DAY, ports(5, 6)) == [5, 6]


def test_tracks_ports_by_serial_number_and_port_number() -> None:
    """A port that moves to another position in the DTU keeps its own value."""
    tracker = TodayProductionTracker()
    first = SimpleNamespace(serial_number="1", port_number=1, today_production=50)
    second = SimpleNamespace(serial_number="2", port_number=1, today_production=80)
    tracker.update(DAY, [first, second])

    first.today_production = 0
    assert tracker.update(DAY, [second, first]) == [80, 50]
