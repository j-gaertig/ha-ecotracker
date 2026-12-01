"""Config flow for the everHome EcoTracker integration."""

from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_MAC
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import EcoTracker, EcoTrackerError, join_host, normalize_host, split_host
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import async_claim_host

SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(
            CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
        ): probatio.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Coerce(int),
        )
    }
)


def _title(serial: str | None, host: str) -> str:
    return f"EcoTracker {serial or host}"


def _serial_identity(entry: ConfigEntry) -> str | None:
    """Return the serial the entry is identified by, None for MAC or no identity."""
    if entry.unique_id and entry.unique_id != entry.data.get(CONF_MAC):
        return entry.unique_id
    return None


class EcoTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an EcoTracker."""

    VERSION = 1

    _host: str
    _serial: str | None
    _mac: str | None = None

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

    async def _async_identify(
        self, host: str, serial: str | None, updates: dict[str, Any] | None = None
    ) -> None:
        """Abort if the device is already set up, by serial and by host.

        Most firmware versions do not report a serial number.
        """
        if serial:
            await self.async_set_unique_id(serial, raise_on_progress=False)
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: host, **(updates or {})}
            )
        self._async_abort_entries_match({CONF_HOST: host})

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
            await self._async_identify(host, serial)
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
        announced = discovery_info.properties.get("serial") or None
        reported = data.get("serial")
        if announced and reported and announced != reported:
            return self.async_abort(reason="cannot_connect")
        serial = reported or announced
        await self._async_identify(host, serial)
        self._host, self._serial = host, serial
        self.context["title_placeholders"] = {"name": _title(serial, host)}
        return await self.async_step_discovery_confirm()

    async def async_step_dhcp(
        self, discovery_info: DhcpServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device found via DHCP, the MAC tracks its address."""
        address = discovery_info.ip
        mac = format_mac(discovery_info.macaddress)
        entries = self._async_current_entries(include_ignore=False)
        entry = next(
            (e for e in entries if mac in (e.unique_id, e.data.get(CONF_MAC))), None
        )
        if entry is None:
            # An entry from before MAC tracking that polls this address
            entry = next(
                (
                    e
                    for e in entries
                    if CONF_MAC not in e.data
                    and split_host(e.data[CONF_HOST])[0] == address
                ),
                None,
            )
            if entry and (serial := _serial_identity(entry)):
                data = await self._async_probe(entry.data[CONF_HOST])
                if data is None or data.get("serial") != serial:
                    entry = None
        if entry is not None:
            host = join_host(address, split_host(entry.data[CONF_HOST])[1])
            async_claim_host(self.hass, entry.entry_id, host)
            if self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_HOST: host, CONF_MAC: mac}
            ):
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(reason="already_configured")

        await self.async_set_unique_id(mac)
        self._abort_if_unique_id_configured()
        if (data := await self._async_probe(address)) is None:
            return self.async_abort(reason="cannot_connect")
        serial = data.get("serial")
        await self._async_identify(address, serial, {CONF_MAC: mac})
        self._host, self._serial, self._mac = address, serial, mac
        self.context["title_placeholders"] = {"name": _title(serial, address)}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device."""
        if user_input is not None:
            # Another flow may have added it while this form was open
            if self.unique_id:
                self._abort_if_unique_id_configured()
            self._async_abort_entries_match({CONF_HOST: self._host})
            data = {CONF_HOST: self._host}
            if self._mac:
                data[CONF_MAC] = self._mac
            return self.async_create_entry(
                title=_title(self._serial, self._host), data=data
            )
        self._set_confirm_only()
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
            others = [
                e
                for e in self._async_current_entries(include_ignore=False)
                if e.entry_id != entry.entry_id
            ]
            if any(
                e.data.get(CONF_HOST) == host or (reported and e.unique_id == reported)
                for e in others
            ):
                return self.async_abort(reason="already_configured")
            serial = _serial_identity(entry)
            if serial and reported and reported != serial:
                return self.async_abort(reason="unique_id_mismatch")
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_HOST: host}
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
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
