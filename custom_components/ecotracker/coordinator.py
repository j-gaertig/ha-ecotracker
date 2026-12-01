"""Polling coordinator for the everHome EcoTracker integration."""

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EcoTracker, EcoTrackerError
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type EcoTrackerConfigEntry = ConfigEntry[EcoTrackerCoordinator]


@callback
def async_claim_host(hass: HomeAssistant, entry_id: str, host: str) -> None:
    """Record that DHCP saw the device of entry_id at host.

    Another entry still polling that host reads a different meter and must
    not publish it until DHCP moves it too.
    """
    claims: dict[str, str] = hass.data.setdefault(DOMAIN, {})
    for claimed in [h for h, owner in claims.items() if owner == entry_id]:
        del claims[claimed]
    claims[host] = entry_id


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
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.host: str = entry.data[CONF_HOST]
        self.client = EcoTracker(async_get_clientsession(hass), self.host)

    def _check_host(self) -> None:
        owner = self.hass.data.get(DOMAIN, {}).get(self.host)
        if owner not in (None, self.config_entry.entry_id):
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
        serial = data.get("serial")
        if (
            serial
            and entry.unique_id
            and entry.unique_id != entry.data.get(CONF_MAC)
            and serial != entry.unique_id
        ):
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="wrong_device"
            )
        return data
