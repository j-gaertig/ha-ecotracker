"""Exercise real config flows, polling and Home Assistant registries."""

import json
from ipaddress import ip_address

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from custom_components.ecotracker.api import EcoTracker, EcoTrackerError
from custom_components.ecotracker.diagnostics import async_get_config_entry_diagnostics


async def setup_meter(hass, host):
    result = await hass.config_entries.flow.async_init(
        "ecotracker", context={"source": "user"}, data={"host": host}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    return entry


def entity_id(hass, entry, key):
    uid = f"{entry.unique_id or entry.entry_id}_{key}"
    return er.async_get(hass).async_get_entity_id("sensor", "ecotracker", uid)


async def test_sensor_lifecycle(hass, meter):
    host, payload = meter
    entry = await setup_meter(hass, f"http://{host}/v1/json")
    power = entity_id(hass, entry, "power")
    energy = entity_id(hass, entry, "energyCounterIn")
    assert hass.states.get(power).state == "125"
    reading = hass.states.get(energy)
    assert float(reading.state) == 145
    assert reading.attributes["unit_of_measurement"] == "kWh"
    assert reading.attributes["state_class"] == "total_increasing"
    assert entity_id(hass, entry, "powerPhase1") is None
    payload.update(powerPhase1=-12, agePower=120001)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    phase = entity_id(hass, entry, "powerPhase1")
    assert hass.states.get(phase).state == hass.states.get(power).state == "unavailable"
    assert float(hass.states.get(energy).state) == 145
    payload.clear()
    await entry.runtime_data.async_refresh()
    assert hass.states.get(energy).state == "unavailable"
    assert hass.states.get(entity_id(hass, entry, "ip_address")).state == host
    payload.update(power=-75)
    await entry.runtime_data.async_refresh()
    assert hass.states.get(power).state == "-75"
    assert hass.states.get(phase).state == "unavailable"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.states.get(power).state == "unavailable"


async def test_options_and_identity(hass, meter):
    host, payload = meter
    entry = await setup_meter(hass, host)
    power = entity_id(hass, entry, "power")
    payload.update(serial="ET-A", ssid="local-network", firmwareVersion="2.0")
    await entry.runtime_data.async_refresh()
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("ecotracker", entry.entry_id), entry.entry_id
    )
    assert (device.serial_number, device.sw_version) == ("ET-A", "2.0")
    options = hass.config_entries.options
    form = await options.async_init(entry.entry_id)
    result = await options.async_configure(form["flow_id"], {"scan_interval": 1.5})
    assert result["errors"] == {"scan_interval": "whole_seconds"}
    await options.async_configure(form["flow_id"], {"scan_interval": 30})
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 30
    assert entity_id(hass, entry, "power") == power
    diag = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    assert not any(value in diag for value in (host, "ET-A", "local-network"))
    payload.update(serial="ET-B", power=999)
    await entry.runtime_data.async_refresh()
    assert hass.states.get(power).state == "unavailable"
    flow = await hass.config_entries.flow.async_init(
        "ecotracker",
        context={"source": "reconfigure", "entry_id": entry.entry_id},
        data={"host": host},
    )
    assert flow["reason"] == "unique_id_mismatch"


async def test_discovery_and_duplicates(hass, meter):
    host, payload = meter
    payload["serial"] = "ET-A"
    ip = ip_address("127.0.0.1")
    info = ZeroconfServiceInfo(
        ip,
        [ip],
        int(host.split(":")[1]),
        "meter.local.",
        "_everhome._tcp.local.",
        "EcoTracker._everhome._tcp.local.",
        {"serial": "ET-B"},
    )
    flow = hass.config_entries.flow
    result = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert result["reason"] == "cannot_connect"
    info.properties["serial"] = "ET-A"
    form = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert form["step_id"] == "discovery_confirm"
    result = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert result["reason"] == "already_in_progress"
    entry = (await flow.async_configure(form["flow_id"], {}))["result"]
    assert entry.unique_id == "ET-A"
    result = await flow.async_init(
        "ecotracker", context={"source": "user"}, data={"host": host}
    )
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries("ecotracker")) == 1


