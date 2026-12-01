"""Client for the local EcoTracker HTTP API (GET http://<host>/v1/json)."""

import math
from typing import Any

import aiohttp
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=10)

# A payload must contain at least one of these, some meters only report counters
MEASUREMENT_KEYS = frozenset(
    {
        "power",
        "powerAvg",
        "powerPhase1",
        "powerPhase2",
        "powerPhase3",
        "energyCounterIn",
        "energyCounterInT1",
        "energyCounterInT2",
        "energyCounterOut",
    }
)
NUMERIC_KEYS = MEASUREMENT_KEYS | {"agePower", "rssi"}
TEXT_KEYS = frozenset({"serial", "firmwareVersion", "ssid"})


class EcoTrackerError(Exception):
    """The device could not be read."""


def normalize_host(value: str) -> str | None:
    """Return host[:port] from user input like an IP or a URL, None if invalid."""
    value = value.strip()
    try:
        url = URL(value if "://" in value else f"http://{value}")
        return url.host_port_subcomponent if url.host else None
    except (ValueError, UnicodeError):
        return None


def join_host(host: str, port: int | None = None) -> str:
    """Return host[:port], IPv6 in brackets and the default port left out."""
    return URL.build(scheme="http", host=host, port=port).host_port_subcomponent


def split_host(host: str) -> tuple[str, int | None]:
    """Return the address and the explicit port of host[:port]."""
    url = URL(f"http://{host}")
    return url.host or host, url.explicit_port


def _clean(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep the known fields that have a usable value."""
    data: dict[str, Any] = {}
    for key in NUMERIC_KEYS:
        value = raw.get(key)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ):
            data[key] = value
    for key in TEXT_KEYS:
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
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EcoTrackerError(str(err) or type(err).__name__) from err
        if not isinstance(raw, dict) or MEASUREMENT_KEYS.isdisjoint(
            data := _clean(raw)
        ):
            raise EcoTrackerError("Unexpected response from device")
        return data
