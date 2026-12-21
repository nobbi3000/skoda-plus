"""Diagnostics: the complete answer of the API without personal data."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import SkodaConfigEntry

_REDACT = {
    "vin",
    "name",
    "licensePlate",
    "renderUrl",
    "latitude",
    "longitude",
    "formattedAddress",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SkodaConfigEntry
) -> dict[str, Any]:
    """Return the data for a download."""
    coordinator = entry.runtime_data
    vehicle = dict(coordinator.raw.get("vehicle") or {})
    # The names of the operations are no personal data and needed for support.
    operations = vehicle.pop("operations", None)
    return {
        "options": dict(entry.options),
        "quota": {
            "limit": coordinator.api.quota.limit,
            "remaining": coordinator.api.quota.remaining,
            "reset_at": coordinator.api.quota.reset_at,
        },
        "key_expires_at": coordinator.api.key_expires_at,
        "last_success": coordinator.last_success,
        "unknown_fields": coordinator.unknown_fields,
        "errors": coordinator.errors,
        "operations": operations,
        "vehicle": async_redact_data(vehicle, _REDACT),
    }
