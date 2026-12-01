"""Client for the local EcoTracker HTTP API (GET http://<host>/v1/json)."""

from typing import Any

import aiohttp
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=10)


class EcoTrackerError(Exception):
    """The device could not be read."""


def normalize_host(value: str) -> str | None:
    """Return host[:port] from user input like an IP or a URL, None if invalid."""
    value = value.strip()
    try:
        url = URL(value if "://" in value else f"http://{value}")
    except ValueError:
        return None
    return url.host_port_subcomponent if url.host else None


class EcoTracker:
    """Reads the current meter values from an EcoTracker."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Initialize the client, host is host[:port]."""
        self._session = session
        self._url = f"http://{host}/v1/json"

    async def async_get_data(self) -> dict[str, Any]:
        """Return the JSON payload, it always contains the current power."""
        try:
            async with self._session.get(self._url, timeout=TIMEOUT) as response:
                response.raise_for_status()
                data = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EcoTrackerError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict) or "power" not in data:
            raise EcoTrackerError("Unexpected response from device")
        return data
