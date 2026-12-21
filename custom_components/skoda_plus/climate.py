"""Air conditioning."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SkodaConfigEntry, SkodaCoordinator
from .entity import SkodaEntity, add_when_reported
from .sensor import as_celsius

PARALLEL_UPDATES = 1

_ACTIONS = {
    "OFF": HVACAction.OFF,
    "COMPLETED": HVACAction.OFF,
    "COOLING": HVACAction.COOLING,
    "HEATING": HVACAction.HEATING,
    "HEATING_AUXILIARY": HVACAction.HEATING,
    "VENTILATION": HVACAction.FAN,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the air conditioning."""

    def _create(coordinator: SkodaCoordinator) -> list[ClimateEntity]:
        if coordinator.data.get("airConditioning") and coordinator.supports(
            "startAirConditioning", "stopAirConditioning"
        ):
            return [SkodaClimate(coordinator)]
        return []

    add_when_reported(entry, async_add_entities, _create)


class SkodaClimate(SkodaEntity, ClimateEntity):
    """Air conditioning of the vehicle."""

    _attr_translation_key = "climate"
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT_COOL]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16
    _attr_max_temp = 30
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator: SkodaCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, "climate")
        self._reported = self._reported_target()
        self._attr_native_target_temperature = self._reported

    def _reported_target(self) -> float | None:
        """Return the target temperature known to the vehicle."""
        return as_celsius(self.get("airConditioning", "targetTemperature"))

    @callback
    def _handle_coordinator_update(self) -> None:
        """Keep a temperature chosen here until the vehicle reports another one."""
        reported = self._reported_target()
        if reported is not None and reported != self._reported:
            self._reported = reported
            self._attr_native_target_temperature = reported
        super()._handle_coordinator_update()

    @property
    def hvac_action(self) -> HVACAction | None:
        """Return what the vehicle is doing."""
        return _ACTIONS.get(self.get("airConditioning", "state"))

    @property
    def hvac_mode(self) -> HVACMode | None:
        """Return whether the air conditioning is on."""
        action = self.hvac_action
        reported = None
        if action is not None:
            reported = HVACMode.OFF if action is HVACAction.OFF else HVACMode.HEAT_COOL
        return self.pending(reported)

    async def async_start(
        self,
        temperature: float | None = None,
        without_external_power: bool = True,
        heater_source: str | None = None,
    ) -> None:
        """Start the air conditioning."""
        target = temperature if temperature is not None else self.native_target_temperature
        parameters = self.coordinator.parameters("startAirConditioning")
        send = parameters is None or "targetTemperature" in parameters
        await self.coordinator.async_command(
            self.coordinator.api.async_start_climate(
                target if send else None,
                without_external_power=without_external_power,
                heater_source=heater_source.upper() if heater_source else None,
            )
        )
        self._attr_native_target_temperature = target
        self.set_pending(HVACMode.HEAT_COOL)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Start or stop the air conditioning."""
        if hvac_mode == HVACMode.OFF:
            await self.coordinator.async_command(
                self.coordinator.api.async_stop_climate()
            )
            self.set_pending(HVACMode.OFF)
        else:
            await self.async_start()

    async def async_turn_on(self) -> None:
        """Start the air conditioning."""
        await self.async_start()

    async def async_turn_off(self) -> None:
        """Stop the air conditioning."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the temperature. The API only takes it together with a start."""
        temperature = kwargs[ATTR_TEMPERATURE]
        mode = kwargs.get(ATTR_HVAC_MODE) or self.hvac_mode
        if mode == HVACMode.HEAT_COOL:
            await self.async_start(temperature)
            return
        if mode == HVACMode.OFF and self.hvac_mode == HVACMode.HEAT_COOL:
            await self.async_set_hvac_mode(HVACMode.OFF)
        self._attr_native_target_temperature = temperature
        self.async_write_ha_state()
