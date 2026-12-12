"""Config flow for the everHome EcoTracker integration."""

from typing import Any, Self

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.helpers.update_coordinator import UpdateFailed

from .api import (
    EcoTracker,
    EcoTrackerError,
    clean_serial,
    join_host,
    normalize_host,
    split_host,
)
from .const import (
    CONF_ADDRESS_CONFLICT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import entry_serial

SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(
            CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
        ): NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                step=1,
                unit_of_measurement="s",
                mode=NumberSelectorMode.BOX,
            )
        )
    }
)


def _title(serial: str | None, host: str) -> str:
    return f"EcoTracker {serial or host}"


def _updated_title(entry: ConfigEntry, host: str) -> str:
    """Only change a title generated from the previous address."""
    if entry.title == _title(None, entry.data[CONF_HOST]):
        return _title(None, host)
    return entry.title


class EcoTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an EcoTracker."""

    VERSION = 1

    _host = ""
    _serial: str | None
    _mac: str | None = None

    def is_matching(self, other_flow: Self) -> bool:
        """Match DHCP and zeroconf discoveries even if only one has a serial."""
        return bool(self._host) and self._host == other_flow._host

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EcoTrackerOptionsFlow:
        """Return the options flow."""
        return EcoTrackerOptionsFlow()

    async def _async_probe(self, host: str) -> dict[str, Any] | None:
        """Return the payload of the device at host, None if it is unreachable."""
        client = EcoTracker(async_get_clientsession(self.hass), host)
        try:
            return await client.async_get_data()
        except EcoTrackerError:
            return None

    @callback
    def _abort_if_configured(
        self, host: str, serial: str | None, exclude: ConfigEntry | None = None
    ) -> None:
        """Check active addresses as well as identities learned after setup."""
        for entry in self._async_current_entries(include_ignore=False):
            if entry is exclude:
                continue
            if (
                (
                    entry.data[CONF_HOST] == host
                    and not entry.data.get(CONF_ADDRESS_CONFLICT)
                )
                or (self._mac and entry.data.get(CONF_MAC) == self._mac)
                or (serial and entry_serial(entry) == serial)
            ):
                raise AbortFlow("already_configured")

    @callback
    def _mark_displaced(self, host: str, owner: ConfigEntry | None = None) -> None:
        """Keep a displaced meter unavailable, including after a restart."""
        for other in self._async_current_entries(include_ignore=False):
            if other is owner or other.data[CONF_HOST] != host:
                continue
            if (
                self.hass.config_entries.async_update_entry(
                    other, data={**other.data, CONF_ADDRESS_CONFLICT: True}
                )
                and other.state is ConfigEntryState.LOADED
            ):
                other.runtime_data.async_set_update_error(
                    UpdateFailed(
                        translation_domain=DOMAIN, translation_key="address_in_use"
                    )
                )

    @callback
    def _update_address(self, entry: ConfigEntry, host: str, mac: str | None) -> None:
        """Apply a discovery to the matching entry, including after an IP swap."""
        self._mark_displaced(host, entry)
        entries = self.hass.config_entries
        data = {**entry.data, CONF_HOST: host}
        data.pop(CONF_ADDRESS_CONFLICT, None)
        if mac:
            data[CONF_MAC] = mac
        changed = entries.async_update_entry(
            entry, data=data, title=_updated_title(entry, host)
        )
        if entry.state is ConfigEntryState.SETUP_RETRY or (
            changed and entry.state is ConfigEntryState.LOADED
        ):
            entries.async_schedule_reload(entry.entry_id)

    async def _async_validate(
        self, user_input: dict[str, Any], errors: dict[str, str]
    ) -> tuple[str, dict[str, Any]] | None:
        """Return host and payload for the form input, or fill errors."""
        if (host := normalize_host(user_input[CONF_HOST])) is None:
            errors[CONF_HOST] = "invalid_host"
        elif (data := await self._async_probe(host)) is None:
            errors["base"] = "cannot_connect"
        else:
            return host, data
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up a device by host."""
        errors: dict[str, str] = {}
        if user_input is not None and (
            result := await self._async_validate(user_input, errors)
        ):
            host, data = result
            serial = data.get("serial")
            self._abort_if_configured(host, serial)
            if serial:
                await self.async_set_unique_id(serial, raise_on_progress=False)
                self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=_title(serial, host), data={CONF_HOST: host}
            )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device announced via zeroconf."""
        host = join_host(discovery_info.host, discovery_info.port)
        if (data := await self._async_probe(host)) is None:
            return self.async_abort(reason="cannot_connect")
        announced = clean_serial(discovery_info.properties.get("serial"))
        reported = data.get("serial")
        if announced and reported and announced != reported:
            return self.async_abort(reason="cannot_connect")
        serial = reported or announced
        if not serial:
            await self._async_handle_discovery_without_unique_id()
        return await self._async_discovered(host, serial)

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device found via DHCP, the MAC tracks its address."""
        address = discovery_info.ip
        mac = format_mac(discovery_info.macaddress)
        entries = self._async_current_entries(include_ignore=False)
        entry = next((e for e in entries if e.data.get(CONF_MAC) == mac), None)
        if entry is None:
            # An entry from before MAC tracking that polls this address
            entry = next(
                (
                    e
                    for e in entries
                    if CONF_MAC not in e.data
                    and not e.data.get(CONF_ADDRESS_CONFLICT)
                    and split_host(e.data[CONF_HOST])[0] == address
                ),
                None,
            )
            if entry and (serial := entry_serial(entry)):
                data = await self._async_probe(entry.data[CONF_HOST])
                if data is None or data.get("serial") != serial:
                    entry = None
        if entry is not None:
            host = join_host(address, split_host(entry.data[CONF_HOST])[1])
            self._update_address(entry, host, mac)
            return self.async_abort(reason="already_configured")

        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured()
        host = join_host(address)
        if (data := await self._async_probe(host)) is None:
            return self.async_abort(reason="cannot_connect")
        self._mac = mac
        return await self._async_discovered(host, data.get("serial"))

    async def _async_discovered(
        self, host: str, serial: str | None
    ) -> ConfigFlowResult:
        """Present only one confirmation for concurrent discovery sources."""
        entries = self._async_current_entries(include_ignore=False)
        if serial:
            await self.async_set_unique_id(serial)
            for entry in entries:
                if entry_serial(entry) == serial:
                    self._update_address(entry, host, self._mac)
                    return self.async_abort(reason="already_configured")
            self._abort_if_unique_id_configured()
        if self._mac and any(
            e.data[CONF_HOST] == host
            and not e.data.get(CONF_ADDRESS_CONFLICT)
            and e.data.get(CONF_MAC) not in (None, self._mac)
            for e in entries
        ):
            # A new, verified DHCP device has taken over a previous lease.
            self._mark_displaced(host)
        self._abort_if_configured(host, serial)
        self._host, self._serial = host, serial
        if self.hass.config_entries.flow.async_has_matching_flow(self):
            return self.async_abort(
                reason="already_in_progress", translation_domain="homeassistant"
            )
        self.context["title_placeholders"] = {"name": _title(serial, host)}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device."""
        if user_input is not None:
            # Another flow may have added it while this form was open
            self._abort_if_unique_id_configured()
            self._abort_if_configured(self._host, self._serial)
            data = {CONF_HOST: self._host}
            if self._mac:
                data[CONF_MAC] = self._mac
            return self.async_create_entry(
                title=_title(self._serial, self._host), data=data
            )
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"host": self._host},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of an existing device."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None and (
            result := await self._async_validate(user_input, errors)
        ):
            host, data = result
            reported = data.get("serial")
            self._abort_if_configured(host, reported, exclude=entry)
            serial = entry_serial(entry)
            if serial and reported and reported != serial:
                return self.async_abort(reason="unique_id_mismatch")
            updated = {**entry.data, CONF_HOST: host}
            updated.pop(CONF_ADDRESS_CONFLICT, None)
            return self.async_update_reload_and_abort(
                entry, data=updated, title=_updated_title(entry, host)
            )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )


class EcoTrackerOptionsFlow(OptionsFlowWithReload):
    """Handle the options of an EcoTracker."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the polling interval."""
        errors = {}
        if user_input is not None:
            interval = user_input[CONF_SCAN_INTERVAL]
            if interval.is_integer():
                return self.async_create_entry(data={CONF_SCAN_INTERVAL: int(interval)})
            errors[CONF_SCAN_INTERVAL] = "whole_seconds"
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )
