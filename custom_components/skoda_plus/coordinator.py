"""Update coordinator with quota protection."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from copy import deepcopy
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SkodaApi, SkodaApiError, SkodaAuthError, SkodaRateLimitError
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_IDLE_INTERVAL,
    CONF_RESERVE,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_IDLE_INTERVAL,
    DEFAULT_RESERVE,
    DOMAIN,
    ERROR_SECTIONS,
    KEEP_SECTION_SECONDS,
    KNOWN_FIELDS,
)

_LOGGER = logging.getLogger(__name__)

_REFRESH_AFTER_COMMAND = 45
_PROFILE_MAX_AGE = timedelta(seconds=60)
_ACTIVE_CLIMATE = {"COOLING", "HEATING", "HEATING_AUXILIARY", "VENTILATION"}

type SkodaConfigEntry = ConfigEntry[SkodaCoordinator]


def dig(data: Any, *path: str) -> Any:
    """Follow a path through nested dicts, None if it ends early."""
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def find_unknown_fields(data: Any, known: Any = KNOWN_FIELDS, path: str = "") -> set[str]:
    """Return the paths of fields that this integration does not know."""
    if isinstance(known, list) and isinstance(data, list):
        return {
            field
            for item in data
            for field in find_unknown_fields(item, known[0], f"{path}[]")
        }
    if not isinstance(known, dict) or not isinstance(data, dict):
        return set()
    found: set[str] = set()
    for key, value in data.items():
        full = f"{path}.{key}" if path else key
        if key not in known:
            found.add(full)
        else:
            found |= find_unknown_fields(value, known[key], full)
    return found


class SkodaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Reads the vehicle and sends commands. ``data`` is the vehicle object."""

    config_entry: SkodaConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SkodaConfigEntry, api: SkodaApi, vin: str
    ) -> None:
        """Initialize the coordinator."""
        options = entry.options
        self.api = api
        self.vin = vin
        self._idle = timedelta(
            minutes=options.get(CONF_IDLE_INTERVAL, DEFAULT_IDLE_INTERVAL)
        )
        self._active = timedelta(
            minutes=options.get(CONF_ACTIVE_INTERVAL, DEFAULT_ACTIVE_INTERVAL)
        )
        self._reserve = int(options.get(CONF_RESERVE, DEFAULT_RESERVE))
        self.raw: dict[str, Any] = {}
        self.errors: list[dict[str, Any]] = []
        self.unknown_fields: list[str] = []
        self.last_success: datetime | None = None
        self._section_seen: dict[str, datetime] = {}
        self._profiles_read_at: datetime | None = None
        self._cancel_refresh: CALLBACK_TYPE | None = None
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=self._idle,
        )

    # -- reading ---------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        """Read the whole vehicle with a single request."""
        try:
            raw = await self.api.async_get()
        except SkodaAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SkodaRateLimitError as err:
            self._wait_for_quota(err.retry_after)
            if self.data:
                # Nothing is broken, the quota is just used up: keep the values.
                _LOGGER.debug("Quota used up, next update in %s", self.update_interval)
                return self.data
            raise UpdateFailed(str(err)) from err
        except SkodaApiError as err:
            self.update_interval = self._idle
            raise UpdateFailed(str(err)) from err

        now = dt_util.utcnow()
        self.raw = raw
        self.errors = [e for e in raw.get("errors") or [] if isinstance(e, dict)]
        self.last_success = now
        self._report_unknown_fields(raw)
        vehicle = self._keep_unavailable_sections(raw["vehicle"], now)
        self._profiles_read_at = now
        self.update_interval = self._next_interval(vehicle, now)
        return vehicle

    def _report_unknown_fields(self, raw: dict[str, Any]) -> None:
        """Note fields that Škoda added since this version was written."""
        unknown = sorted(find_unknown_fields(raw))
        if unknown and unknown != self.unknown_fields:
            _LOGGER.info("The Škoda API sends new fields: %s", ", ".join(unknown))
        self.unknown_fields = unknown

    def _keep_unavailable_sections(
        self, vehicle: dict[str, Any], now: datetime
    ) -> dict[str, Any]:
        """Keep a part for a while when the API calls it temporarily unavailable."""
        result = dict(vehicle)
        for section in set(ERROR_SECTIONS.values()):
            if vehicle.get(section) is not None:
                self._section_seen[section] = now
        for error in self.errors:
            prefix, _, kind = str(error.get("type")).rpartition("_")
            section = ERROR_SECTIONS.get(prefix)
            if kind != "UNAVAILABLE" or section is None:
                continue
            seen = self._section_seen.get(section)
            old = (self.data or {}).get(section)
            if (
                result.get(section) is None
                and old is not None
                and seen is not None
                and (now - seen).total_seconds() < KEEP_SECTION_SECONDS
            ):
                result[section] = old
        return result

    def _next_interval(self, vehicle: dict[str, Any], now: datetime) -> timedelta:
        """Choose the next interval so that the reserve for commands is kept."""
        active = (
            dig(vehicle, "charging", "status", "state") == "CHARGING"
            or dig(vehicle, "airConditioning", "state") in _ACTIVE_CLIMATE
        )
        interval = self._active if active else self._idle
        quota = self.api.quota
        if quota.remaining is None or quota.reset_at is None:
            return interval
        until_reset = quota.reset_at - now
        if until_reset <= timedelta(0):
            return interval
        usable = quota.remaining - self._reserve
        if usable <= 0:
            return max(interval, until_reset + timedelta(seconds=5))
        return max(interval, until_reset / usable)

    def _wait_for_quota(self, retry_after: int | None) -> None:
        """Pause until the quota is available again."""
        seconds = retry_after
        if seconds is None and self.api.quota.reset_at:
            seconds = int((self.api.quota.reset_at - dt_util.utcnow()).total_seconds())
        self.update_interval = timedelta(seconds=min(max(seconds or 900, 60), 3600) + 5)

    # -- commands --------------------------------------------------------------

    def supports(self, *operations: str) -> bool:
        """Tell whether the vehicle offers all these operations."""
        listed = (self.data or {}).get("operations")
        if listed is None:
            return False
        return set(operations) <= {dig(item, "name") for item in listed}

    def parameters(self, operation: str) -> set[str] | None:
        """Return the optional request fields the vehicle supports, None if unknown."""
        for item in (self.data or {}).get("operations") or []:
            if dig(item, "name") == operation:
                parameters = item.get("vehicleDependentParameters")
                if parameters is None:
                    return None
                return {dig(parameter, "name") for parameter in parameters}
        return None

    async def async_command(self, command: Awaitable[None]) -> None:
        """Send a command and read the vehicle again a little later."""
        try:
            await command
        except SkodaApiError as err:
            if isinstance(err, SkodaAuthError):
                self.config_entry.async_start_reauth(self.hass)
            raise self._command_error(err) from err
        self._refresh_later()

    @staticmethod
    def _command_error(err: SkodaApiError) -> HomeAssistantError:
        """Explain a rejected command in the user's language."""
        key = {
            "operation-not-supported": "not_supported",
            "operation-disabled": "disabled",
            "operation-not-authorized": "not_authorized",
            "vehicle-not-accepting-requests": "vehicle_busy",
        }.get(err.problem or "")
        if isinstance(err, SkodaRateLimitError):
            key = "rate_limit"
        elif isinstance(err, SkodaAuthError):
            key = "auth"
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key or "command_failed",
            translation_placeholders={"error": err.detail or str(err)},
        )

    async def async_change_profile(
        self, profile_id: int, change: Callable[[dict[str, Any]], None]
    ) -> None:
        """Change one setting of a charging profile.

        The API only takes complete profiles. So that a change made in the app in
        the meantime is not overwritten, the profile is read again if it is old.
        """
        now = dt_util.utcnow()
        profiles = dig(self.data, "chargingProfiles", "profiles")
        if (
            self._profiles_read_at is None
            or now - self._profiles_read_at > _PROFILE_MAX_AGE
        ):
            try:
                fresh = await self.api.async_get("chargingProfiles")
            except SkodaApiError as err:
                raise self._command_error(err) from err
            profiles = dig(fresh, "vehicle", "chargingProfiles", "profiles")
            if profiles is not None:
                self.data["chargingProfiles"] = fresh["vehicle"]["chargingProfiles"]
                self._profiles_read_at = now
        for index, current in enumerate(profiles or []):
            if current.get("id") == profile_id:
                profile = deepcopy(current)
                change(profile)
                await self.async_command(self.api.async_update_profile(profile))
                # Several changes in a row have to build on each other.
                profiles[index] = profile
                self.async_update_listeners()
                return
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="profile_missing"
        )

    @callback
    def _refresh_later(self) -> None:
        """Schedule one update, however many commands were sent."""
        self.async_cancel_refresh()
        if self.api.quota.remaining == 0:
            return

        async def _refresh(_now: datetime) -> None:
            self._cancel_refresh = None
            await self.async_refresh()

        self._cancel_refresh = async_call_later(
            self.hass, _REFRESH_AFTER_COMMAND, _refresh
        )

    @callback
    def async_cancel_refresh(self) -> None:
        """Drop the update planned after a command."""
        if self._cancel_refresh:
            self._cancel_refresh()
            self._cancel_refresh = None
