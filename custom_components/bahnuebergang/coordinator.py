"""DataUpdateCoordinator: fragt OpenBoards ab und berechnet die Durchfahrten."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ApiError, AuthError, DbApi
from .const import (
    CONF_API_KEY,
    CONF_CLIENT_ID,
    CONF_EVA_A,
    CONF_EVA_B,
    CONF_HORIZON,
    CONF_KM_A,
    CONF_KM_B,
    CONF_SCAN_INTERVAL,
    DEFAULT_HORIZON,
    DEFAULT_KM,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOOKBACK,
    MAX_GAP,
)
from .logic import Crossing, compute_crossings

_LOGGER = logging.getLogger(__name__)


def opt(entry: ConfigEntry, key: str, default):
    """Wert aus Optionen, sonst aus den Einrichtungsdaten, sonst Standard."""
    return entry.options.get(key, entry.data.get(key, default))


class CrossingCoordinator(DataUpdateCoordinator[list[Crossing]]):
    """Liefert alle Durchfahrten von (jetzt - LOOKBACK) bis (jetzt + Horizont)."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=opt(entry, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.api = DbApi(
            async_get_clientsession(hass), entry.data[CONF_CLIENT_ID], entry.data[CONF_API_KEY]
        )

    async def _async_update_data(self) -> list[Crossing]:
        entry = self.config_entry
        eva_a, eva_b = entry.data[CONF_EVA_A], entry.data[CONF_EVA_B]
        now = dt_util.now()
        t0 = now - LOOKBACK
        t1 = now + timedelta(minutes=opt(entry, CONF_HORIZON, DEFAULT_HORIZON))
        t1_arr = t1 + MAX_GAP
        try:
            dep_a = await self.api.board("departures", eva_a, t0, t1)
            arr_b = await self.api.board("arrivals", eva_b, t0, t1_arr)
            dep_b = await self.api.board("departures", eva_b, t0, t1)
            arr_a = await self.api.board("arrivals", eva_a, t0, t1_arr)
        except AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ApiError as err:
            raise UpdateFailed(str(err)) from err
        return compute_crossings(
            dep_a, arr_b, dep_b, arr_a,
            float(opt(entry, CONF_KM_A, DEFAULT_KM)),
            float(opt(entry, CONF_KM_B, DEFAULT_KM)),
        )