async def test_manual_forms_and_reconfiguration(hass, meter):
    host, payload = meter
    flow = hass.config_entries.flow
    form = await flow.async_init("ecotracker", context={"source": "user"})
    result = await flow.async_configure(form["flow_id"], {"host": "not a host"})
    assert result["errors"] == {"host": "invalid_host"}
    payload.clear()
    result = await flow.async_configure(form["flow_id"], {"host": host})
    assert result["errors"] == {"base": "cannot_connect"}
    payload["energyCounterOut"] = 4500
    entry = (await flow.async_configure(form["flow_id"], {"host": host}))["result"]
    await hass.async_block_till_done()
    export = entity_id(hass, entry, "energyCounterOut")
    assert float(hass.states.get(export).state) == 4.5
    hass.config_entries.async_update_entry(entry, title="Workshop")
    new_host = host.replace("127.0.0.1", "localhost")
    result = await flow.async_init(
        "ecotracker",
        context={"source": "reconfigure", "entry_id": entry.entry_id},
        data={"host": new_host},
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.title == "Workshop"
    assert entry.data["host"] == new_host
    assert entity_id(hass, entry, "energyCounterOut") == export
    assert hass.states.get(entity_id(hass, entry, "ip_address")).state == new_host


async def test_serial_less_zeroconf(hass, meter):
    host, _ = meter
    ip = ip_address("127.0.0.1")
    info = ZeroconfServiceInfo(
        ip,
        [ip],
        int(host.split(":")[1]),
        "meter.local.",
        "_everhome._tcp.local.",
        "EcoTracker._everhome._tcp.local.",
        {},
    )
    flow = hass.config_entries.flow
    form = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert form["step_id"] == "discovery_confirm"
    entry = (await flow.async_configure(form["flow_id"], {}))["result"]
    assert entry.unique_id is None
    assert entry.data["host"] == host


async def test_dhcp_enrichment(hass, meter):
    host, _ = meter
    entry = await setup_meter(hass, host)
    power = entity_id(hass, entry, "power")
    info = DhcpServiceInfo("127.0.0.1", "ecotracker", "001122334455")
    result = await hass.config_entries.flow.async_init(
        "ecotracker", context={"source": "dhcp"}, data=info
    )
    assert result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["host"] == host
    assert entity_id(hass, entry, "power") == power
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("ecotracker", entry.entry_id), entry.entry_id
    )
    assert ("mac", "00:11:22:33:44:55") in device.connections


