"""Config flow for the everHome EcoTracker integration."""

from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import EcoTracker, EcoTrackerError
from .const import DOMAIN

SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})


class EcoTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an EcoTracker."""

    VERSION = 1

    _host: str
    _serial: str

    async def _async_get_serial(self, host: str) -> str | None:
        """Return the serial of the device at host, None if it is unreachable."""
        client = EcoTracker(async_get_clientsession(self.hass), host)
        try:
            data = await client.async_get_data()
        except EcoTrackerError:
            return None
        return str(data["serial"])

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up a device by host."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if (serial := await self._async_get_serial(host)) is None:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(serial, raise_on_progress=False)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=f"EcoTracker {serial}", data={CONF_HOST: host}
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
        self._host = discovery_info.host
        serial = discovery_info.properties.get("serial") or await self._async_get_serial(
            self._host
        )
        if not serial:
            return self.async_abort(reason="cannot_connect")
        self._serial = serial
        await self.async_set_unique_id(serial)
        self._abort_if_unique_id_configured(updates={CONF_HOST: self._host})
        self.context["title_placeholders"] = {"name": f"EcoTracker {serial}"}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"EcoTracker {self._serial}", data={CONF_HOST: self._host}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"serial": self._serial, "host": self._host},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of an existing device."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if (serial := await self._async_get_serial(host)) is None:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_mismatch()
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
