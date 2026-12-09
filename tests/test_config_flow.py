"""Einrichtung über die Oberfläche."""

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bahnuebergang.const import DOMAIN, OPENBOARDS

from .conftest import EVA_A, EVA_B

CREDS = {"client_id": " id ", "api_key": "key"}


async def test_full_flow(hass, db_api):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["step_id"] == "user"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], CREDS)
    assert r["step_id"] == "station_a"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"search": "Aachen"})
    assert r["step_id"] == "pick_a"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"station": EVA_A})
    assert r["step_id"] == "station_b"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"search": EVA_B})  # EVA direkt
    assert r["step_id"] == "details"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"km_a": 1.0, "km_b": 1.1, "title": "BÜ Test"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["title"] == "BÜ Test"
    assert r["data"]["client_id"] == "id"
    assert r["data"]["name_a"] == "Aachen Hbf" and r["data"]["eva_b"] == EVA_B


async def test_invalid_auth(hass, aioclient_mock):
    aioclient_mock.post(f"{OPENBOARDS}/departures", status=403)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], CREDS)
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": "invalid_auth"}
