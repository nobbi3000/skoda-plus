"""Switches."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import time
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import SkodaApi
from .const import DOMAIN, WEEKDAYS
from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig
from .entity import ProfileEntity, SkodaEntity, add_when_reported, item_by_id, profiles

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SkodaSwitchDescription(SwitchEntityDescription):
    """A function that can be started and stopped."""

    path: tuple[str, ...]
    on: frozenset[str]
    operations: tuple[str, str]
    start: Callable[[SkodaApi], Awaitable[None]]
    stop: Callable[[SkodaApi], Awaitable[None]]


SWITCHES = (
    SkodaSwitchDescription(
        key="charging",
        path=("charging", "status", "state"),
        on=frozenset({"CHARGING"}),
        operations=("startCharging", "stopCharging"),
        start=lambda api: api.async_start_charging(),
        stop=lambda api: api.async_stop_charging(),
    ),
    SkodaSwitchDescription(
        key="ventilation",
        path=("activeVentilation", "state"),
        on=frozenset({"VENTILATION", "PREHEATING"}),
        operations=("startActiveVentilation", "stopActiveVentilation"),
        start=lambda api: api.async_start_ventilation(),
        stop=lambda api: api.async_stop_ventilation(),
    ),
)


@dataclass(frozen=True, kw_only=True)
class ProfileSwitchDescription(SwitchEntityDescription):
    """A setting of a profile with two values."""

    name_in_api: str
    on: str
    off: str


PROFILE_SWITCHES = (
    ProfileSwitchDescription(
        key="reduced_current",
        name_in_api="maxChargingCurrent",
        on="REDUCED",
        off="MAXIMUM",
    ),
    ProfileSwitchDescription(
        key="auto_unlock",
        name_in_api="autoUnlockPlugWhenCharged",
        on="PERMANENT",
        off="OFF",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""

    def _create(coordinator: SkodaCoordinator) -> list[SwitchEntity]:
        entities: list[SwitchEntity] = [
            SkodaSwitch(coordinator, description)
            for description in SWITCHES
            if dig(coordinator.data, *description.path) not in (None, "UNSUPPORTED")
            and coordinator.supports(*description.operations)
        ]
        if not coordinator.supports("updateChargingProfile"):
            return entities
        for profile in profiles(coordinator):
            number = profile["id"]
            settings = profile.get("settings") or {}
            entities += [
                ProfileSwitch(coordinator, number, description)
                for description in PROFILE_SWITCHES
                if settings.get(description.name_in_api) is not None
            ]
            if dig(settings, "minBatteryStateOfCharge", "enabled") is not None:
                entities.append(ProfileMinimumSwitch(coordinator, number))
            for kind, field in (
                ("time", "preferredChargingTimes"),
                ("timer", "timers"),
            ):
                entities += [
                    ProfileItemSwitch(coordinator, number, kind, field, item["id"])
                    for item in profile.get(field) or []
                ]
        return entities

    add_when_reported(entry, async_add_entities, _create)


class _NoTimer:
    """Answer the timer action on a switch that is not a departure timer."""

    async def async_set_timer(self, **kwargs: Any) -> None:
        """Refuse."""
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_a_timer"
        )


class SkodaSwitch(_NoTimer, SkodaEntity, SwitchEntity):
    """Starts and stops a function."""

    entity_description: SkodaSwitchDescription

    def __init__(
        self, coordinator: SkodaCoordinator, description: SkodaSwitchDescription
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def is_on(self) -> bool | None:
        """Return whether the function is running."""
        value = self.get(*self.entity_description.path)
        reported = None
        if value not in (None, "UNKNOWN"):
            reported = value in self.entity_description.on
        return self.pending(reported)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start the function."""
        await self.coordinator.async_command(
            self.entity_description.start(self.coordinator.api)
        )
        self.set_pending(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the function."""
        await self.coordinator.async_command(
            self.entity_description.stop(self.coordinator.api)
        )
        self.set_pending(False)


class _ProfileSwitch(_NoTimer, ProfileEntity, SwitchEntity):
    """Base for settings of a profile."""

    _attr_entity_category = EntityCategory.CONFIG

    async def async_set(self, on: bool) -> None:
        """Change the setting."""
        raise NotImplementedError

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        await self.async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        await self.async_set(False)


class ProfileSwitch(_ProfileSwitch):
    """A setting with two named values."""

    entity_description: ProfileSwitchDescription

    def __init__(
        self,
        coordinator: SkodaCoordinator,
        profile_id: int,
        description: ProfileSwitchDescription,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, profile_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the setting."""
        description = self.entity_description
        value = dig(self.profile, "settings", description.name_in_api)
        return {description.on: True, description.off: False}.get(value)

    async def async_set(self, on: bool) -> None:
        """Change the setting."""
        description = self.entity_description

        def _change(profile: dict[str, Any]) -> None:
            profile["settings"][description.name_in_api] = (
                description.on if on else description.off
            )

        await self.async_change(_change)


class ProfileMinimumSwitch(_ProfileSwitch):
    """Whether the minimum charge is used."""

    def __init__(self, coordinator: SkodaCoordinator, profile_id: int) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, profile_id, "minimum_enabled")

    @property
    def is_on(self) -> bool | None:
        """Return the setting."""
        return dig(self.profile, "settings", "minBatteryStateOfCharge", "enabled")

    async def async_set(self, on: bool) -> None:
        """Change the setting."""

        def _change(profile: dict[str, Any]) -> None:
            profile["settings"]["minBatteryStateOfCharge"]["enabled"] = on

        await self.async_change(_change)


