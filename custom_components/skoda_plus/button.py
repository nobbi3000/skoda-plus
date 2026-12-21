"""Button to read the vehicle now."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SkodaConfigEntry
from .entity import SkodaEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([RefreshButton(entry.runtime_data, "refresh")])


class RefreshButton(SkodaEntity, ButtonEntity):
    """Reads the vehicle now, which costs one request."""

    _attr_translation_key = "refresh"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    async def async_press(self) -> None:
        """Read the vehicle."""
        quota = self.coordinator.api.quota
        if quota.remaining == 0 and quota.reset_at and quota.reset_at > dt_util.utcnow():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="rate_limit"
            )
        await self.coordinator.async_refresh()
