"""Polling coordinator for the everHome EcoTracker integration."""

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EcoTracker, EcoTrackerError
from .const import CONF_ADDRESS_CONFLICT, CONF_SERIAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type EcoTrackerConfigEntry = ConfigEntry[EcoTrackerCoordinator]


def entry_serial(entry: ConfigEntry) -> str | None:
    """Keep the original entity IDs when a MAC or host-only entry gains a serial."""
    if serial := entry.data.get(CONF_SERIAL):
        return serial
    if entry.unique_id != entry.data.get(CONF_MAC):
        return entry.unique_id
    return None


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
            always_update=False,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.host: str = entry.data[CONF_HOST]
        self.client = EcoTracker(async_get_clientsession(hass), self.host)

    def _check_host(self) -> None:
        data = self.config_entry.data
        if data.get(CONF_ADDRESS_CONFLICT) or data[CONF_HOST] != self.host:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="address_in_use"
            )

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch the latest values, refusing data of another meter."""
        self._check_host()
        try:
            data = await self.client.async_get_data()
        except EcoTrackerError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._check_host()
        entry = self.config_entry
        if serial := data.get(CONF_SERIAL):
            expected = entry_serial(entry)
            if expected and serial != expected:
                raise UpdateFailed(
                    translation_domain=DOMAIN, translation_key="wrong_device"
                )
            if not expected:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_SERIAL: serial}
                )
        return data
