"""Škoda Plus: everything the official MyŠkoda Public API offers."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import ATTR_TEMPERATURE, CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import SkodaApi
from .const import CONF_VIN, DOMAIN, WEEKDAYS
from .coordinator import SkodaConfigEntry, SkodaCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.DEVICE_TRACKER,
    Platform.IMAGE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the action."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "start_climate",
        entity_domain=CLIMATE_DOMAIN,
        schema={
            vol.Optional(ATTR_TEMPERATURE): vol.All(
                vol.Coerce(float), vol.Range(min=16, max=30)
            ),
            vol.Optional("without_external_power", default=True): cv.boolean,
            vol.Optional("heater_source"): vol.In(["automatic", "electric"]),
        },
        func="async_start",
    )
    weekdays = [day.lower() for day in WEEKDAYS]
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "set_departure_timer",
        entity_domain=SWITCH_DOMAIN,
        schema={
            vol.Optional("time"): cv.time,
            vol.Exclusive("days", "when"): vol.All(
                cv.ensure_list, [vol.In(weekdays)], vol.Length(min=1)
            ),
            vol.Exclusive("one_off_day", "when"): vol.In(weekdays),
            vol.Optional("enabled", default=True): cv.boolean,
        },
        func="async_set_timer",
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SkodaConfigEntry) -> bool:
    """Set up one vehicle."""
    vin = entry.data[CONF_VIN]
    api = SkodaApi(async_get_clientsession(hass), entry.data[CONF_API_KEY], vin)
    coordinator = SkodaCoordinator(hass, entry, api, vin)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_cancel_refresh)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SkodaConfigEntry) -> bool:
    """Unload one vehicle."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
