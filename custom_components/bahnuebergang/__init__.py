"""Bahnübergang: nächste Zugdurchfahrt zwischen zwei Bahnhöfen (DB OpenBoards)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import CrossingCoordinator

PLATFORMS = [Platform.SENSOR]

type BahnuebergangConfigEntry = ConfigEntry[CrossingCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: BahnuebergangConfigEntry) -> bool:
    coordinator = CrossingCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BahnuebergangConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _reload_on_options(hass: HomeAssistant, entry: BahnuebergangConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
