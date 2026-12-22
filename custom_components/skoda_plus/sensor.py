"""Sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfLength,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import SkodaConfigEntry, SkodaCoordinator, dig
from .entity import SkodaEntity, add_when_reported

PARALLEL_UPDATES = 0

_CLIMATE = ["off", "cooling", "heating", "heating_auxiliary", "ventilation", "completed"]
_ENGINES = ["electric", "gasoline", "diesel", "cng", "lpg", "hybrid"]

type Value = str | int | float | datetime | None


def as_datetime(value: Any) -> datetime | None:
    """Read a timestamp of the API."""
    parsed = dt_util.parse_datetime(value) if isinstance(value, str) else None
    if parsed is not None and parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.UTC)
    return parsed


def as_celsius(value: Any) -> float | None:
    """Read a temperature of the API."""
    number = dig(value, "value")
    if number is None:
        return None
    if dig(value, "unit") == "FAHRENHEIT":
        return round((number - 32) / 1.8, 1)
    return float(number)


def as_kilometers(value: Any) -> float | None:
    """Convert meters."""
    return None if value is None else round(value / 1000, 1)


@dataclass(frozen=True, kw_only=True)
class SkodaSensorDescription(SensorEntityDescription):
    """Where a sensor finds its value."""

    path: tuple[str, ...]
    convert: Callable[[Any], Value] | None = None
    # Only create the sensor once there is a value, for things not every car has.
    only_with_value: bool = False
    # Only create the sensor if the value cannot be changed by another entity.
    unless_supported: str | None = None
    # The value only means something while the vehicle is charging.
    only_while_charging: bool = False


def _enum(key: str, options: list[str], **kwargs: Any) -> SkodaSensorDescription:
    """Describe a sensor with fixed values."""
    return SkodaSensorDescription(
        key=key, device_class=SensorDeviceClass.ENUM, options=options, **kwargs
    )


def _time(key: str, *path: str, **kwargs: Any) -> SkodaSensorDescription:
    """Describe a timestamp."""
    return SkodaSensorDescription(
        key=key,
        device_class=SensorDeviceClass.TIMESTAMP,
        path=path,
        convert=as_datetime,
        **kwargs,
    )


def _captured(section: str, key: str) -> SkodaSensorDescription:
    """Describe the time at which the car measured a part of the data."""
    return _time(
        f"{key}_captured",
        section,
        "carCapturedTimestamp",
        entity_category=EntityCategory.DIAGNOSTIC,
        only_with_value=True,
    )


_KM: dict[str, Any] = {
    "device_class": SensorDeviceClass.DISTANCE,
    "native_unit_of_measurement": UnitOfLength.KILOMETERS,
    "state_class": SensorStateClass.MEASUREMENT,
}
_PERCENT: dict[str, Any] = {
    "native_unit_of_measurement": PERCENTAGE,
    "state_class": SensorStateClass.MEASUREMENT,
}

SENSORS: tuple[SkodaSensorDescription, ...] = (
    SkodaSensorDescription(
        key="mileage",
        path=("odometer", "mileageInKm"),
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    # Battery and charging
    SkodaSensorDescription(
        key="battery",
        path=("charging", "status", "battery", "stateOfChargeInPercent"),
        device_class=SensorDeviceClass.BATTERY,
        **_PERCENT,
    ),
    SkodaSensorDescription(
        key="electric_range",
        path=("charging", "status", "battery", "remainingCruisingRangeInMeters"),
        convert=as_kilometers,
        suggested_display_precision=0,
        **_KM,
    ),
    _enum(
        "charging_state",
        [
            "connect_cable",
            "ready_for_charging",
            "charging",
            "conserving",
            "discharging",
            "charging_interrupted",
            "charging_error",
        ],
        path=("charging", "status", "state"),
    ),
    _enum(
        "charging_error_reason",
        [
            "off",
            "charging_to_departure_time_finished",
            "immediately_charging_finished",
            "optimised_charging_finished",
            "charging_to_departure_time_active",
            "immediately_charging_active",
            "optimised_charging_active",
            "charging_to_departure_time_waiting",
            "optimised_charging_waiting",
            "no_grid_voltage",
            "error_lock",
            "error_charging_system",
            "initialization_charging_communication",
            "immediately_optimised_charging_active",
            "immediately_optimised_charging_finished",
            "emergency_charging",
            "charging_interrupt_by_user",
            "plug_releasable",
        ],
        path=("charging", "status", "chargingErrorReason"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    _enum("charge_type", ["ac", "dc", "off"], path=("charging", "status", "chargeType")),
    SkodaSensorDescription(
        key="charging_power",
        path=("charging", "status", "chargePowerInKw"),
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    SkodaSensorDescription(
        key="charging_rate",
        path=("charging", "status", "chargingRateInKilometersPerHour"),
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    SkodaSensorDescription(
        key="remaining_charging_time",
        path=("charging", "status", "remainingTimeToFullyChargedInMinutes"),
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    # When not charging, the API repeats the time of the measurement here.
    _time(
        "fully_charged_at",
        "charging",
        "status",
        "fullyChargedAt",
        only_while_charging=True,
    ),
    SkodaSensorDescription(
        key="battery_care_limit",
        path=("charging", "settings", "batteryCareModeTargetValueInPercent"),
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaSensorDescription(
        key="charge_limit",
        path=("charging", "settings", "targetStateOfChargeInPercent"),
        native_unit_of_measurement=PERCENTAGE,
        unless_supported="setChargingLimit",
    ),
    _enum(
        "charge_mode",
        [
            "manual",
            "timer",
            "timer_charging_with_climatisation",
            "preferred_charging_times",
            "only_own_current",
            "immediate_discharging",
            "home_storage_charging",
        ],
        path=("charging", "settings", "preferredChargeMode"),
        unless_supported="setChargeMode",
    ),
    _enum(
        "charging_current",
        ["reduced", "maximum"],
        path=("charging", "settings", "maxChargeCurrentAc"),
        unless_supported="setChargingCurrent",
    ),
    SkodaSensorDescription(
        key="charging_current_ampere",
        path=("charging", "settings", "maxChargeCurrentAcAmpere"),
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        only_with_value=True,
    ),
    # Charging profile at the current place
    SkodaSensorDescription(
        key="current_profile",
        path=("chargingProfiles", "currentVehiclePositionProfile", "name"),
    ),
    SkodaSensorDescription(
        key="current_profile_limit",
        path=(
            "chargingProfiles",
            "currentVehiclePositionProfile",
            "targetStateOfChargeInPercent",
        ),
        native_unit_of_measurement=PERCENTAGE,
    ),
    SkodaSensorDescription(
        key="next_charging_time",
        path=("chargingProfiles", "currentVehiclePositionProfile", "nextChargingTime"),
    ),
    # Climate
    _enum("climate_state", _CLIMATE, path=("airConditioning", "state")),
    SkodaSensorDescription(
        key="climate_target",
        path=("airConditioning", "targetTemperature"),
        convert=as_celsius,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
    _time(
        "climate_reached_at", "airConditioning", "estimatedReachOfTargetTemperatureAt"
    ),
    _enum(
        "auxiliary_heating_state",
        ["off", "heating", "ventilation", "preheating", "heating_auxiliary"],
        path=("auxiliaryHeating", "state"),
    ),
    _enum(
        "auxiliary_heating_mode",
        ["heating", "ventilation"],
        path=("auxiliaryHeating", "startMode"),
    ),
    SkodaSensorDescription(
        key="auxiliary_heating_duration",
        path=("auxiliaryHeating", "durationInSeconds"),
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
    ),
    SkodaSensorDescription(
        key="auxiliary_heating_target",
        path=("auxiliaryHeating", "targetTemperature"),
        convert=as_celsius,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
    _time(
        "auxiliary_heating_reached_at",
        "auxiliaryHeating",
        "estimatedReachOfTargetTemperatureAt",
    ),
    _enum(
        "ventilation_state",
        ["off", "ventilation", "preheating"],
        path=("activeVentilation", "state"),
    ),
    SkodaSensorDescription(
        key="ventilation_duration",
        path=("activeVentilation", "durationInSeconds"),
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
    ),
    # Range and fuel
    SkodaSensorDescription(
        key="total_range", path=("fuelStatus", "totalRangeInKm"), **_KM
    ),
    _enum(
        "car_type",
        _ENGINES,
        path=("fuelStatus", "carType"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SkodaSensorDescription(
        key="adblue_range",
        path=("fuelStatus", "adBlueRange"),
        only_with_value=True,
        **_KM,
    ),
    *(
        description
        for position in ("primary", "secondary")
        for description in (
            _enum(
                f"{position}_engine_type",
                _ENGINES,
                path=("fuelStatus", f"{position}EngineRange", "engineType"),
                entity_category=EntityCategory.DIAGNOSTIC,
                only_with_value=True,
            ),
            SkodaSensorDescription(
                key=f"{position}_engine_range",
                path=("fuelStatus", f"{position}EngineRange", "remainingRangeInKm"),
                only_with_value=True,
                entity_category=EntityCategory.DIAGNOSTIC,
                **_KM,
            ),
            SkodaSensorDescription(
                key=f"{position}_engine_battery",
                path=("fuelStatus", f"{position}EngineRange", "currentSoCInPercent"),
                only_with_value=True,
                entity_category=EntityCategory.DIAGNOSTIC,
                **_PERCENT,
            ),
            SkodaSensorDescription(
                key=f"{position}_engine_fuel",
                path=(
                    "fuelStatus",
                    f"{position}EngineRange",
                    "currentFuelLevelInPercent",
                ),
                only_with_value=True,
                **_PERCENT,
            ),
        )
    ),
    # Vehicle
    _enum(
        "doors_locked",
        ["yes", "no", "opened", "trunk_opened"],
        path=("status", "overall", "doorsLocked"),
    ),
    SkodaSensorDescription(
        key="parking_address", path=("parkingPosition", "formattedAddress")
    ),
    SkodaSensorDescription(
        key="license_plate",
        path=("licensePlate",),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    # Age of the data
    _captured("status", "status"),
    _captured("odometer", "odometer"),
    _captured("charging", "charging"),
    _captured("chargingProfiles", "charging_profiles"),
    _captured("airConditioning", "climate"),
    _captured("fuelStatus", "range"),
    _captured("auxiliaryHeating", "auxiliary_heating"),
    _captured("activeVentilation", "ventilation"),
)


@dataclass(frozen=True, kw_only=True)
class ApiSensorDescription(SensorEntityDescription):
    """A sensor about the access itself."""

    value_fn: Callable[[SkodaCoordinator], Value]
    attributes_fn: Callable[[SkodaCoordinator], dict[str, Any]] | None = None


API_SENSORS: tuple[ApiSensorDescription, ...] = (
    ApiSensorDescription(
        key="quota_remaining",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: c.api.quota.remaining,
    ),
    ApiSensorDescription(key="quota_limit", value_fn=lambda c: c.api.quota.limit),
    ApiSensorDescription(
        key="quota_reset",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda c: c.api.quota.reset_at,
    ),
    ApiSensorDescription(
        key="key_expires",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: as_datetime(c.api.key_expires_at),
    ),
    ApiSensorDescription(
        key="last_update",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda c: c.last_success,
    ),
    ApiSensorDescription(
        key="update_interval",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=lambda c: (
            round(c.update_interval.total_seconds() / 60, 1)
            if c.update_interval
            else None
        ),
    ),
    ApiSensorDescription(
        key="api_errors",
        value_fn=lambda c: len(c.errors),
        attributes_fn=lambda c: {
            "errors": [str(error.get("type")) for error in c.errors]
        },
    ),
    ApiSensorDescription(
        key="operations",
        value_fn=lambda c: len(c.data.get("operations") or []),
        attributes_fn=lambda c: {
            "operations": [
                str(dig(item, "name")) for item in c.data.get("operations") or []
            ]
        },
    ),
    ApiSensorDescription(
        key="unknown_fields",
        value_fn=lambda c: len(c.unknown_fields),
        attributes_fn=lambda c: {"fields": c.unknown_fields},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkodaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""

    def _create(coordinator: SkodaCoordinator) -> list[SensorEntity]:
        return [
            *(
                SkodaSensor(coordinator, description)
                for description in SENSORS
                if _is_reported(coordinator, description)
            ),
            *(ApiSensor(coordinator, description) for description in API_SENSORS),
        ]

    add_when_reported(entry, async_add_entities, _create)


def _is_reported(
    coordinator: SkodaCoordinator, description: SkodaSensorDescription
) -> bool:
    """Tell whether the vehicle has what the sensor shows."""
    data = coordinator.data
    if data.get(description.path[0]) is None:
        return False
    if description.unless_supported and (
        data.get("operations") is None
        or coordinator.supports(description.unless_supported)
    ):
        return False
    value = dig(data, *description.path)
    if value == "UNSUPPORTED":
        return False
    return value is not None or not description.only_with_value


class SkodaSensor(SkodaEntity, SensorEntity):
    """A value of the vehicle."""

    entity_description: SkodaSensorDescription

    def __init__(
        self, coordinator: SkodaCoordinator, description: SkodaSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def native_value(self) -> Value:
        """Return the value."""
        description = self.entity_description
        if (
            description.only_while_charging
            and self.get("charging", "status", "state") != "CHARGING"
        ):
            return None
        value = self.get(*description.path)
        if value is None:
            return None
        if description.options is not None:
            # "UNKNOWN" and values added later have no translation.
            value = str(value).lower()
            return value if value in description.options else None
        return description.convert(value) if description.convert else value


class ApiSensor(SkodaEntity, SensorEntity):
    """A value about the access itself."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    entity_description: ApiSensorDescription

    def __init__(
        self, coordinator: SkodaCoordinator, description: ApiSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def native_value(self) -> Value:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details."""
        attributes_fn = self.entity_description.attributes_fn
        return attributes_fn(self.coordinator) if attributes_fn else None
