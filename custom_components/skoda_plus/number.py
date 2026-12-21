"""Numbers."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig
from .entity import ProfileEntity, SkodaEntity, add_when_reported, profiles

PARALLEL_UPDATES = 1

_TARGET = ("settings", "targetStateOfChargeInPercent")
_MINIMUM = (
    "settings",
    "minBatteryStateOfCharge",
    "minimumBatteryStateOfChargeInPercent",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the numbers."""

    def _create(coordinator: SkodaCoordinator) -> list[NumberEntity]:
        entities: list[NumberEntity] = []
        if coordinator.data.get("charging") and coordinator.supports(
            "setChargingLimit"
        ):
            entities.append(ChargeLimit(coordinator))
        if coordinator.supports("updateChargingProfile"):
            for profile in profiles(coordinator):
                for key, path, low, high in (
                    ("target", _TARGET, 50, 100),
                    ("minimum", _MINIMUM, 0, 50),
                ):
                    if dig(profile, *path) is not None:
                        entities.append(
                            ProfileNumber(
                                coordinator, profile["id"], key, path, low, high
                            )
                        )
        return entities

    add_when_reported(entry, async_add_entities, _create)


class _PercentNumber(NumberEntity):
    """A percentage in steps of ten."""

    _attr_device_class = NumberDeviceClass.BATTERY
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value = 50
    _attr_native_max_value = 100
    _attr_native_step = 10

    def checked(self, value: float) -> int:
        """Reject values between the steps, Home Assistant only checks the range."""
        if value % 10:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_step"
            )
        return int(value)


class ChargeLimit(SkodaEntity, _PercentNumber):
    """Charge limit of the vehicle."""

    _attr_translation_key = "charge_limit"

    def __init__(self, coordinator: SkodaCoordinator) -> None:
        """Initialize the number."""
        super().__init__(coordinator, "charge_limit_control")

    @property
    def native_value(self) -> int | None:
        """Return the limit."""
        return self.pending(
            self.get("charging", "settings", "targetStateOfChargeInPercent")
        )

    async def async_set_native_value(self, value: float) -> None:
        """Set the limit."""
        percent = self.checked(value)
        await self.coordinator.async_command(
            self.coordinator.api.async_set_charging_limit(percent)
        )
        self.set_pending(percent)


class ProfileNumber(ProfileEntity, _PercentNumber):
    """A percentage of a charging profile."""

    def __init__(
        self,
        coordinator: SkodaCoordinator,
        profile_id: int,
        key: str,
        path: tuple[str, ...],
        low: int,
        high: int,
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, profile_id, key)
        self._path = path
        self._attr_native_min_value = low
        self._attr_native_max_value = high

    @property
    def native_value(self) -> int | None:
        """Return the percentage."""
        return dig(self.profile, *self._path)

    async def async_set_native_value(self, value: float) -> None:
        """Set the percentage."""
        percent = self.checked(value)

        def _change(profile: dict[str, Any]) -> None:
            dig(profile, *self._path[:-1])[self._path[-1]] = percent

        await self.async_change(_change)
