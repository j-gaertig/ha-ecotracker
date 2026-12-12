"""Validate addresses and device responses at the HTTP boundary."""

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.ecotracker.api import EcoTracker, EcoTrackerError, normalize_host


@pytest.mark.parametrize(
    ("address", "host"),
    [
        (" http://Meter.Local:80/v1/json ", "meter.local"),
        ("192.0.2.1:8080", "192.0.2.1:8080"),
        ("2001:db8::1", "[2001:db8::1]"),
        ("http://[::1]:8080/", "[::1]:8080"),
        ("", None),
        ("bad host", None),
        ("192.0.2.256", None),
        ("meter:0", None),
        ("meter:", None),
        ("meter:65536", None),
        ("https://meter", None),
        ("http://user:pass@meter", None),
        ("meter/not-a-reading", None),
    ],
)
def test_normalize_host(address, host):
    assert normalize_host(address) == host


async def test_partial_reading(meter):
    host, payload = meter
    payload.update(
        power=-50,
        powerAvg=False,
        agePower=-1,
        energyCounterIn=0,
        energyCounterOut=-1,
        powerPhase1=float("nan"),
        powerPhase2=float("inf"),
        serial=123,
        ssid=" test ",
        rssi=-72,
        unknown=42,
    )
    async with aiohttp.ClientSession() as session:
        assert await EcoTracker(session, host).async_get_data() == {
            "power": -50,
            "energyCounterIn": 0,
            "serial": "123",
            "ssid": "test",
            "rssi": -72,
        }


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, "[]"),
        (200, "not JSON"),
        (200, '{"rssi": -50}'),
        (200, '{"power":' + "9" * 400 + "}"),
        (503, '{"power": 12}'),
        (302, ""),
    ],
)
async def test_unusable_reading(status, body):
    async def read(request):
        return web.Response(status=status, text=body, headers={"Location": "/other"})

    app = web.Application()
    app.router.add_get("/v1/json", read)
    async with TestServer(app) as server, aiohttp.ClientSession() as session:
        with pytest.raises(EcoTrackerError):
            await EcoTracker(
                session, server.make_url("/").host_port_subcomponent
            ).async_get_data()
