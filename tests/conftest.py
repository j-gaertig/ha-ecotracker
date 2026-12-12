"""Isolated Home Assistant Core and local EcoTracker HTTP endpoint."""

from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant import bootstrap, loader
from homeassistant.core import HomeAssistant


@pytest.fixture
async def hass(tmp_path, unused_tcp_port):
    (tmp_path / "custom_components").symlink_to(
        Path(__file__).parents[1] / "custom_components", target_is_directory=True
    )
    instance = HomeAssistant(str(tmp_path))
    loader.async_setup(instance)
    instance.config.skip_pip = True
    try:
        config = {"http": {"server_host": "127.0.0.1", "server_port": unused_tcp_port}}
        assert await bootstrap.async_from_config_dict(config, instance)
        await instance.async_start()
        yield instance
    finally:
        await instance.async_stop(force=True)


@pytest.fixture
async def meter():
    payload = {"power": 125, "energyCounterIn": 145000, "agePower": 150}

    async def read(request):
        return web.json_response(payload)

    app = web.Application()
    app.router.add_get("/v1/json", read)
    async with TestServer(app) as server:
        yield server.make_url("/v1/json").host_port_subcomponent, payload
