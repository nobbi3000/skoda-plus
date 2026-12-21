"""Base for all entities."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig

_UNSET: Any = object()


class SkodaEntity(CoordinatorEntity[SkodaCoordinator]):
    """An entity of the vehicle."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SkodaCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.vin}_{key}"
        name = coordinator.data.get("name") or "Škoda"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.vin)},
            name=f"{name} Plus",
            manufacturer="Škoda Auto",
            model=name,
            serial_number=coordinator.vin,
        )
        self._pending: Any = _UNSET

    def get(self, *path: str) -> Any:
        """Read a value of the vehicle."""
        return dig(self.coordinator.data, *path)

    def pending(self, reported: Any) -> Any:
        """Prefer the value just sent until the vehicle was read again."""
        return reported if self._pending is _UNSET else self._pending

    @callback
    def set_pending(self, value: Any) -> None:
        """Show the value that was just sent."""
        self._pending = value
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Trust the vehicle again."""
        self._pending = _UNSET
        super()._handle_coordinator_update()


class ProfileEntity(SkodaEntity):
    """An entity that belongs to one charging profile."""

    def __init__(
        self, coordinator: SkodaCoordinator, profile_id: int, key: str
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, f"profile_{profile_id}_{key}")
        self.profile_id = profile_id
        self._attr_translation_key = f"profile_{key}"
        self._attr_translation_placeholders = {
            "profile": str(self.profile.get("name") or profile_id)
        }

    @property
    def profile(self) -> dict[str, Any]:
        """Return the profile, empty once it was deleted in the app."""
        for profile in profiles(self.coordinator):
            if profile.get("id") == self.profile_id:
                return profile
        return {}

    @property
    def available(self) -> bool:
        """Return whether the profile still exists."""
        return super().available and bool(self.profile)

    async def async_change(self, change: Callable[[dict[str, Any]], None]) -> None:
        """Change the profile."""
        await self.coordinator.async_change_profile(self.profile_id, change)


def profiles(coordinator: SkodaCoordinator) -> list[dict[str, Any]]:
    """Return the charging profiles of the vehicle."""
    return [
        profile
        for profile in dig(coordinator.data, "chargingProfiles", "profiles") or []
        if isinstance(profile, dict) and profile.get("id") is not None
    ]


def item_by_id(items: Any, item_id: int) -> dict[str, Any]:
    """Return the item with this id from a list."""
    return next((item for item in items or [] if item.get("id") == item_id), {})


@callback
def add_when_reported(
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    create: Callable[[SkodaCoordinator], Iterable[Entity]],
) -> None:
    """Add entities now and whenever the vehicle reports something new."""
    coordinator = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add() -> None:
        if not coordinator.data:
            return
        new = [e for e in create(coordinator) if e.unique_id not in known]
        if new:
            known.update(e.unique_id for e in new if e.unique_id)
            async_add_entities(new)

    _add()
    entry.async_on_unload(coordinator.async_add_listener(_add))
