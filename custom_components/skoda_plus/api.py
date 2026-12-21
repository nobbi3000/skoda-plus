"""Small client for the MyŠkoda Public API.

It works on the plain JSON on purpose: a value or field that Škoda adds later
must never make a whole update fail.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging
import re
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout

from .const import BASE_URL, PROFILE_SCHEMA

_LOGGER = logging.getLogger(__name__)
_TIMEOUT = ClientTimeout(total=60)
_LEADING_NUMBER = re.compile(r"\s*(\d+)")


class SkodaApiError(Exception):
    """The request failed."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        problem: str | None = None,
        detail: str | None = None,
        retry_after: int | None = None,
    ) -> None:
        """Keep what the API said about the failure."""
        super().__init__(message)
        self.status = status
        self.problem = problem
        self.detail = detail
        self.retry_after = retry_after


class SkodaAuthError(SkodaApiError):
    """The API key is wrong, expired or not valid for this vehicle."""


class SkodaRateLimitError(SkodaApiError):
    """The hourly quota of the vehicle is used up."""


class SkodaConnectionError(SkodaApiError):
    """The API did not answer."""


@dataclass(slots=True)
class Quota:
    """Request quota, shared by everything that uses this vehicle."""

    limit: int | None = None
    remaining: int | None = None
    reset_at: datetime | None = None


def _number(value: str | None) -> int | None:
    """Read the leading number of a header."""
    match = _LEADING_NUMBER.match(value or "")
    return int(match.group(1)) if match else None


def filter_profile(value: Any, schema: Any = PROFILE_SCHEMA) -> Any:
    """Reduce a charging profile to the fields that the API accepts."""
    if isinstance(schema, dict) and isinstance(value, dict):
        return {
            key: filter_profile(value[key], sub)
            for key, sub in schema.items()
            if value.get(key) is not None
        }
    if isinstance(schema, list) and isinstance(value, list):
        return [filter_profile(item, schema[0]) for item in value]
    return value


class SkodaApi:
    """Access to one vehicle."""

    def __init__(self, session: ClientSession, api_key: str, vin: str) -> None:
        """Initialize the client."""
        self._session = session
        self._api_key = api_key
        self._url = f"{BASE_URL}/api/v1/vehicles/{vin}"
        self.quota = Quota()
        self.key_expires_at: str | None = None

    async def _request(
        self,
        method: str,
        path: str = "",
        *,
        params: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        """Send one request. It is never repeated, neither reads nor commands."""
        headers = {"X-API-Key": self._api_key, "Accept": "application/json"}
        try:
            async with self._session.request(
                method,
                self._url + path,
                headers=headers,
                params=params,
                json=json,
                timeout=_TIMEOUT,
            ) as response:
                self._read_headers(response)
                _LOGGER.debug(
                    "%s %s -> %s (quota %s/%s)",
                    method,
                    path or "/",
                    response.status,
                    self.quota.remaining,
                    self.quota.limit,
                )
                if response.status >= 400:
                    await self._raise(response)
                if method != "GET":
                    return None
                return await response.json(content_type=None)
        except TimeoutError as err:
            raise SkodaConnectionError("The Škoda API did not answer in time") from err
        except ClientError as err:
            raise SkodaConnectionError(
                f"The Škoda API could not be reached ({type(err).__name__})"
            ) from err
        except ValueError as err:
            raise SkodaApiError("The Škoda API sent an unreadable answer") from err

    def _read_headers(self, response: ClientResponse) -> None:
        """Remember quota and key expiry."""
        headers = response.headers
        if (limit := _number(headers.get("RateLimit-Limit"))) is not None:
            self.quota.limit = limit
        if (remaining := _number(headers.get("RateLimit-Remaining"))) is not None:
            self.quota.remaining = remaining
        if (reset := _number(headers.get("RateLimit-Reset"))) is not None:
            self.quota.reset_at = datetime.now(UTC) + timedelta(seconds=reset)
        if expires := headers.get("X-API-Key-Expires-At"):
            self.key_expires_at = expires

    async def _raise(self, response: ClientResponse) -> None:
        """Turn an error response into an exception."""
        problem = detail = None
        try:
            body = await response.json(content_type=None)
        except (ClientError, ValueError):
            body = None
        if isinstance(body, dict):
            problem = str(body.get("type") or "").rsplit("/", 1)[-1] or None
            detail = body.get("detail") or body.get("title")
        status = response.status
        error: type[SkodaApiError] = SkodaApiError
        if status == 401 or (status == 403 and problem == "api-key-not-authorized"):
            error = SkodaAuthError
        elif status == 429 and problem != "vehicle-not-accepting-requests":
            error = SkodaRateLimitError
        raise error(
            f"HTTP {status}: {problem or detail or "no details"}",
            status=status,
            problem=problem,
            detail=detail,
            retry_after=_number(response.headers.get("Retry-After")),
        )

    async def async_get(self, include: str | None = None) -> dict[str, Any]:
        """Read the vehicle, optionally only one part of it."""
        data = await self._request(
            "GET", params={"include": include} if include else None
        )
        if not isinstance(data, dict) or not isinstance(data.get("vehicle"), dict):
            raise SkodaApiError("The Škoda API sent no vehicle data")
        return data

    async def async_start_charging(self) -> None:
        """Start charging."""
        await self._request("POST", "/charging/start")

    async def async_stop_charging(self) -> None:
        """Stop charging."""
        await self._request("POST", "/charging/stop")

    async def async_set_charging_limit(self, percent: int) -> None:
        """Set the charge limit."""
        await self._request(
            "PUT", "/charging/limit", json={"targetStateOfChargeInPercent": percent}
        )

    async def async_set_charging_current(self, value: str | int) -> None:
        """Set the current as REDUCED/MAXIMUM or in ampere."""
        key = "maxChargingCurrentAmpere" if isinstance(value, int) else "chargingCurrent"
        await self._request("PUT", "/charging/current", json={key: value})

    async def async_set_charge_mode(self, mode: str) -> None:
        """Set the charge mode."""
        await self._request("PUT", "/charging/mode", json={"chargeMode": mode})

    async def async_update_profile(self, profile: dict[str, Any]) -> None:
        """Write a whole charging profile."""
        body = filter_profile(profile)
        body.setdefault("timers", [])
        await self._request("PUT", f"/charging-profiles/{profile['id']}", json=body)

    async def async_start_climate(
        self,
        temperature: float | None = None,
        *,
        without_external_power: bool = True,
        heater_source: str | None = None,
    ) -> None:
        """Start the air conditioning."""
        body: dict[str, Any] = {
            "airConditioningWithoutExternalPower": without_external_power
        }
        if temperature is not None:
            body["targetTemperature"] = {"value": temperature, "unit": "CELSIUS"}
        if heater_source:
            body["heaterSource"] = heater_source
        await self._request("POST", "/air-conditioning/start", json=body)

    async def async_stop_climate(self) -> None:
        """Stop the air conditioning."""
        await self._request("POST", "/air-conditioning/stop")

    async def async_start_ventilation(self) -> None:
        """Start the active ventilation."""
        await self._request("POST", "/active-ventilation/start")

    async def async_stop_ventilation(self) -> None:
        """Stop the active ventilation."""
        await self._request("POST", "/active-ventilation/stop")
