"""Diagnostics for the everHome EcoTracker integration."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import HomeAssistant

from .coordinator import EcoTrackerConfigEntry

TO_REDACT = {CONF_HOST, CONF_MAC, "serial", "ssid", "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EcoTrackerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    info = entry.as_dict()
    # Holds MAC addresses and zeroconf names that redaction does not reach
    info.pop("discovery_keys", None)
    coordinator = getattr(entry, "runtime_data", None)
    return {
        "entry": async_redact_data(info, TO_REDACT),
        "data": async_redact_data(coordinator.data, TO_REDACT)
        if coordinator and coordinator.data
        else None,
    }
