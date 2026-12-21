"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass as DeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig
from .entity import SkodaEntity, add_when_reported

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SkodaBinaryDescription(BinarySensorEntityDescription):
    """Where a binary sensor finds its value."""

    path: tuple[str, ...]
    on: Any = True
    off: Any = False
    value_fn: Callable[[dict[str, Any]], bool | None] | None = None


def _unlocked(data: dict[str, Any]) -> bool | None:
    """Prefer the lock status that the API calls reliable."""
    overall = dig(data, "status", "overall")
    reliable = {"LOCKED": False, "UNLOCKED": True}.get(
        dig(overall, "reliableLockStatus")
    )
    if reliable is not None:
        return reliable
    return {"YES": False, "NO": True}.get(dig(overall, "locked"))


def _opening(key: str, device_class: DeviceClass, *path: str) -> SkodaBinaryDescription:
    """Describe something that can be open."""
    return SkodaBinaryDescription(
        key=key, device_class=device_class, path=path, on="OPEN", off="CLOSED"
    )


BINARY_SENSORS: tuple[SkodaBinaryDescription, ...] = (
    SkodaBinaryDescription(
        key="lock",
        device_class=DeviceClass.LOCK,
        path=("status", "overall", "locked"),
        value_fn=_unlocked,
    ),
    _opening("doors", DeviceClass.DOOR, "status", "overall", "doors"),
    _opening("windows", DeviceClass.WINDOW, "status", "overall", "windows"),
    _opening("sunroof", DeviceClass.WINDOW, "status", "detail", "sunroof"),
    _opening("trunk", DeviceClass.DOOR, "status", "detail", "trunk"),
    _opening("bonnet", DeviceClass.DOOR, "status", "detail", "bonnet"),
    SkodaBinaryDescription(
        key="lights",
        device_class=DeviceClass.LIGHT,
        path=("status", "overall", "lights"),
        on="ON",
        off="OFF",
    ),
    SkodaBinaryDescription(
        key="moving",
        device_class=DeviceClass.MOVING,
        path=("parkingPosition", "state"),
        on="IN_MOTION",
        off="PARKED",
    ),
    SkodaBinaryDescription(
        key="charging_cable",
        device_class=DeviceClass.PLUG,
        path=("charging", "status", "plugConnectionState"),
        on="CONNECTED",
        off="DISCONNECTED",
    ),
    SkodaBinaryDescription(
        key="charging_cable_lock",
        device_class=DeviceClass.LOCK,
        path=("charging", "status", "plugLockState"),
        on="UNLOCKED",
        off="LOCKED",
    ),
    SkodaBinaryDescription(
        key="saved_location", path=("charging", "isVehicleInSavedLocation")
    ),
    SkodaBinaryDescription(
        key="battery_care",
        path=("charging", "settings", "chargingCareMode"),
        on="ACTIVATED",
        off="DEACTIVATED",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaBinaryDescription(
        key="auto_unlock_plug",
        path=("charging", "settings", "autoUnlockPlugWhenCharged"),
        on="PERMANENT",
        off="OFF",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaBinaryDescription(
        key="window_heating_front",
        device_class=DeviceClass.HEAT,
        path=("airConditioning", "windowHeating", "front"),
        on="ON",
        off="OFF",
    ),
    SkodaBinaryDescription(
        key="window_heating_rear",
        device_class=DeviceClass.HEAT,
        path=("airConditioning", "windowHeating", "rear"),
        on="ON",
        off="OFF",
    ),
    SkodaBinaryDescription(
        key="window_heating_enabled",
        path=("airConditioning", "windowHeating", "enabled"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaBinaryDescription(
        key="climate_at_unlock",
        path=("airConditioning", "airConditioningAtUnlock"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaBinaryDescription(
        key="climate_without_power",
        path=("airConditioning", "airConditioningWithoutExternalPower"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""

    def _create(coordinator: SkodaCoordinator) -> list[BinarySensorEntity]:
        return [
            SkodaBinarySensor(coordinator, description)
            for description in BINARY_SENSORS
            if dig(coordinator.data, *description.path) not in (None, "UNSUPPORTED")
        ]

    add_when_reported(entry, async_add_entities, _create)


class SkodaBinarySensor(SkodaEntity, BinarySensorEntity):
    """A yes or no value of the vehicle."""

    entity_description: SkodaBinaryDescription

    def __init__(
        self, coordinator: SkodaCoordinator, description: SkodaBinaryDescription
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def is_on(self) -> bool | None:
        """Return the value, None if the vehicle does not know it."""
        description = self.entity_description
        if description.value_fn:
            return description.value_fn(self.coordinator.data)
        value = self.get(*description.path)
        if value == description.on:
            return True
        return False if value == description.off else None
