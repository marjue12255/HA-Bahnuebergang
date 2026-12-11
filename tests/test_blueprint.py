"""AWTRIX-Blueprint end-to-end: Sensorwert -> rest_command -> HTTP PUT."""

import json
import shutil
from pathlib import Path

import pytest
from homeassistant.setup import async_setup_component

BP = Path(__file__).parents[1] / "blueprints/automation/bahnuebergang/awtrix_countdown.yaml"
URL = "http://192.168.20.22/api/v1/apps/pushed/train1"
SENSOR = "sensor.bu_minuten_bis_durchfahrt"


@pytest.fixture
async def automation(hass, aioclient_mock):
    dest = Path(hass.config.path("blueprints/automation/bahnuebergang/awtrix_countdown.yaml"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(BP, dest)
    aioclient_mock.put(URL, text="OK")
    hass.states.async_set(SENSOR, "unknown")
    assert await async_setup_component(hass, "rest_command", {"rest_command": {"awtrix_push": {
        "url": "{{ url }}", "method": "put", "content_type": "application/json",
        "payload": '{"text": {{ text | to_json }}, "textColor": {{ color | to_json }}}'}}})
    assert await async_setup_component(hass, "automation", {"automation": {"use_blueprint": {
        "path": "bahnuebergang/awtrix_countdown.yaml",
        "input": {"minutes_sensor": SENSOR, "awtrix_url": URL}}}})
    await hass.async_block_till_done()
    yield aioclient_mock
    # beendet den 5-Minuten-Timer des Blueprints
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)
    shutil.rmtree(hass.config.path("blueprints"), ignore_errors=True)


@pytest.mark.parametrize(("state", "text", "color"), [
    ("24", "24 Min", "#00FF00"),
    ("16", "16 Min", "#00FF00"),
    ("15", "15 Min", "#FFFFFF"),
    ("11", "11 Min", "#FFFFFF"),
    ("10", "10 Min", "#FFFF00"),
    ("6", "6 Min", "#FFFF00"),
    ("5", "5 Min", "#FF0000"),
    ("0", "0 Min", "#FF0000"),
    ("unknown", "--", "#808080"),
    ("unavailable", "?", "#FF00FF"),
])
async def test_push(hass, automation, state, text, color):
    hass.states.async_set(SENSOR, "99" if state == "unavailable" else "unavailable")
    await hass.async_block_till_done()
    automation.mock_calls.clear()
    hass.states.async_set(SENSOR, state)
    await hass.async_block_till_done()
    assert len(automation.mock_calls) == 1
    method, url, body, _ = automation.mock_calls[0]
    assert method.lower() == "put" and str(url) == URL
    assert json.loads(body) == {"text": text, "textColor": color}
