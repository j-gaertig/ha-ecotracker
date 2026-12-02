"""Sensors for the everHome EcoTracker integration."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    CONF_MAC,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, STALE_POWER_MS
from .coordinator import EcoTrackerConfigEntry, EcoTrackerCoordinator

PARALLEL_UPDATES = 0


def _power(key: str, translation_key: str | None = None) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=translation_key,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    )


def _energy(key: str, translation_key: str) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key,
        translation_key=translation_key,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
    )


POWER_SENSORS: tuple[SensorEntityDescription, ...] = (
    _power("power"),
    _power("powerPhase1", "power_phase1"),
    _power("powerPhase2", "power_phase2"),
    _power("powerPhase3", "power_phase3"),
    _power("powerAvg", "power_avg"),
)
POWER_KEYS = frozenset(description.key for description in POWER_SENSORS)

# Keys are the field names of the /v1/json payload
SENSORS: tuple[SensorEntityDescription, ...] = (
    *POWER_SENSORS,
    _energy("energyCounterIn", "energy_in"),
    _energy("energyCounterInT1", "energy_in_t1"),
    _energy("energyCounterInT2", "energy_in_t2"),
    _energy("energyCounterOut", "energy_out"),
    SensorEntityDescription(
        key="agePower",
        translation_key="age_power",
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    SensorEntityDescription(
        key="rssi",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    SensorEntityDescription(
        key="ssid",
        translation_key="ssid",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

# Not part of the payload, the address the device is polled at
ADDRESS_SENSOR = SensorEntityDescription(
    key="ip_address",
    translation_key="ip_address",
    entity_category=EntityCategory.DIAGNOSTIC,
)


def _device_id(entry: EcoTrackerConfigEntry) -> str:
    """Return the serial or MAC when known, else the entry is the identity."""
    return entry.unique_id or entry.entry_id


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors a device reports, and add more once they appear."""
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    prefix = f"{_device_id(entry)}_"
    registered = {
        reg.unique_id.removeprefix(prefix): reg
        for reg in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    added: set[str] = set()

    @callback
    def _async_add_new() -> None:
        new = [
            d
            for d in SENSORS
            if d.key not in added and (d.key in coordinator.data or d.key in registered)
        ]
        for description in new:
            added.add(description.key)
            reg = registered.get(description.key)
            # Older versions disabled values a meter did not report at setup
            if (
                reg is not None
                and reg.disabled_by is er.RegistryEntryDisabler.INTEGRATION
                and description.entity_registry_enabled_default
                and description.key in coordinator.data
            ):
                registry.async_update_entity(reg.entity_id, disabled_by=None)
        if new:
            async_add_entities(EcoTrackerSensor(coordinator, d) for d in new)

    async_add_entities([EcoTrackerAddressSensor(coordinator, ADDRESS_SENSOR)])
    _async_add_new()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new))


class EcoTrackerSensor(CoordinatorEntity[EcoTrackerCoordinator], SensorEntity):
    """A single value of the EcoTracker payload."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: EcoTrackerCoordinator, description: SensorEntityDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        data = coordinator.data
        entry = coordinator.config_entry
        device_id = _device_id(entry)
        self._attr_unique_id = f"{device_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="everHome",
            model="EcoTracker",
            serial_number=data.get("serial") or None,
            sw_version=data.get("firmwareVersion") or None,
            configuration_url=f"http://{coordinator.host}/v1/json",
        )
        if mac := entry.data.get(CONF_MAC):
            self._attr_device_info["connections"] = {(CONNECTION_NETWORK_MAC, mac)}

    @property
    def available(self) -> bool:
        """Return if the device reports this value and it is current."""
        data = self.coordinator.data
        key = self.entity_description.key
        if not super().available or data.get(key) is None:
            return False
        age = data.get("agePower")
        return not (
            key in POWER_KEYS
            and isinstance(age, (int, float))
            and age > STALE_POWER_MS
        )

    @property
    def native_value(self) -> StateType:
        """Return the current value."""
        return self.coordinator.data.get(self.entity_description.key)


class EcoTrackerAddressSensor(EcoTrackerSensor):
    """The IP address (or host) the device is polled at."""

    @property
    def available(self) -> bool:
        """Stay available, the address helps to find an offline device."""
        return True

    @property
    def native_value(self) -> StateType:
        """Return the configured host."""
        return self.coordinator.host
