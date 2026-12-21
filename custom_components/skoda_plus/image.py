"""Picture of the vehicle."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import SkodaConfigEntry, SkodaCoordinator
from .entity import SkodaEntity, add_when_reported

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the picture."""

    def _create(coordinator: SkodaCoordinator) -> list[ImageEntity]:
        if coordinator.data.get("renderUrl"):
            return [VehicleImage(hass, coordinator)]
        return []

    add_when_reported(entry, async_add_entities, _create)


class VehicleImage(SkodaEntity, ImageEntity):
    """The vehicle as configured. Loading it does not count against the quota."""

    _attr_translation_key = "vehicle"

    def __init__(self, hass: HomeAssistant, coordinator: SkodaCoordinator) -> None:
        """Initialize the picture."""
        SkodaEntity.__init__(self, coordinator, "image")
        ImageEntity.__init__(self, hass)
        self._attr_image_url = self.get("renderUrl")
        self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Load the picture again only if its address changed."""
        url = self.get("renderUrl")
        if url and url != self._attr_image_url:
            self._attr_image_url = url
            self._cached_image = None
            self._attr_image_last_updated = dt_util.utcnow()
        super()._handle_coordinator_update()
