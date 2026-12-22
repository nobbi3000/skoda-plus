import copy
import pytest

VIN = "TMBTEST0000000001"
HEADERS = {"RateLimit-Limit": "20", "RateLimit-Remaining": "15", "RateLimit-Reset": "3000", "X-API-Key-Expires-At": "2027-06-01T00:00:00Z"}
VEHICLE = {
    "vehicle": {
        "name": "Elroq", "vin": VIN, "licensePlate": "XX-YY 1", "renderUrl": "https://example.com/car.png",
        "odometer": {"mileageInKm": 19846, "carCapturedTimestamp": "2026-12-21T17:35:00Z"},
        "status": {"overall": {"doorsLocked": "YES", "locked": "YES", "doors": "CLOSED", "windows": "CLOSED", "lights": "OFF", "reliableLockStatus": "LOCKED"},
                   "detail": {"sunroof": "UNSUPPORTED", "trunk": "CLOSED", "bonnet": "OPEN"}, "carCapturedTimestamp": "2026-12-21T17:35:00.123Z"},
        "parkingPosition": {"state": "PARKED", "gpsCoordinates": {"latitude": 50.1, "longitude": 6.1}, "formattedAddress": "Teststr. 1"},
        "airConditioning": {"state": "OFF", "targetTemperature": {"value": 21.5, "unit": "CELSIUS"}, "airConditioningWithoutExternalPower": True, "airConditioningAtUnlock": False,
                            "windowHeating": {"enabled": True, "front": "OFF", "rear": "ON"}, "carCapturedTimestamp": "2026-12-21T17:35:00Z"},
        "fuelStatus": {"carType": "electric", "totalRangeInKm": 248, "primaryEngineRange": {"engineType": "electric", "currentSoCInPercent": 59, "remainingRangeInKm": 248}},
        "charging": {"isVehicleInSavedLocation": True,
                     "status": {"chargePowerInKw": 0.0, "chargingRateInKilometersPerHour": 0, "remainingTimeToFullyChargedInMinutes": 0, "fullyChargedAt": "2026-12-21T17:35:00Z", "state": "READY_FOR_CHARGING", "chargeType": "AC",
                                "plugConnectionState": "CONNECTED", "plugLockState": "LOCKED", "battery": {"remainingCruisingRangeInMeters": 248000, "stateOfChargeInPercent": 59}},
                     "settings": {"targetStateOfChargeInPercent": 80, "batteryCareModeTargetValueInPercent": 80, "preferredChargeMode": "MANUAL", "availableChargeModes": ["MANUAL", "PREFERRED_CHARGING_TIMES"],
                                  "chargingCareMode": "ACTIVATED", "autoUnlockPlugWhenCharged": "OFF", "maxChargeCurrentAc": "MAXIMUM"}, "carCapturedTimestamp": "2026-12-21T17:35:00Z"},
        "chargingProfiles": {"profiles": [{"id": 1, "name": "Zuhause", "newThing": 5,
                               "settings": {"maxChargingCurrent": "MAXIMUM", "minBatteryStateOfCharge": {"enabled": True, "minimumBatteryStateOfChargeInPercent": 20}, "targetStateOfChargeInPercent": 80, "autoUnlockPlugWhenCharged": "OFF"},
                               "preferredChargingTimes": [{"id": 1, "enabled": False, "startTime": "22:00", "endTime": "06:00"}],
                               "timers": [{"id": 1, "enabled": False, "time": "07:00", "type": "RECURRING", "recurringOn": ["MONDAY"]}]}],
                             "currentVehiclePositionProfile": {"id": 1, "name": "Zuhause", "targetStateOfChargeInPercent": 80, "nextChargingTime": "22:00"}, "carCapturedTimestamp": "2026-12-21T17:35:00Z"},
        "operations": [{"name": n, "vehicleDependentParameters": p, "requiresSpin": False} for n, p in [
            ("startCharging", []), ("stopCharging", []), ("setChargingLimit", []), ("setChargeMode", []), ("setChargingCurrent", [{"name": "chargingCurrent"}]),
            ("updateChargingProfile", []), ("startAirConditioning", []), ("stopAirConditioning", [])]],
    },
    "errors": [{"type": "AUXILIARY_HEATING_UNSUPPORTED", "description": "x"}],
}


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    pass


@pytest.fixture
def vehicle():
    return copy.deepcopy(VEHICLE)


@pytest.fixture(name="mock_bluetooth_adapters")
def _no_bluetooth():
    """The test package expects another Bluetooth library; not needed here."""
