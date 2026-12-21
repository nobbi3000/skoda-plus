"""Selects."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig
from .entity import SkodaEntity, add_when_reported

PARALLEL_UPDATES = 1

_AMPERE = ("5", "10", "13", "32")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the selects."""

    def _create(coordinator: SkodaCoordinator) -> list[SelectEntity]:
        settings = dig(coordinator.data, "charging", "settings")
        if not settings:
            return []
        entities: list[SelectEntity] = []
        if coordinator.supports("setChargeMode") and settings.get(
            "availableChargeModes"
        ):
            entities.append(ChargeMode(coordinator))
        if coordinator.supports("setChargingCurrent"):
            entities.append(ChargingCurrent(coordinator))
        return entities

    add_when_reported(entry, async_add_entities, _create)


class ChargeMode(SkodaEntity, SelectEntity):
    """Charge mode."""

    _attr_translation_key = "charge_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: SkodaCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator, "charge_mode_control")

    @property
    def options(self) -> list[str]:
        """Return the modes that this vehicle offers."""
        modes = self.get("charging", "settings", "availableChargeModes") or []
        return [mode.lower() for mode in modes if mode != "UNKNOWN"]

    @property
    def current_option(self) -> str | None:
        """Return the mode."""
        mode = self.get("charging", "settings", "preferredChargeMode")
        return self.pending(mode.lower() if mode else None)

    async def async_select_option(self, option: str) -> None:
        """Set the mode."""
        await self.coordinator.async_command(
            self.coordinator.api.async_set_charge_mode(option.upper())
        )
        self.set_pending(option)


class ChargingCurrent(SkodaEntity, SelectEntity):
    """Charging current, in ampere or as reduced/maximum depending on the vehicle."""

    _attr_translation_key = "charging_current"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: SkodaCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator, "charging_current_control")

    @property
    def _in_ampere(self) -> bool:
        """Tell which of the two ways the vehicle understands."""
        parameters = self.coordinator.parameters("setChargingCurrent") or set()
        return (
            "maxChargingCurrentAmpere" in parameters
            and "chargingCurrent" not in parameters
        )

    @property
    def options(self) -> list[str]:
        """Return the possible values."""
        return list(_AMPERE) if self._in_ampere else ["reduced", "maximum"]

    @property
    def current_option(self) -> str | None:
        """Return the value."""
        if self._in_ampere:
            value = self.get("charging", "settings", "maxChargeCurrentAcAmpere")
        else:
            value = self.get("charging", "settings", "maxChargeCurrentAc")
        option = None if value is None else str(value).lower()
        return self.pending(option if option in self.options else None)

    async def async_select_option(self, option: str) -> None:
        """Set the value."""
        value = int(option) if option.isdigit() else option.upper()
        await self.coordinator.async_command(
            self.coordinator.api.async_set_charging_current(value)
        )
        self.set_pending(option)