async def test_serial_rediscovery_and_conflicting_addresses(hass, monkeypatch):
    payload = {"serial": "ET-A", "power": 100}

    async def read(self):
        if not payload:
            raise EcoTrackerError("Offline")
        return payload.copy()

    monkeypatch.setattr(EcoTracker, "async_get_data", read)
    flow = hass.config_entries.flow
    entry = await setup_meter(hass, "192.0.2.10")
    power = entity_id(hass, entry, "power")
    mac = DhcpServiceInfo("192.0.2.10", "ecotracker", "001122334455")
    result = await flow.async_init("ecotracker", context={"source": "dhcp"}, data=mac)
    assert result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["mac"] == "00:11:22:33:44:55"
    ip = ip_address("192.0.2.11")
    info = ZeroconfServiceInfo(
        ip,
        [ip],
        80,
        "meter.local.",
        "_everhome._tcp.local.",
        "EcoTracker._everhome._tcp.local.",
        {"serial": "ET-A"},
    )
    result = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert result["reason"] == "already_configured"
    await hass.async_block_till_done()
    assert entry.data["host"] == str(ip)
    assert entity_id(hass, entry, "power") == power
    form = await flow.async_init(
        "ecotracker", context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    payload.clear()
    result = await flow.async_configure(form["flow_id"], {"host": "192.0.2.12"})
    assert result["errors"] == {"base": "cannot_connect"}
    assert entry.data["host"] == str(ip)
    for source, data in (
        ("zeroconf", info),
        ("dhcp", DhcpServiceInfo("192.0.2.12", "ecotracker", "001122334466")),
    ):
        result = await flow.async_init(
            "ecotracker", context={"source": source}, data=data
        )
        assert result["reason"] == "cannot_connect"


async def test_cross_discovery(hass, monkeypatch):
    async def read(self):
        return {"power": 32}

    monkeypatch.setattr(EcoTracker, "async_get_data", read)
    flow = hass.config_entries.flow
    ip = ip_address("192.0.2.10")
    info = ZeroconfServiceInfo(
        ip,
        [ip],
        80,
        "meter.local.",
        "_everhome._tcp.local.",
        "EcoTracker._everhome._tcp.local.",
        {"serial": "ET-A"},
    )
    first = await flow.async_init(
        "ecotracker", context={"source": "zeroconf"}, data=info
    )
    assert first["step_id"] == "discovery_confirm"
    result = await flow.async_init(
        "ecotracker",
        context={"source": "dhcp"},
        data=DhcpServiceInfo(str(ip), "ecotracker", "001122334455"),
    )
    assert result["reason"] == "already_in_progress"
    await setup_meter(hass, str(ip))
    result = await flow.async_configure(first["flow_id"], {})
    assert result["reason"] == "already_configured"


async def test_dhcp_address_swap(hass, monkeypatch):
    async def read(self):
        return {"power": 25}

    monkeypatch.setattr(EcoTracker, "async_get_data", read)
    flow = hass.config_entries.flow

    async def discover(host, mac):
        return await flow.async_init(
            "ecotracker",
            context={"source": "dhcp"},
            data=DhcpServiceInfo(host, "ecotracker", mac),
        )

    first, second = "192.0.2.1", "192.0.2.2"
    mac_a, mac_b = "001122334455", "001122334466"
    a = await discover(first, mac_a)
    entry_a = (await flow.async_configure(a["flow_id"], {}))["result"]
    b = await discover(second, mac_b)
    entry_b = (await flow.async_configure(b["flow_id"], {}))["result"]
    await hass.async_block_till_done()
    power_a = entity_id(hass, entry_a, "power")
    power_b = entity_id(hass, entry_b, "power")
    await discover(second, mac_a)
    await hass.async_block_till_done()
    assert entry_a.title == f"EcoTracker {second}"
    assert hass.states.get(power_a).state == "25"
    assert hass.states.get(power_b).state == "unavailable"
    await hass.config_entries.async_reload(entry_b.entry_id)
    assert entry_b.state is ConfigEntryState.SETUP_RETRY
    await discover(first, mac_b)
    await hass.async_block_till_done()
    assert entry_b.data["host"] == first
    assert hass.states.get(power_b).state == "25"
    assert hass.states.get(power_a).state == "25"
    new = await discover(second, "001122334477")
    assert new["step_id"] == "discovery_confirm"
    assert hass.states.get(power_a).state == "unavailable"
    replacement = (await flow.async_configure(new["flow_id"], {}))["result"]
    await hass.async_block_till_done()
    assert hass.states.get(entity_id(hass, replacement, "power")).state == "25"
    assert hass.states.get(power_a).state == "unavailable"


async def test_registry_migration_and_user_choice(hass, meter):
    host, payload = meter
    payload.update(powerPhase1=35, powerPhase2=75)
    entry = await setup_meter(hass, host)
    registry = er.async_get(hass)
    phase1 = entity_id(hass, entry, "powerPhase1")
    phase2 = entity_id(hass, entry, "powerPhase2")
    await hass.config_entries.async_unload(entry.entry_id)
    registry.async_update_entity(
        phase1, disabled_by=er.RegistryEntryDisabler.INTEGRATION
    )
    registry.async_update_entity(phase2, disabled_by=er.RegistryEntryDisabler.USER)
    del payload["powerPhase1"]
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(phase1).disabled
    payload["powerPhase1"] = 55
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(phase1).state == "55"
    assert registry.async_get(phase2).disabled_by is er.RegistryEntryDisabler.USER
