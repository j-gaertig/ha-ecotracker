"""Polling coordinator for the everHome EcoTracker integration."""

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EcoTracker, EcoTrackerError
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type EcoTrackerConfigEntry = ConfigEntry[EcoTrackerCoordinator]


class EcoTrackerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetches the meter values of one device."""

    config_entry: EcoTrackerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EcoTrackerConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = EcoTracker(async_get_clientsession(hass), entry.data[CONF_HOST])

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the latest values."""
        try:
            return await self.client.async_get_data()
        except EcoTrackerError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
