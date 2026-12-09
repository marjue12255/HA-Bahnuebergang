"""Sensoren mit eingefrorener Zeit."""

from datetime import timedelta

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.bahnuebergang.const import DOMAIN

from .conftest import EVA_A, EVA_B


async def setup(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-09T07:04:00+01:00")
    entry = MockConfigEntry(domain=DOMAIN, title="BÜ Test", data={
        "client_id": "id", "api_key": "key", "eva_a": EVA_A, "eva_b": EVA_B,
        "name_a": "Aachen Hbf", "name_b": "Aachen-Rothe Erde", "km_a": 1.0, "km_b": 1.0})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_sensors(hass, db_api, freezer):
    await setup(hass, freezer)
    assert len(db_api.mock_calls) == 4  # 4 Tafeln, je ein 4-h-Fenster

    minutes = hass.states.get("sensor.bu_test_minuten_bis_durchfahrt") or hass.states.get(
        "sensor.bu_test_minutes_until_crossing")
    nxt = hass.states.get("sensor.bu_test_nachste_durchfahrt") or hass.states.get("sensor.bu_test_next_crossing")
    status = hass.states.get("sensor.bu_test_durchfahrt_status") or hass.states.get("sensor.bu_test_crossing_status")
    assert minutes.state == "1" and minutes.attributes["status"] == "K"
    assert nxt.state == "2026-12-09T06:05:00+00:00"
    assert nxt.attributes["zug"] == "RB20 (30007) + RB20 (30057)"
    assert nxt.attributes["verspaetung_min"] == 2
    assert status.state == "K"

    # Countdown läuft ohne neue API-Abfrage weiter: 07:06 -> ICE 07:08/07:11 -> 07:09:30
    freezer.tick(timedelta(minutes=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(db_api.mock_calls) == 4
    assert hass.states.get(minutes.entity_id).state == "4"
    assert hass.states.get(status.entity_id).state == "P"



async def test_options_reload(hass, db_api, freezer):
    entry = await setup(hass, freezer)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"km_a": 0.5, "km_b": 1.5, "scan_interval": 5, "horizon": 240})
    await hass.async_block_till_done()
    assert entry.options["horizon"] == 240
    assert entry.runtime_data.update_interval == timedelta(minutes=5)
    assert len(db_api.mock_calls) == 4 + 8  # Reload; 300 min > 4 h -> 2 Fenster je Tafel


async def test_auth_error_starts_reauth(hass, aioclient_mock, freezer):
    from custom_components.bahnuebergang.const import OPENBOARDS
    aioclient_mock.post(f"{OPENBOARDS}/departures", status=403)
    entry = MockConfigEntry(domain=DOMAIN, title="BÜ", data={
        "client_id": "id", "api_key": "key", "eva_a": EVA_A, "eva_b": EVA_B, "km_a": 1, "km_b": 1})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert flows and flows[0]["context"]["source"] == "reauth"
