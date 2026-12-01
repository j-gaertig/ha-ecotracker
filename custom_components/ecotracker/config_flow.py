"""Config flow for the everHome EcoTracker integration."""

from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import EcoTracker, EcoTrackerError, normalize_host
from .const import DOMAIN

SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})


def _title(serial: str | None, host: str) -> str:
    return f"EcoTracker {serial or host}"


class EcoTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an EcoTracker."""

    VERSION = 1

    _host: str
    _serial: str | None

    async def _async_probe(self, host: str) -> dict[str, Any] | None:
        """Return the payload of the device at host, None if it is unreachable."""
        client = EcoTracker(async_get_clientsession(self.hass), host)
        try:
            return await client.async_get_data()
        except EcoTrackerError:
            return None

    async def _async_identify(self, host: str, serial: str | None) -> None:
        """Abort if the device is already set up, by serial or else by host.

        Most firmware versions do not report a serial number.
        """
        if serial:
            await self.async_set_unique_id(serial, raise_on_progress=False)
            self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        else:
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
        """Handle a device found via zeroconf."""
        host = discovery_info.host
        if discovery_info.port and discovery_info.port != 80:
            host = f"{host}:{discovery_info.port}"
        if (serial := discovery_info.properties.get("serial")) is not None:
            await self._async_identify(host, serial)
        if (data := await self._async_probe(host)) is None:
            return self.async_abort(reason="cannot_connect")
        serial = serial or data.get("serial")
        await self._async_identify(host, serial)
        self._host, self._serial = host, serial
        self.context["title_placeholders"] = {"name": _title(serial, host)}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device."""
        if user_input is not None:
            return self.async_create_entry(
                title=_title(self._serial, self._host), data={CONF_HOST: self._host}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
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
            if entry.unique_id and data.get("serial") != entry.unique_id:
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
