"""Offline regression checks against the packaged Tuya Local integration."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from custom_components.tuya_local.binary_sensor import TuyaLocalBinarySensor
from custom_components.tuya_local.button import TuyaLocalButton
from custom_components.tuya_local.const import DOMAIN
from custom_components.tuya_local.fan import TuyaLocalFan
from custom_components.tuya_local.helpers.device_config import get_config
from custom_components.tuya_local.humidifier import TuyaLocalHumidifier
from custom_components.tuya_local.lock import TuyaLocalLock
from custom_components.tuya_local.select import TuyaLocalSelect
from custom_components.tuya_local.sensor import TuyaLocalSensor
from custom_components.tuya_local.switch import TuyaLocalSwitch
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

ROOT = Path(__file__).resolve().parents[1]
MR = "mrt60_humidifier"
KJ = "honeywell_kj820f_airpurifier"
# Documentation-only address and dummy key for mocked network calls.
TEST_HOST = "192.0.2.1"
TEST_LOCAL_KEY = "0" * 16
CLASSES = {
    "button": TuyaLocalButton,
    "humidifier": TuyaLocalHumidifier,
    "fan": TuyaLocalFan,
    "lock": TuyaLocalLock,
    "select": TuyaLocalSelect,
    "switch": TuyaLocalSwitch,
    "sensor": TuyaLocalSensor,
    "binary_sensor": TuyaLocalBinarySensor,
}


def sample(folder):
    raw = json.loads((ROOT / "devices" / folder / "baseline.json").read_bytes())
    return {k: v for k, v in raw.get("dps", raw).items() if k.isdecimal()}


def load(folder, profile):
    state = sample(folder)
    cfg = get_config(profile)
    assert cfg.matches(state, []) and cfg.match_quality(state) == 100
    device = MagicMock(has_returned_state=True, unique_id="sample")
    device.get_property.side_effect = state.get
    device.async_set_properties = AsyncMock(side_effect=state.update)
    entities = {e.config_id: CLASSES[e.entity](device, e) for e in cfg.all_entities()}
    assert len(entities) == len(list(cfg.all_entities()))
    device.async_set_properties.assert_not_awaited()
    return device, state, entities


async def send(device, action, expected):
    device.async_set_properties.reset_mock()
    await action
    device.async_set_properties.assert_awaited_once_with(expected)
    actual = device.async_set_properties.await_args.args[0]
    assert {k: type(v) for k, v in actual.items()} == {
        k: type(v) for k, v in expected.items()
    }


@pytest.mark.asyncio
async def test_mrt60():
    dev, state, entities = load("mr-t60", MR)
    humidifier = entities["humidifier_humidifier"]
    constant = entities["switch_constant_humidity"]
    assert "select_constant_humidity" not in entities
    assert "select_mist_level" not in entities
    assert humidifier.translation_key == "mist_level"
    assert (
        humidifier.min_humidity,
        humidifier.max_humidity,
        humidifier.target_humidity_step,
    ) == (45, 85, 5)
    assert humidifier.is_on and humidifier.current_humidity == 42
    assert entities["sensor_temperature"].native_value == 22
    assert entities["sensor_humidity"].native_value == 42
    assert entities["sensor_working_time"].native_value == 988
    assert entities["sensor_fault_code"].native_value == 0
    assert entities["binary_sensor_unconfirmed_dp_25"].is_on is True
    assert entities["button_reset_working_time"].entity_category == "config"
    levels = ["1", "2", "3"]
    assert humidifier.capability_attributes["available_modes"] == levels
    assert humidifier.state_attributes["mode"] == "1"
    assert constant.is_on is True
    for enabled in (False, True):
        # A panel update must also be reflected in the separate switch and dial.
        state["24"] = "1" if enabled else "0"
        for level in levels:
            await send(dev, humidifier.async_set_mode(level), {"23": level})
            assert humidifier.state_attributes["mode"] == level
            assert constant.is_on is enabled
            assert humidifier.target_humidity == (45 if enabled else None)
    for target in range(45, 86, 5):
        await send(dev, humidifier.async_set_humidity(target), {"13": target})
        assert humidifier.state_attributes["humidity"] == target
        await send(dev, constant.async_turn_off(), {"24": "0"})
        assert state["13"] == target and state["1"] is True
        assert constant.is_on is False and humidifier.mode == "3"
        assert "humidity" not in humidifier.state_attributes
        assert humidifier.state_attributes["current_humidity"] == 42
        reloaded = TuyaLocalHumidifier(dev, next(get_config(MR).all_entities()))
        assert (
            "humidity" not in reloaded.state_attributes
            and reloaded.target_humidity_step == 5
        )
        await send(dev, constant.async_turn_on(), {"24": "1"})
        assert constant.is_on is True and humidifier.mode == "3"
        assert humidifier.target_humidity == target
    timer = entities["select_timer"]
    values = ["cancel", *[f"{n}h" for n in range(1, 13)]]
    assert timer.options == values
    for value in values:
        await send(dev, timer.async_select_option(value), {"19": value})
        assert timer.current_option == value
    for key, dp in [
        ("switch_sleep", "16"),
        ("switch_uv_sterilization", "21"),
    ]:
        await send(dev, entities[key].async_turn_off(), {dp: False})
        await send(dev, entities[key].async_turn_on(), {dp: True})
    lock = entities["lock_child_lock"]
    await send(dev, lock.async_lock(), {"29": True})
    await send(dev, lock.async_unlock(), {"29": False})
    assert state["33"] == 988
    await send(dev, humidifier.async_turn_off(), {"1": False})
    await send(dev, humidifier.async_turn_on(), {"1": True})
    assert len(entities) == 14
    assert [key for key in entities if key.startswith("button_")] == [
        "button_reset_working_time"
    ]
    for dp in get_config(MR)._get_all_dps():
        if dp.id == "28":
            assert dp.name == "button"
        if dp.id in {"10", "14", "22", "25", "33"}:
            assert dp.readonly
            assert not dp.get_values_to_set(dev, 999)


def test_mrt60_independent_fault_bits_and_raw_code():
    dev, state, entities = load("mr-t60", MR)
    raw = entities["sensor_fault_code"]
    water = entities["binary_sensor_water_shortage"]
    tilt = entities["binary_sensor_tip_over_protection"]
    assert raw.unique_id == "sample-sensor_fault_code"
    assert raw.options is None
    assert raw.translation_key == "fault_code"
    assert water.device_class == tilt.device_class == "problem"
    assert water.entity_category is None
    assert raw.entity_category == tilt.entity_category == "diagnostic"
    for code in (*range(256), 1024, 1026, 1028, 1030, 6, 4, 2, 0):
        state["22"] = code
        assert type(raw.native_value) is int and raw.native_value == code
        assert water.is_on is bool(code & 2)
        assert tilt.is_on is bool(code & 4)
    del state["22"]
    assert raw.native_value is None and water.is_on is None and tilt.is_on is None
    dev.async_set_properties.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("protocol", [3.3, 3.4, 3.5])
async def test_mrt60_single_dp_commands(
    hass, enable_custom_integrations, mocker, protocol
):
    """Power and working time reset must each send only their own boolean DP."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=13,
        minor_version=25,
        unique_id="sample",
        data={
            "device_id": "sample",
            "host": TEST_HOST,
            "type": MR,
            "local_key": TEST_LOCAL_KEY,
            "protocol_version": protocol,
            "poll_only": False,
        },
    )
    entry.add_to_hass(hass)
    mocker.patch("custom_components.tuya_local.async_start_discovery", new=AsyncMock())
    mocker.patch("custom_components.tuya_local.device.TuyaLocalDevice.start")
    running = {
        **sample("mr-t60"),
        "23": "3",
        "24": "1",
        "13": 70,
        "21": False,
        "16": True,
    }
    status = mocker.patch("tinytuya.Device.status", return_value={"dps": running})
    transport = mocker.patch("tinytuya.Device._send_receive", return_value=None)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id(
        "humidifier", DOMAIN, "sample-humidifier_humidifier"
    )
    assert entity_id and hass.states.get(entity_id).state == "on"
    transport.assert_not_called()

    async def command(target, service, expected):
        await hass.services.async_call(
            target.split(".")[0], service, {"entity_id": target}, blocking=True
        )
        await hass.async_block_till_done()
        transport.assert_called_once()
        payload = json.loads(transport.call_args.args[0].payload)
        dps = payload.get("data", payload)["dps"]
        assert list(dps.items()) == list(expected.items())
        assert all(type(dps[k]) is type(v) for k, v in expected.items())
        transport.reset_mock()

    button = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, "sample-button_reset_working_time"
    )
    assert button
    await command(button, "press", {"28": True})
    await command(button, "press", {"28": True})
    await command(entity_id, "turn_off", {"1": False})
    await command(entity_id, "turn_on", {"1": True})
    await command(entity_id, "turn_off", {"1": False})
    status.return_value = {
        "dps": {**sample("mr-t60"), "1": False, "24": "0", "21": True, "16": False}
    }
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == "off" and state.attributes["mode"] == "1"
    assert "humidity" not in state.attributes
    for key, expected in [
        ("uv_sterilization", "on"),
        ("sleep", "off"),
        ("constant_humidity", "off"),
    ]:
        switch = er.async_get(hass).async_get_entity_id(
            "switch", DOMAIN, "sample-switch_" + key
        )
        assert hass.states.get(switch).state == expected
    transport.assert_not_called()
    await command(entity_id, "turn_on", {"1": True})


