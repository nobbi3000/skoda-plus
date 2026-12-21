"""Parking position."""

from __future__ import annotations

from homeassistant.components.device_tracker import TrackerEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkodaConfigEntry, SkodaCoordinator
from .entity import SkodaEntity, add_when_reported

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the parking position."""

    def _create(coordinator: SkodaCoordinator) -> list[TrackerEntity]:
        if coordinator.data.get("parkingPosition"):
            return [ParkingPosition(coordinator, "parking_position")]
        return []

    add_when_reported(entry, async_add_entities, _create)


class ParkingPosition(SkodaEntity, TrackerEntity):
    """Where the vehicle is parked. The API gives no position while driving."""

    _attr_translation_key = "parking_position"

    @property
    def latitude(self) -> float | None:
        """Return the latitude."""
        return self.get("parkingPosition", "gpsCoordinates", "latitude")

    @property
    def longitude(self) -> float | None:
        """Return the longitude."""
        return self.get("parkingPosition", "gpsCoordinates", "longitude")