class ProfileItemSwitch(_ProfileSwitch):
    """Whether a charging time or departure timer is used."""

    def __init__(
        self,
        coordinator: SkodaCoordinator,
        profile_id: int,
        kind: str,
        field: str,
        item_id: int,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, profile_id, f"{kind}_{item_id}_enabled")
        self._field = field
        self._item_id = item_id
        self._attr_translation_key = f"profile_{kind}_enabled"
        self._attr_translation_placeholders["number"] = str(item_id)

    @property
    def _item(self) -> dict[str, Any]:
        """Return the charging time or timer."""
        return item_by_id(self.profile.get(self._field), self._item_id)

    @property
    def available(self) -> bool:
        """Return whether the item still exists."""
        return super().available and bool(self._item)

    @property
    def is_on(self) -> bool | None:
        """Return the setting."""
        return self._item.get("enabled")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the details."""
        item = self._item
        names = {
            "startTime": "start",
            "endTime": "end",
            "time": "time",
            "type": "type",
            "oneOffDay": "day",
            "recurringOn": "days",
        }
        return {name: item[key] for key, name in names.items() if item.get(key)}

    async def async_set(self, on: bool) -> None:
        """Change the setting."""

        def _change(profile: dict[str, Any]) -> None:
            item_by_id(profile.get(self._field), self._item_id)["enabled"] = on

        await self.async_change(_change)

    async def async_set_timer(
        self,
        time: time | None = None,
        days: list[str] | None = None,
        one_off_day: str | None = None,
        enabled: bool = True,
    ) -> None:
        """Set time and weekdays of a departure timer in one write."""
        if self._field != "timers":
            await super().async_set_timer()

        def _change(profile: dict[str, Any]) -> None:
            item = item_by_id(profile.get(self._field), self._item_id)
            if time is not None:
                with_seconds = str(item.get("time")).count(":") == 2
                item["time"] = time.strftime("%H:%M:%S" if with_seconds else "%H:%M")
            if one_off_day:
                item["type"] = "ONE_OFF"
                item["oneOffDay"] = one_off_day.upper()
                item.pop("recurringOn", None)
            elif days:
                item["type"] = "RECURRING"
                item["recurringOn"] = [day for day in WEEKDAYS if day.lower() in days]
                item.pop("oneOffDay", None)
            item["enabled"] = enabled

        await self.async_change(_change)
