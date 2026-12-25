from datetime import timedelta
import json
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.skoda_plus.const import BASE_URL, DOMAIN

from .conftest import HEADERS, VIN

URL = f"{BASE_URL}/api/v1/vehicles/{VIN}"
DATA = {"vin": VIN, "api_key": "secret-key"}


async def setup(hass, mock, vehicle, headers=HEADERS, status=200):
    mock.get(URL, json=vehicle, headers=headers, status=status)
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, unique_id=VIN)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def eid(hass, key, platform):
    result = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{VIN}_{key}")
    assert result, key
    return result


def state(hass, key, platform="sensor"):
    return hass.states.get(eid(hass, key, platform)).state


async def call(hass, domain, service, key, platform=None, **data):
    await hass.services.async_call(domain, service, {"entity_id": eid(hass, key, platform or domain), **data}, blocking=True)


async def test_values(hass, aioclient_mock, vehicle):
    entry = await setup(hass, aioclient_mock, vehicle)
    assert entry.state is ConfigEntryState.LOADED
    assert aioclient_mock.call_count == 1
    for key, value in {"battery": "59", "mileage": "19846", "electric_range": "248.0", "charging_state": "ready_for_charging", "charge_type": "ac", "total_range": "248",
                       "car_type": "electric", "current_profile": "Zuhause", "next_charging_time": "22:00", "climate_target": "21.5", "climate_state": "off", "parking_address": "Teststr. 1",
                       "quota_remaining": "15", "quota_limit": "20", "api_errors": "1", "operations": "8", "unknown_fields": "1", "status_captured": "2026-12-21T17:35:00+00:00", "fully_charged_at": "unknown"}.items():
        assert state(hass, key) == value, key
    for key, value in {"lock": "off", "bonnet": "on", "trunk": "off", "charging_cable": "on", "charging_cable_lock": "off", "moving": "off", "window_heating_rear": "on", "saved_location": "on", "battery_care": "on"}.items():
        assert state(hass, key, "binary_sensor") == value, key
    reg = er.async_get(hass)
    assert not reg.async_get_entity_id("binary_sensor", DOMAIN, f"{VIN}_sunroof")
    assert not reg.async_get_entity_id("sensor", DOMAIN, f"{VIN}_charge_limit")
    assert not reg.async_get_entity_id("sensor", DOMAIN, f"{VIN}_auxiliary_heating_state")
    assert hass.states.get(eid(hass, "unknown_fields", "sensor")).attributes["fields"] == ["vehicle.chargingProfiles.profiles[].newThing"]
    assert state(hass, "profile_1_time_1_start", "time") == "22:00:00"
    assert state(hass, "profile_1_minimum", "number") == "20"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_every_entity_is_named(hass, aioclient_mock, vehicle):
    entry = await setup(hass, aioclient_mock, vehicle)
    tr = json.loads(Path("custom_components/skoda_plus/translations/de.json").read_text())
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert len(entries) > 70
    for e in entries:
        assert e.translation_key in tr["entity"][e.domain], e.entity_id
    from custom_components.skoda_plus import binary_sensor, number, select, sensor, switch
    for d in sensor.SENSORS + sensor.API_SENSORS:
        assert d.key in tr["entity"]["sensor"], d.key
        if d.options:
            assert set(d.options) == set(tr["entity"]["sensor"][d.key]["state"]), d.key
    for d in binary_sensor.BINARY_SENSORS:
        assert d.key in tr["entity"]["binary_sensor"]
    print(len(entries))


