"""Ungültige Antworten der DB-APIs."""

from datetime import datetime, timedelta

import pytest
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.bahnuebergang.api import ApiError, DbApi
from custom_components.bahnuebergang.const import DOMAIN, OPENBOARDS, OPENSTATION

from .conftest import EVA_A

BAD_BOARDS = [
    "<html>Wartung</html>",
    "",
    "[]",
    '{"departures": ["x"]}',
    '{"departures": [{"journeyId": "1", "transport": null, "timeSchedule": "2026-12-09T07:00:00+01:00"}]}',
    '{"departures": [{"journeyId": "1", "timeSchedule": "morgen"}]}',
]


@pytest.mark.parametrize("text", BAD_BOARDS)
async def test_bad_board(hass, aioclient_mock, text):
    aioclient_mock.post(f"{OPENBOARDS}/departures", text=text)
    api = DbApi(async_get_clientsession(hass), "id", "key")
    now = datetime.fromisoformat("2026-12-09T07:00:00+01:00")
    with pytest.raises(ApiError):
        await api.board("departures", EVA_A, now, now + timedelta(hours=1))


async def test_config_flow_bad_json(hass, aioclient_mock):
    aioclient_mock.post(f"{OPENBOARDS}/departures", text="<html>Wartung</html>")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"client_id": "id", "api_key": "key"})
    assert r["errors"] == {"base": "cannot_connect"}


async def test_config_flow_bad_xml(hass, aioclient_mock):
    aioclient_mock.post(f"{OPENBOARDS}/departures", json={"departures": []})
    aioclient_mock.get(f"{OPENSTATION}/netex", text="kein XML")
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"client_id": "id", "api_key": "key"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"search": "Aachen"})
    assert r["step_id"] == "station_a" and r["errors"] == {"base": "cannot_connect"}
