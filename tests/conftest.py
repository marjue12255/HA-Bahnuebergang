"""Gemeinsame Fixtures: Fake-DB-API auf Basis echter OpenBoards-Daten (Aachen Hbf)."""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.bahnuebergang.const import OPENBOARDS, OPENSTATION

FIX = Path(__file__).parent / "fixtures"
EVA_A = "8000001"   # Aachen Hbf
EVA_B = "8000406"   # Aachen-Rothe Erde

NETEX = b"""<?xml version="1.0"?>
<PublicationDelivery xmlns="http://www.netex.org.uk/netex"><dataObjects><SiteFrame><stopPlaces>
<StopPlace id="1"><keyList><KeyValue><Key>EVA</Key><Value>8000001</Value></KeyValue></keyList><Name>Aachen Hbf</Name></StopPlace>
<StopPlace id="2"><keyList><KeyValue><Key>EVA</Key><Value>8000406</Value></KeyValue></keyList><Name>Aachen-Rothe Erde</Name></StopPlace>
</stopPlaces></SiteFrame></dataObjects></PublicationDelivery>"""


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def dataset() -> dict[tuple[str, str], list[dict]]:
    """Abfahrten Aachen Hbf (echt) + simulierte Ankünfte in Rothe Erde 3 min später.
    Die beiden Flügelzüge RB 30007/30057 kommen in B 4 min verspätet an."""
    dep = json.loads((FIX / "departures_aachen.json").read_text())["departures"]
    arr_b = copy.deepcopy(dep)
    for i, e in enumerate(arr_b):
        t = datetime.fromisoformat(e["timeSchedule"]) + timedelta(minutes=3)
        e["timeSchedule"] = t.isoformat()
        e["time"] = (t + timedelta(minutes=4 if i < 2 else 0)).isoformat()
    return {("departures", EVA_A): dep, ("arrivals", EVA_B): arr_b}


@pytest.fixture
def db_api(aioclient_mock):
    """Fake OpenBoards (filtert nach Zeitfenster) und OpenStation."""
    data = dataset()

    def board(endpoint):
        async def handler(method, url, body):
            eva = body["stopPlaceOrStation"]["evaNumbers"][0]
            start = datetime.fromisoformat(body["timeWindow"]["timeStart"])
            end = datetime.fromisoformat(body["timeWindow"]["timeEnd"])
            hits = [e for e in data.get((endpoint, eva), [])
                    if start <= datetime.fromisoformat(e["timeSchedule"]) < end]
            return AiohttpClientMockResponse(method, url, json={endpoint: hits, "meta": {}})
        return handler

    aioclient_mock.post(f"{OPENBOARDS}/departures", side_effect=board("departures"))
    aioclient_mock.post(f"{OPENBOARDS}/arrivals", side_effect=board("arrivals"))
    aioclient_mock.get(f"{OPENSTATION}/netex", text=NETEX.decode())
    return aioclient_mock
