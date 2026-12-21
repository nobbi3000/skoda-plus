"""Setup dialog."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_API_KEY, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    SkodaApi,
    SkodaApiError,
    SkodaAuthError,
    SkodaConnectionError,
    SkodaRateLimitError,
)
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_IDLE_INTERVAL,
    CONF_RESERVE,
    CONF_VIN,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_IDLE_INTERVAL,
    DEFAULT_RESERVE,
    DOMAIN,
    KEY_PORTAL_URL,
)
from .coordinator import SkodaConfigEntry

_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_PLACEHOLDERS = {"portal_url": KEY_PORTAL_URL}


class SkodaPlusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for vehicle and API key."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: SkodaConfigEntry) -> SkodaPlusOptionsFlow:
        """Return the options dialog."""
        return SkodaPlusOptionsFlow()

    async def _async_check(
        self, vin: str, api_key: str
    ) -> tuple[dict[str, Any], str | None]:
        """Try the key. Returns the vehicle or the reason why it failed."""
        api = SkodaApi(async_get_clientsession(self.hass), api_key, vin)
        try:
            return (await api.async_get())["vehicle"], None
        except SkodaAuthError:
            return {}, "invalid_auth"
        except SkodaRateLimitError:
            return {}, "rate_limit"
        except SkodaConnectionError:
            return {}, "cannot_connect"
        except SkodaApiError as err:
            if err.status in (400, 404):
                return {}, "vehicle_not_found"
            return {}, "api_error"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the vehicle identification number and the API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            vin = user_input[CONF_VIN].strip().upper()
            api_key = user_input[CONF_API_KEY].strip()
            if len(vin) != 17 or not vin.isalnum():
                errors[CONF_VIN] = "invalid_vin"
            else:
                await self.async_set_unique_id(vin)
                self._abort_if_unique_id_configured()
                vehicle, error = await self._async_check(vin, api_key)
                if error is None:
                    return self.async_create_entry(
                        title=f"Škoda {vehicle.get('name') or vin[-6:]} Plus",
                        data={CONF_VIN: vin, CONF_API_KEY: api_key},
                    )
                errors["base"] = error
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_VIN, default=(user_input or {}).get(CONF_VIN, vol.UNDEFINED)
                ): TextSelector(),
                vol.Required(CONF_API_KEY): _KEY,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
            description_placeholders=_PLACEHOLDERS,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """React to an expired key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            api_key = user_input[CONF_API_KEY].strip()
            _, error = await self._async_check(entry.data[CONF_VIN], api_key)
            if error is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: api_key}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): _KEY}),
            errors=errors,
            description_placeholders=_PLACEHOLDERS,
        )


def _number(low: int, high: int, unit: str | None = None) -> NumberSelector:
    """Describe a number field."""
    config = NumberSelectorConfig(
        min=low, max=high, step=1, mode=NumberSelectorMode.BOX
    )
    if unit:
        config["unit_of_measurement"] = unit
    return NumberSelector(config)


class SkodaPlusOptionsFlow(OptionsFlowWithReload):
    """How often the vehicle is read."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the intervals."""
        if user_input is not None:
            return self.async_create_entry(
                data={key: int(value) for key, value in user_input.items()}
            )
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_IDLE_INTERVAL,
                    default=options.get(CONF_IDLE_INTERVAL, DEFAULT_IDLE_INTERVAL),
                ): _number(3, 120, UnitOfTime.MINUTES),
                vol.Required(
                    CONF_ACTIVE_INTERVAL,
                    default=options.get(CONF_ACTIVE_INTERVAL, DEFAULT_ACTIVE_INTERVAL),
                ): _number(2, 60, UnitOfTime.MINUTES),
                vol.Required(
                    CONF_RESERVE, default=options.get(CONF_RESERVE, DEFAULT_RESERVE)
                ): _number(0, 20),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
