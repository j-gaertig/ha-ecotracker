"""Client for the local EcoTracker HTTP API (GET http://<host>/v1/json)."""

import math
from typing import Any

import aiohttp
from homeassistant.util.network import is_host_valid, is_ipv6_address
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=10)

# A payload must contain at least one of these, some meters only report counters
POWER_KEYS = {"power", "powerAvg", "powerPhase1", "powerPhase2", "powerPhase3"}
ENERGY_KEYS = {
    "energyCounterIn",
    "energyCounterInT1",
    "energyCounterInT2",
    "energyCounterOut",
}
MEASUREMENT_KEYS = POWER_KEYS | ENERGY_KEYS
NUMERIC_KEYS = MEASUREMENT_KEYS | {"agePower", "rssi"}


class EcoTrackerError(Exception):
    """The device could not be read."""


def normalize_host(value: str) -> str | None:
    """Return host[:port] from user input like an IP or a URL, None if invalid."""
    value = value.strip()
    if any(char.isspace() for char in value):
        return None
    if is_ipv6_address(value):
        return join_host(value)
    if value.split("://", 1)[-1].split("/", 1)[0].endswith(":"):
        return None
    try:
        url = URL(value if "://" in value else f"http://{value}")
        if (
            url.scheme != "http"
            or url.user is not None
            or url.password is not None
            or not url.raw_host
            or not is_host_valid(url.raw_host)
            or not url.port
            or url.path not in ("/", "/v1/json", "/v1/json/")
            or url.query_string
            or url.fragment
        ):
            return None
        return url.host_port_subcomponent
    except ValueError:
        return None


def join_host(host: str, port: int | None = None) -> str:
    """Return host[:port], IPv6 in brackets and the default port left out."""
    return URL.build(scheme="http", host=host, port=port).host_port_subcomponent


def split_host(host: str) -> tuple[str, int | None]:
    """Return the address and the explicit port of host[:port]."""
    url = URL(f"http://{host}")
    return url.host or host, url.explicit_port


def clean_serial(value: Any) -> str | None:
    """Normalize serials from the JSON and discovery responses."""
    if type(value) is int:
        return str(value)
    if isinstance(value, str):
        return value.strip() or None
    return None


def _clean(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep the known fields that have a usable value."""
    data: dict[str, Any] = {}
    for key in NUMERIC_KEYS:
        value = raw.get(key)
        if (
            type(value) in (int, float)
            and math.isfinite(value)
            and (value >= 0 or key in POWER_KEYS or key == "rssi")
        ):
            data[key] = value
    if serial := clean_serial(raw.get("serial")):
        data["serial"] = serial
    for key in ("firmwareVersion", "ssid"):
        if isinstance(value := raw.get(key), str) and value.strip():
            data[key] = value.strip()
    return data


class EcoTracker:
    """Reads the current meter values from an EcoTracker."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Initialize the client, host is host[:port]."""
        self._session = session
        self._url = f"http://{host}/v1/json"

    async def async_get_data(self) -> dict[str, Any]:
        """Return the cleaned payload, it always contains a measurement."""
        try:
            async with self._session.get(
                self._url, timeout=TIMEOUT, allow_redirects=False
            ) as response:
                if response.status != 200:
                    raise EcoTrackerError(f"HTTP {response.status}")
                raw = await response.json(content_type=None)
            if isinstance(raw, dict):
                data = _clean(raw)
                if not MEASUREMENT_KEYS.isdisjoint(data):
                    return data
        except (aiohttp.ClientError, TimeoutError, ValueError, OverflowError) as err:
            raise EcoTrackerError(str(err) or type(err).__name__) from err
        raise EcoTrackerError("Unexpected response from device")
