"""Fixtures for the hoymiles_dtu tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the hoymiles_dtu custom integration."""
    return enable_custom_integrations