@pytest.mark.asyncio
async def test_kj820f():
    dev, state, entities = load("honeywell-kj820f", KJ)
    assert len(entities) == 10
    raw = entities["sensor_fault_code"]
    assert raw.unique_id == "sample-sensor_fault_code"
    assert raw.translation_key == "fault_code"
    assert raw.entity_category == "diagnostic"
    assert raw.options is None
    (dp,) = [dp for dp in get_config(KJ)._get_all_dps() if dp.id == "22"]
    assert dp.readonly
    for code in (0, 2, 4, 6, 255):
        state["22"] = code
        assert type(raw.native_value) is int and raw.native_value == code
    dev.async_set_properties.assert_not_awaited()
    for n, percent in enumerate([11, 22, 33, 44, 56, 67, 78, 89, 100], 1):
        await send(
            dev, entities["select_fan_speed"].async_select_option(str(n)), {"4": str(n)}
        )
        assert entities["fan_power"].percentage == percent
    assert state["1"] is True


@pytest.mark.asyncio
async def test_kj820f_registry(hass, enable_custom_integrations, mocker):
    """Register all ten entities while keeping a custom fan ID."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=13,
        minor_version=25,
        unique_id="sample",
        data={
            "device_id": "sample",
            "host": TEST_HOST,
            "type": KJ,
            "local_key": TEST_LOCAL_KEY,
            "protocol_version": 3.3,
            "poll_only": False,
        },
    )
    entry.add_to_hass(hass)
    mocker.patch("custom_components.tuya_local.async_start_discovery", new=AsyncMock())
    mocker.patch("custom_components.tuya_local.device.TuyaLocalDevice.start")
    mocker.patch(
        "tinytuya.Device.status", return_value={"dps": sample("honeywell-kj820f")}
    )
    registry = er.async_get(hass)
    expected = {
        "fan_power",
        "select_fan_speed",
        "switch_silent_mode",
        "switch_rapid_mode",
        "switch_sleep",
        "switch_automatic_mode",
        "sensor_composite_hisiv_remaining",
        "sensor_prefilter_remaining",
        "sensor_pm25",
        "sensor_fault_code",
    }
    registry.async_get_or_create(
        "fan",
        DOMAIN,
        "sample-fan_power",
        suggested_object_id="custom_fan",
        config_entry=entry,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ids = {
        e.unique_id: e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert set(ids) == {"sample-" + key for key in expected}
    assert ids["sample-fan_power"] == "fan.custom_fan"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome", ["switch", "same", "unload_failure", "setup_failure"]
)
async def test_change_type(hass, enable_custom_integrations, mocker, outcome):
    old = "advwin_humidifier"
    opts = {
        "host": TEST_HOST,
        "local_key": TEST_LOCAL_KEY,
        "protocol_version": "3.3",
        "poll_only": False,
    }
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=13,
        minor_version=25,
        unique_id="sample",
        data={**opts, "device_id": "sample", "type": old},
        options={"retained": True},
    )
    entry.add_to_hass(hass)
    mocker.patch("custom_components.tuya_local.async_start_discovery", new=AsyncMock())
    mocker.patch("custom_components.tuya_local.device.TuyaLocalDevice.start")
    mocker.patch("tinytuya.Device.status", return_value={"dps": sample("mr-t60")})
    test_dev = MagicMock()
    test_dev._product_ids = []
    test_dev._get_cached_state.return_value = sample("mr-t60")
    test_dev.async_possible_types = AsyncMock(return_value=[get_config(MR)])
    mocker.patch(
        "custom_components.tuya_local.config_flow.async_test_connection",
        return_value=test_dev,
    )
    entries = hass.config_entries
    assert await entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)

    def ids():
        return {
            e.unique_id: e.entity_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        }

    before = ids()
    assert "sample-switch_warm_mist" in before
    form = await entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]
    choice = await entries.options.async_configure(
        flow_id, user_input={**opts, "change_type": True}
    )
    assert choice["step_id"] == "select_type"
    assert entry.data["type"] == old and ids() == before
    if outcome == "unload_failure":
        mocker.patch.object(entries, "async_unload", return_value=False)
    if outcome == "setup_failure":
        setup = entries.async_setup

        async def reject_new(entry_id):
            if entry.data["type"] == MR:
                return False
            return await setup(entry_id)

        mocker.patch.object(entries, "async_setup", side_effect=reject_new)
    result = await entries.options.async_configure(
        flow_id, user_input={"type": old if outcome == "same" else MR}
    )
    await hass.async_block_till_done()
    assert entry.options["retained"] and "change_type" not in entry.options
    assert entry.data["type"] == (MR if outcome == "switch" else old)
    if outcome == "unload_failure":
        assert result["errors"]["base"] == "unload_failed"
    elif outcome == "setup_failure":
        assert result["reason"] == "type_setup_failed"
    else:
        assert result["type"] == "create_entry"
    if outcome == "switch":
        after = ids()
        assert "sample-switch_warm_mist" not in after
        assert after["sample-sensor_temperature"] == before["sample-sensor_temperature"]
        assert "sample-select_constant_humidity" not in after
        assert (
            after["sample-humidifier_humidifier"]
            == before["sample-humidifier_humidifier"]
        )
        assert "sample-select_mist_level" not in after
        assert "sample-switch_constant_humidity" in after
        assert "sample-sensor_fault_code" in after
        assert "sample-binary_sensor_water_shortage" in after
        assert "sample-binary_sensor_tip_over_protection" in after
        assert "sample-button_reset_working_time" in after
        assert "sample-binary_sensor_unconfirmed_dp_28" not in after
        assert len(after) == 14
    else:
        assert ids() == before
