"""Client for the local EcoTracker HTTP API (GET http://<host>/v1/json)."""

from typing import Any

import aiohttp
from yarl import URL

TIMEOUT = aiohttp.ClientTimeout(total=10)


class EcoTrackerError(Exception):
    """The device could not be read."""


class EcoTracker:
    """Reads the current meter values from an EcoTracker."""

    def __init__(self, session: aiohttp.ClientSession, host: str) -> None:
        """Initialize the client."""
        self._session = session
        self._url = URL.build(scheme="http", host=host, path="/v1/json")

    async def async_get_data(self) -> dict[str, Any]:
        """Return the JSON payload, it always contains the serial."""
        try:
            async with self._session.get(self._url, timeout=TIMEOUT) as response:
                response.raise_for_status()
                data = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise EcoTrackerError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict) or not data.get("serial"):
            raise EcoTrackerError("Unexpected response from device")
        return data
