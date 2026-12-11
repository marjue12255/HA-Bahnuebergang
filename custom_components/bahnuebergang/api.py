"""Asynchroner Client für DB OpenBoards und OpenStation."""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime

import aiohttp

from .const import MAX_ENTRIES, MIN_WINDOW, OPENBOARDS, OPENSTATION, WINDOW
from .logic import Stop, parse_board, parse_netex_stations

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=30)


class ApiError(Exception):
    """Allgemeiner API-Fehler."""


class AuthError(ApiError):
    """Zugangsdaten ungültig oder API nicht abonniert."""


class DbApi:
    """Zugriff auf den DB API Marketplace."""

    def __init__(self, session: aiohttp.ClientSession, client_id: str, api_key: str) -> None:
        self._session = session
        self._headers = {"DB-Client-Id": client_id, "DB-Api-Key": api_key}

    async def _check(self, resp: aiohttp.ClientResponse, what: str) -> None:
        if resp.status in (401, 403):
            raise AuthError(f"{what}: HTTP {resp.status}")
        if resp.status >= 400:
            body = (await resp.text())[:300]
            raise ApiError(f"{what}: HTTP {resp.status} {body}")

    # --- OpenBoards ---------------------------------------------------------

    async def _post(self, endpoint: str, eva: str, start: datetime, end: datetime) -> tuple[list[dict], bool]:
        body = {
            "stopPlaceOrStation": {"evaNumbers": [eva]},
            "timeWindow": {
                "timeStart": start.isoformat(timespec="seconds"),
                "timeEnd": end.isoformat(timespec="seconds"),
            },
            "maxViaStops": 0,
            "maxEntriesPerTransportType": MAX_ENTRIES,
            "noCancellations": True,
            "languages": ["deu"],
        }
        try:
            async with self._session.post(
                f"{OPENBOARDS}/{endpoint}", json=body, headers=self._headers, timeout=TIMEOUT
            ) as resp:
                await self._check(resp, f"OpenBoards {endpoint}")
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ApiError(f"OpenBoards {endpoint}: {err}") from err
        except ValueError as err:  # kein gültiges JSON
            raise ApiError(f"OpenBoards {endpoint}: ungültige Antwort: {err}") from err
        if not isinstance(data, dict):
            raise ApiError(f"OpenBoards {endpoint}: ungültige Antwort: {type(data).__name__}")
        trunc = bool((data.get("meta") or {}).get("truncatedTransportTypes"))
        return data.get(endpoint) or [], trunc

    async def _fetch(self, endpoint: str, eva: str, start: datetime, end: datetime) -> list[dict]:
        """Fenster abfragen; abgeschnittene Antworten durch Halbieren vervollständigen."""
        entries, trunc = await self._post(endpoint, eva, start, end)
        if not trunc:
            return entries
        if end - start <= MIN_WINDOW:
            _LOGGER.warning("%s %s %s-%s abgeschnitten", endpoint, eva, start, end)
            return entries
        mid = start + (end - start) / 2
        return await self._fetch(endpoint, eva, start, mid) + await self._fetch(endpoint, eva, mid, end)

    async def board(self, endpoint: str, eva: str, start: datetime, end: datetime) -> dict[str, Stop]:
        """Abfahrts- bzw. Ankunftstafel im Zeitraum -> journeyId: Stop."""
        out: dict[str, Stop] = {}
        t = start
        while t < end:
            entries = await self._fetch(endpoint, eva, t, min(t + WINDOW, end))
            try:
                out.update(parse_board(entries))
            except (AttributeError, TypeError, ValueError) as err:  # unerwartete Struktur
                raise ApiError(f"OpenBoards {endpoint}: ungültige Antwort: {err}") from err
            t += WINDOW
        return out

    # --- OpenStation --------------------------------------------------------

    async def search_stations(self, name: str, limit: int = 15) -> list[tuple[str, str]]:
        """Bahnhofssuche -> [(EVA, Name)]."""
        try:
            async with self._session.get(
                f"{OPENSTATION}/netex",
                params={"stopPlaceName": name, "limit": str(limit)},
                headers={**self._headers, "Accept": "application/xml"},
                timeout=TIMEOUT,
            ) as resp:
                await self._check(resp, "OpenStation")
                data = await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ApiError(f"OpenStation: {err}") from err
        try:
            return parse_netex_stations(data)
        except ET.ParseError as err:
            raise ApiError(f"OpenStation: ungültige Antwort: {err}") from err