async def test_commands(hass, aioclient_mock, vehicle):
    await setup(hass, aioclient_mock, vehicle)
    for method, path in [("post", "/charging/start"), ("post", "/charging/stop"), ("put", "/charging/limit"), ("put", "/charging/current"), ("put", "/charging/mode"), ("post", "/air-conditioning/start"), ("post", "/air-conditioning/stop"), ("put", "/charging-profiles/1")]:
        getattr(aioclient_mock, method)(URL + path, status=202, headers=HEADERS)

    def last():
        m, url, body, _ = aioclient_mock.mock_calls[-1]
        return m, str(url)[len(URL):], body

    await call(hass, "switch", "turn_on", "charging")
    assert last() == ("POST", "/charging/start", None)
    assert state(hass, "charging", "switch") == "on"
    assert state(hass, "charging_state") == "ready_for_charging"
    await call(hass, "number", "set_value", "charge_limit_control", value=70)
    assert last() == ("PUT", "/charging/limit", {"targetStateOfChargeInPercent": 70})
    count = aioclient_mock.call_count
    with pytest.raises(ServiceValidationError):
        await call(hass, "number", "set_value", "charge_limit_control", value=75)
    assert aioclient_mock.call_count == count
    await call(hass, "select", "select_option", "charging_current_control", option="reduced")
    assert last() == ("PUT", "/charging/current", {"chargingCurrent": "REDUCED"})
    await call(hass, "select", "select_option", "charge_mode_control", option="preferred_charging_times")
    assert last() == ("PUT", "/charging/mode", {"chargeMode": "PREFERRED_CHARGING_TIMES"})
    # Off: only remembered. Then started with it.
    count = aioclient_mock.call_count
    await call(hass, "climate", "set_temperature", "climate", temperature=22)
    assert aioclient_mock.call_count == count
    await call(hass, "climate", "turn_on", "climate")
    assert last() == ("POST", "/air-conditioning/start", {"airConditioningWithoutExternalPower": True, "targetTemperature": {"value": 22, "unit": "CELSIUS"}})
    await call(hass, "climate", "turn_off", "climate")
    assert last()[1] == "/air-conditioning/stop"
    await call(hass, DOMAIN, "start_climate", "climate", "climate", temperature=20, without_external_power=False, heater_source="electric")
    assert last()[2] == {"airConditioningWithoutExternalPower": False, "targetTemperature": {"value": 20.0, "unit": "CELSIUS"}, "heaterSource": "ELECTRIC"}
    # Profiles are written whole, several changes build on each other.
    await call(hass, "time", "set_value", "profile_1_time_1_start", time="23:30:00")
    await call(hass, "switch", "turn_on", "profile_1_time_1_enabled")
    await call(hass, "number", "set_value", "profile_1_minimum", value=30)
    method, path, body = last()
    assert (method, path) == ("PUT", "/charging-profiles/1")
    expected = {k: v for k, v in vehicle["vehicle"]["chargingProfiles"]["profiles"][0].items() if k != "newThing"}
    expected = json.loads(json.dumps(expected))
    expected["preferredChargingTimes"][0].update(startTime="23:30", enabled=True)
    expected["settings"]["minBatteryStateOfCharge"]["minimumBatteryStateOfChargeInPercent"] = 30
    assert body == expected
    # One update after all these commands.
    count = aioclient_mock.call_count
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=50))
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == count + 1


async def test_old_profile_is_read_again(hass, aioclient_mock, vehicle, freezer):
    await setup(hass, aioclient_mock, vehicle)
    aioclient_mock.put(URL + "/charging-profiles/1", status=202, headers=HEADERS)
    changed = json.loads(json.dumps(vehicle))
    changed["vehicle"]["chargingProfiles"]["profiles"][0]["settings"]["targetStateOfChargeInPercent"] = 90
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, json=changed, headers=HEADERS)
    aioclient_mock.put(URL + "/charging-profiles/1", status=202, headers=HEADERS)
    freezer.tick(300)
    await call(hass, "number", "set_value", "profile_1_minimum", value=10)
    assert aioclient_mock.call_count == 2
    assert aioclient_mock.mock_calls[-1][2]["settings"]["targetStateOfChargeInPercent"] == 90


@pytest.mark.parametrize(("status", "problem", "key"), [(422, "operation-not-supported", "not_supported"), (429, "rate-limit-exceeded", "rate_limit"), (429, "vehicle-not-accepting-requests", "vehicle_busy"), (403, "operation-not-authorized", "not_authorized"), (500, "about:blank", "command_failed")])
async def test_rejected(hass, aioclient_mock, vehicle, status, problem, key):
    await setup(hass, aioclient_mock, vehicle)
    aioclient_mock.post(URL + "/charging/start", status=status, json={"type": f"https://x/{problem}"})
    with pytest.raises(HomeAssistantError) as err:
        await call(hass, "switch", "turn_on", "charging")
    assert err.value.translation_key == key
    assert state(hass, "charging", "switch") == "off"
    assert aioclient_mock.call_count == 2


async def test_quota(hass, aioclient_mock, vehicle, freezer):
    entry = await setup(hass, aioclient_mock, vehicle)
    c = entry.runtime_data
    assert c.update_interval == timedelta(minutes=15)

    def answer(**kw):
        aioclient_mock.clear_requests()
        aioclient_mock.get(URL, **kw)

    answer(json=vehicle, headers={**HEADERS, "RateLimit-Remaining": "4", "RateLimit-Reset": "2000"})
    await c.async_refresh()
    assert timedelta(seconds=2000) < c.update_interval < timedelta(seconds=2010)
    answer(status=429, headers={"Retry-After": "1200", "RateLimit-Remaining": "0"}, json={"type": "https://x/rate-limit-exceeded"})
    await c.async_refresh()
    assert c.last_update_success and state(hass, "battery") == "59"
    assert c.update_interval == timedelta(seconds=1205)
    vehicle["vehicle"]["charging"]["status"]["state"] = "CHARGING"
    answer(json=vehicle, headers=HEADERS)
    await c.async_refresh()
    await hass.async_block_till_done()
    assert c.update_interval == timedelta(minutes=10)
    assert state(hass, "fully_charged_at") == "2026-12-21T17:35:00+00:00"


