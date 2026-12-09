"""Einrichtung über die Oberfläche: Zugangsdaten, Bahnhof A, Bahnhof B, Abstände."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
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
    CONF_NAME_A,
    CONF_NAME_B,
    CONF_SCAN_INTERVAL,
    DEFAULT_HORIZON,
    DEFAULT_KM,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

CONF_SEARCH = "search"
CONF_STATION = "station"
CONF_TITLE = "title"
TEST_EVA = "8000105"  # Frankfurt(Main)Hbf, nur zum Prüfen der Zugangsdaten

KM = NumberSelector(NumberSelectorConfig(min=0.05, max=20, step=0.05, unit_of_measurement="km",
                                         mode=NumberSelectorMode.BOX))
SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _creds_schema(defaults: Mapping[str, Any] | None = None) -> vol.Schema:
    d = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_CLIENT_ID, default=d.get(CONF_CLIENT_ID, "")): str,
            vol.Required(CONF_API_KEY): SECRET,
        }
    )


class BahnuebergangConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._results: list[tuple[str, str]] = []

    def _api(self, data: Mapping[str, Any] | None = None) -> DbApi:
        d = data or self._data
        return DbApi(async_get_clientsession(self.hass), d[CONF_CLIENT_ID], d[CONF_API_KEY])

    async def _check_openboards(self, data: Mapping[str, Any]) -> str | None:
        now = dt_util.now()
        try:
            await self._api(data).board("departures", TEST_EVA, now, now + timedelta(minutes=30))
        except AuthError:
            return "invalid_auth"
        except ApiError:
            return "cannot_connect"
        return None

    # --- Schritt 1: Zugangsdaten -------------------------------------------

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = {k: v.strip() for k, v in user_input.items()}
            if not (err := await self._check_openboards(user_input)):
                self._data.update(user_input)
                return await self.async_step_station_a()
            errors["base"] = err
        return self.async_show_form(step_id="user", data_schema=_creds_schema(user_input), errors=errors)

    # --- Schritt 2/3: Bahnhöfe suchen und auswählen --------------------------

    async def _search(self, step: str, pick_step: str, eva_key: str, name_key: str,
                      user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            query = user_input[CONF_SEARCH].strip()
            if query.isdigit():  # EVA-Nummer direkt eingegeben
                self._data[eva_key] = query
                self._data[name_key] = query
                return await self._after_station(eva_key)
            try:
                self._results = await self._api().search_stations(query)
            except AuthError:
                errors["base"] = "openstation_auth"
            except ApiError:
                errors["base"] = "cannot_connect"
            else:
                if self._results:
                    return await getattr(self, f"async_step_{pick_step}")()
                errors["base"] = "no_results"
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema({vol.Required(CONF_SEARCH): str}),
            errors=errors,
        )

    async def _pick(self, step: str, eva_key: str, name_key: str,
                    user_input: dict[str, Any] | None) -> ConfigFlowResult:
        if user_input is not None:
            eva = user_input[CONF_STATION]
            self._data[eva_key] = eva
            self._data[name_key] = dict(self._results).get(eva, eva)
            return await self._after_station(eva_key)
        options = [SelectOptionDict(value=eva, label=f"{name} ({eva})") for eva, name in self._results]
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema(
                {vol.Required(CONF_STATION): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST))}
            ),
        )

    async def _after_station(self, eva_key: str) -> ConfigFlowResult:
        if eva_key == CONF_EVA_A:
            return await self.async_step_station_b()
        return await self.async_step_details()

    async def async_step_station_a(self, user_input=None) -> ConfigFlowResult:
        return await self._search("station_a", "pick_a", CONF_EVA_A, CONF_NAME_A, user_input)

    async def async_step_pick_a(self, user_input=None) -> ConfigFlowResult:
        return await self._pick("pick_a", CONF_EVA_A, CONF_NAME_A, user_input)

    async def async_step_station_b(self, user_input=None) -> ConfigFlowResult:
        return await self._search("station_b", "pick_b", CONF_EVA_B, CONF_NAME_B, user_input)

    async def async_step_pick_b(self, user_input=None) -> ConfigFlowResult:
        return await self._pick("pick_b", CONF_EVA_B, CONF_NAME_B, user_input)

    # --- Schritt 4: Abstände und Name ---------------------------------------

    async def async_step_details(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if self._data[CONF_EVA_A] == self._data[CONF_EVA_B]:
            return self.async_abort(reason="same_station")
        await self.async_set_unique_id("_".join(sorted((self._data[CONF_EVA_A], self._data[CONF_EVA_B]))))
        self._abort_if_unique_id_configured()

        if user_input is not None:
            title = user_input.pop(CONF_TITLE).strip()
            self._data.update(user_input)
            return self.async_create_entry(title=title, data=self._data)

        default_title = f"Bahnübergang {self._data[CONF_NAME_A]} – {self._data[CONF_NAME_B]}"
        return self.async_show_form(
            step_id="details",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_KM_A, default=DEFAULT_KM): KM,
                    vol.Required(CONF_KM_B, default=DEFAULT_KM): KM,
                    vol.Required(CONF_TITLE, default=default_title): str,
                }
            ),
            description_placeholders={"a": self._data[CONF_NAME_A], "b": self._data[CONF_NAME_B]},
            errors=errors,
        )

    # --- Neue Zugangsdaten nach Auth-Fehler ----------------------------------

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = {k: v.strip() for k, v in user_input.items()}
            if not (err := await self._check_openboards(user_input)):
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
            errors["base"] = err
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=_creds_schema(entry.data), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BahnuebergangOptionsFlow()


class BahnuebergangOptionsFlow(OptionsFlow):
    """Abstände, Abfrageintervall und Suchhorizont nachträglich ändern."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        e = self.config_entry

        def cur(key, default):
            return e.options.get(key, e.data.get(key, default))

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_KM_A, default=cur(CONF_KM_A, DEFAULT_KM)): KM,
                    vol.Required(CONF_KM_B, default=cur(CONF_KM_B, DEFAULT_KM)): KM,
                    vol.Required(CONF_SCAN_INTERVAL, default=cur(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
                        NumberSelector(NumberSelectorConfig(min=1, max=60, step=1, unit_of_measurement="min",
                                                            mode=NumberSelectorMode.BOX)),
                    vol.Required(CONF_HORIZON, default=cur(CONF_HORIZON, DEFAULT_HORIZON)):
                        NumberSelector(NumberSelectorConfig(min=30, max=1080, step=10, unit_of_measurement="min",
                                                            mode=NumberSelectorMode.BOX)),
                }
            ),
        )
