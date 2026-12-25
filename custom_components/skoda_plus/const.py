"""Constants for the Škoda Plus integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "skoda_plus"

CONF_VIN: Final = "vin"
CONF_IDLE_INTERVAL: Final = "idle_interval"
CONF_ACTIVE_INTERVAL: Final = "active_interval"
CONF_RESERVE: Final = "reserve"

DEFAULT_IDLE_INTERVAL: Final = 15
DEFAULT_ACTIVE_INTERVAL: Final = 10
DEFAULT_RESERVE: Final = 4

BASE_URL: Final = "https://public.api.connect.skoda-auto.cz"
KEY_PORTAL_URL: Final = "https://go.skoda.eu/api-keys"

# "<PREFIX>_UNAVAILABLE" in the response's errors -> affected part of the vehicle.
# Such an error is temporary, "_UNSUPPORTED" and "_DISABLED" are not.
ERROR_SECTIONS: Final[dict[str, str]] = {
    "VEHICLE_STATUS": "status",
    "ODOMETER": "odometer",
    "PARKING_POSITION": "parkingPosition",
    "CHARGING": "charging",
    "CHARGING_PROFILES": "chargingProfiles",
    "AIR_CONDITIONING": "airConditioning",
    "ACTIVE_VENTILATION": "activeVentilation",
    "AUXILIARY_HEATING": "auxiliaryHeating",
    "FUEL_STATUS": "fuelStatus",
    "DRIVING_RANGE": "fuelStatus",
    "OPERATIONS": "operations",
    "RENDER": "renderUrl",
}

# How long the last known part is kept while the API reports it as unavailable.
KEEP_SECTION_SECONDS: Final = 3600

WEEKDAYS: Final = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)

# A profile is always written as a whole. These are the fields the API accepts.
PROFILE_SCHEMA: Final[dict] = {
    "id": None,
    "name": None,
    "settings": {
        "maxChargingCurrent": None,
        "minBatteryStateOfCharge": {
            "enabled": None,
            "minimumBatteryStateOfChargeInPercent": None,
        },
        "targetStateOfChargeInPercent": None,
        "autoUnlockPlugWhenCharged": None,
    },
    "preferredChargingTimes": [
        {"id": None, "enabled": None, "startTime": None, "endTime": None}
    ],
    "timers": [
        {
            "id": None,
            "enabled": None,
            "time": None,
            "type": None,
            "oneOffDay": None,
            "recurringOn": None,
        }
    ],
}

_TEMPERATURE: Final = {"value": None, "unit": None}
_ENGINE: Final = {
    "engineType": None,
    "currentSoCInPercent": None,
    "currentFuelLevelInPercent": None,
    "remainingRangeInKm": None,
}

# Every field this integration knows. Anything else the API sends is reported by
# the "unknown API fields" sensor, so that new data does not go unnoticed.
KNOWN_FIELDS: Final[dict] = {
    "vehicle": {
        "name": None,
        "vin": None,
        "licensePlate": None,
        "renderUrl": None,
        "odometer": {"mileageInKm": None, "carCapturedTimestamp": None},
        "status": {
            "overall": {
                "doorsLocked": None,
                "locked": None,
                "doors": None,
                "windows": None,
                "lights": None,
                "reliableLockStatus": None,
            },
            "detail": {"sunroof": None, "trunk": None, "bonnet": None},
            "carCapturedTimestamp": None,
        },
        "parkingPosition": {
            "state": None,
            "gpsCoordinates": {"latitude": None, "longitude": None},
            "formattedAddress": None,
        },
        "auxiliaryHeating": {
            "state": None,
            "startMode": None,
            "durationInSeconds": None,
            "targetTemperature": _TEMPERATURE,
            "estimatedReachOfTargetTemperatureAt": None,
            "carCapturedTimestamp": None,
        },
        "activeVentilation": {
            "state": None,
            "durationInSeconds": None,
            "carCapturedTimestamp": None,
        },
        "airConditioning": {
            "state": None,
            "targetTemperature": _TEMPERATURE,
            "estimatedReachOfTargetTemperatureAt": None,
            "airConditioningWithoutExternalPower": None,
            "airConditioningAtUnlock": None,
            "windowHeating": {"enabled": None, "front": None, "rear": None},
            "carCapturedTimestamp": None,
        },
        "fuelStatus": {
            "carType": None,
            "adBlueRange": None,
            "totalRangeInKm": None,
            "primaryEngineRange": _ENGINE,
            "secondaryEngineRange": _ENGINE,
            "carCapturedTimestamp": None,
        },
        "charging": {
            "isVehicleInSavedLocation": None,
            "status": {
                "chargingRateInKilometersPerHour": None,
                "chargePowerInKw": None,
                "remainingTimeToFullyChargedInMinutes": None,
                "fullyChargedAt": None,
                "state": None,
                "chargingErrorReason": None,
                "chargeType": None,
                "plugConnectionState": None,
                "plugLockState": None,
                "battery": {
                    "remainingCruisingRangeInMeters": None,
                    "stateOfChargeInPercent": None,
                },
            },
            "settings": {
                "targetStateOfChargeInPercent": None,
                "batteryCareModeTargetValueInPercent": None,
                "preferredChargeMode": None,
                "availableChargeModes": None,
                "chargingCareMode": None,
                "autoUnlockPlugWhenCharged": None,
                "maxChargeCurrentAc": None,
                "maxChargeCurrentAcAmpere": None,
            },
            "carCapturedTimestamp": None,
        },
        "chargingProfiles": {
            "profiles": [PROFILE_SCHEMA],
            "currentVehiclePositionProfile": {
                "id": None,
                "name": None,
                "targetStateOfChargeInPercent": None,
                "nextChargingTime": None,
            },
            "carCapturedTimestamp": None,
        },
        "operations": [
            {
                "name": None,
                "vehicleDependentParameters": [{"name": None}],
                "requiresSpin": None,
            }
        ],
    },
    "errors": [{"type": None, "description": None}],
}