async def test_temporary_gap_and_new_values(hass, aioclient_mock, vehicle, freezer):
    entry = await setup(hass, aioclient_mock, vehicle)
    c = entry.runtime_data
    del vehicle["vehicle"]["charging"]
    vehicle["errors"] = [{"type": "CHARGING_UNAVAILABLE"}]
    vehicle["vehicle"]["airConditioning"]["state"] = "BRAND_NEW"
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, json=vehicle, headers=HEADERS)
    await c.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "battery") == "59"
    assert state(hass, "climate_state") == "unknown"
    freezer.tick(4000)
    await c.async_refresh()
    await hass.async_block_till_done()
    assert state(hass, "battery") == "unknown"


async def test_expired_key(hass, aioclient_mock, vehicle):
    entry = await setup(hass, aioclient_mock, {"type": "https://x/api-key-expired"}, status=401)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flow = hass.config_entries.flow.async_progress()[0]
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, json=vehicle, headers=HEADERS)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"api_key": "new"})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data["api_key"] == "new" and entry.state is ConfigEntryState.LOADED


async def test_setup_dialog_and_options(hass, aioclient_mock, vehicle):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"vin": "short", "api_key": "x"})
    assert result["errors"] == {"vin": "invalid_vin"}
    aioclient_mock.get(URL, status=401, json={})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DATA)
    assert result["errors"] == {"base": "invalid_auth"}
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, json=vehicle, headers=HEADERS)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], DATA)
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Škoda Elroq Plus"
    await hass.async_block_till_done()
    entry = result["result"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {"idle_interval": 30, "active_interval": 12, "reserve": 5})
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(minutes=30)


async def test_diagnostics_hide_personal_data(hass, hass_client, aioclient_mock, vehicle):
    entry = await setup(hass, aioclient_mock, vehicle)
    text = json.dumps(await get_diagnostics_for_config_entry(hass, hass_client, entry))
    for secret in (VIN, "secret-key", "XX-YY 1", "Teststr", "50.1"):
        assert secret not in text
    assert "startCharging" in text


def test_known_fields_match_public_library():
    """The field list is complete compared with Škoda's published data model."""
    lib = pytest.importorskip("skoda_public_api.models.vehicle")
    import typing
    from pydantic import BaseModel
    from custom_components.skoda_plus.const import KNOWN_FIELDS

    def paths(model, prefix=""):
        out = set()
        for name, field in model.model_fields.items():
            path = f"{prefix}{field.alias or name}"
            out.add(path)
            stack = [field.annotation]
            while stack:
                t = stack.pop()
                if isinstance(t, type) and issubclass(t, BaseModel):
                    out |= paths(t, path + ".")
                stack += typing.get_args(t)
        return out

    def known(tree, prefix=""):
        out = set()
        if isinstance(tree, list):
            return known(tree[0], prefix)
        for key, sub in (tree or {}).items():
            out |= {prefix + key} | known(sub, f"{prefix}{key}.")
        return out

    assert paths(lib.VehicleResponse) == known(KNOWN_FIELDS)


async def test_departure_timer(hass, aioclient_mock, vehicle):
    await setup(hass, aioclient_mock, vehicle)
    aioclient_mock.put(URL + "/charging-profiles/1", status=202, headers=HEADERS)

    def timer():
        return aioclient_mock.mock_calls[-1][2]["timers"][0]

    name = "profile_1_timer_1_enabled"
    await call(hass, DOMAIN, "set_departure_timer", name, "switch", time="08:30", one_off_day="saturday")
    assert timer() == {"id": 1, "enabled": True, "time": "08:30", "type": "ONE_OFF", "oneOffDay": "SATURDAY"}
    await call(hass, DOMAIN, "set_departure_timer", name, "switch", days=["friday", "monday"], enabled=False)
    assert timer() == {"id": 1, "enabled": False, "time": "08:30", "type": "RECURRING", "recurringOn": ["MONDAY", "FRIDAY"]}
    with pytest.raises(ServiceValidationError):
        await call(hass, DOMAIN, "set_departure_timer", "profile_1_time_1_enabled", "switch", time="08:00")
