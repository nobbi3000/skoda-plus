"""Times of the charging profiles."""

from __future__ import annotations

from datetime import time
from typing import Any

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import SkodaConfigEntry, SkodaCoordinator
from .entity import ProfileEntity, add_when_reported, item_by_id, profiles

PARALLEL_UPDATES = 1

_FIELDS = (
    ("time", "preferredChargingTimes", "start", "startTime"),
    ("time", "preferredChargingTimes", "end", "endTime"),
    ("timer", "timers", "time", "time"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the times."""

    def _create(coordinator: SkodaCoordinator) -> list[TimeEntity]:
        if not coordinator.supports("updateChargingProfile"):
            return []
        return [
            ProfileTime(coordinator, profile["id"], kind, items, item["id"], key, field)
            for profile in profiles(coordinator)
            for kind, items, key, field in _FIELDS
            for item in profile.get(items) or []
            if item.get(field)
        ]

    add_when_reported(entry, async_add_entities, _create)


class ProfileTime(ProfileEntity, TimeEntity):
    """Start or end of a charging time, or the time of a departure timer."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: SkodaCoordinator,
        profile_id: int,
        kind: str,
        items: str,
        item_id: int,
        key: str,
        field: str,
    ) -> None:
        """Initialize the time."""
        super().__init__(coordinator, profile_id, f"{kind}_{item_id}_{key}")
        self._items = items
        self._item_id = item_id
        self._field = field
        self._attr_translation_key = f"profile_{kind}_{key}"
        self._attr_translation_placeholders["number"] = str(item_id)

    @property
    def _text(self) -> str | None:
        """Return the time as the API writes it."""
        return item_by_id(self.profile.get(self._items), self._item_id).get(self._field)

    @property
    def available(self) -> bool:
        """Return whether the item still exists."""
        return super().available and self._text is not None

    @property
    def native_value(self) -> time | None:
        """Return the time."""
        return dt_util.parse_time(self._text) if self._text else None

    async def async_set_value(self, value: time) -> None:
        """Set the time, written the same way as the API does."""

        def _change(profile: dict[str, Any]) -> None:
            item = item_by_id(profile.get(self._items), self._item_id)
            with_seconds = str(item.get(self._field)).count(":") == 2
            item[self._field] = value.strftime("%H:%M:%S" if with_seconds else "%H:%M")

        await self.async_change(_change)
