"""Sensors for the everHome EcoTracker integration."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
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


# Keys are the field names of the /v1/json payload
SENSORS: tuple[SensorEntityDescription, ...] = (
    _power("power"),
    _power("powerPhase1", "power_phase1"),
    _power("powerPhase2", "power_phase2"),
    _power("powerPhase3", "power_phase3"),
    _power("powerAvg", "power_avg"),
    _energy("energyCounterIn", "energy_in"),
    _energy("energyCounterInT1", "energy_in_t1"),
    _energy("energyCounterInT2", "energy_in_t2"),
    _energy("energyCounterOut", "energy_out"),
    SensorEntityDescription(
        key="rssi",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcoTrackerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of a device."""
    async_add_entities(
        EcoTrackerSensor(entry.runtime_data, description) for description in SENSORS
    )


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
        # The serial when the firmware reports one, else the entry stays the identity
        device_id = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{device_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            manufacturer="everHome",
            model="EcoTracker",
            serial_number=entry.unique_id,
            sw_version=data.get("firmwareVersion") or None,
        )
        # Values the meter does not report (single phase, no feed-in, no tariffs)
        if description.key not in data:
            self._attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> StateType:
        """Return the current value."""
        return self.coordinator.data.get(self.entity_description.key)
