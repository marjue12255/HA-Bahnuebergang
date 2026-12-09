"""Sensoren: nächste Durchfahrt (Zeitstempel), Minuten bis dahin, Status P/K."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import BahnuebergangConfigEntry
from .const import (
    CONF_EVA_A,
    CONF_EVA_B,
    CONF_NAME_A,
    CONF_NAME_B,
    DOMAIN,
    STATUS_CORRECTED,
    STATUS_PLANNED,
    UPCOMING_ATTR,
)
from .coordinator import CrossingCoordinator
from .logic import Crossing, to_minute, upcoming

TICK = timedelta(seconds=15)  # Neuberechnung ohne API-Abfrage (Countdown)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BahnuebergangConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            NextCrossingSensor(coordinator),
            MinutesSensor(coordinator),
            StatusSensor(coordinator),
        ]
    )


class _Base(CoordinatorEntity[CrossingCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _key: str

    def __init__(self, coordinator: CrossingCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{self._key}"
        self._attr_translation_key = self._key
        name_a = entry.data.get(CONF_NAME_A, entry.data[CONF_EVA_A])
        name_b = entry.data.get(CONF_NAME_B, entry.data[CONF_EVA_B])
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="DB OpenBoards",
            model=f"{name_a} ↔ {name_b}",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, TICK))

    @callback
    def _tick(self, _now: datetime) -> None:
        self.async_write_ha_state()

    def _upcoming(self) -> list[Crossing]:
        return upcoming(self.coordinator.data or [], dt_util.now())

    def _next(self) -> Crossing | None:
        nxt = self._upcoming()
        return nxt[0] if nxt else None


class NextCrossingSensor(_Base):
    """Tatsächliche Zeit der nächsten Durchfahrt."""

    _key = "next_crossing"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:train"

    @property
    def native_value(self) -> datetime | None:
        nxt = self._next()
        return to_minute(nxt.real) if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._upcoming()
        if not nxt:
            return {"kommende": []}
        attrs = nxt[0].as_dict()
        attrs.pop("zeit")
        attrs["kommende"] = [c.as_dict() for c in nxt[:UPCOMING_ATTR]]
        return attrs


class MinutesSensor(_Base):
    """Minuten bis zur nächsten Durchfahrt (angebrochene Minute zählt voll)."""

    _key = "minutes"
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_icon = "mdi:timer-sand"

    @property
    def native_value(self) -> int | None:
        nxt = self._next()
        return nxt.minutes_until(dt_util.now()) if nxt else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._next()
        return {"status": nxt.status if nxt else None}


class StatusSensor(_Base):
    """P = planmäßig, K = korrigiert."""

    _key = "status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [STATUS_PLANNED, STATUS_CORRECTED]
    _attr_icon = "mdi:clock-check-outline"

    @property
    def native_value(self) -> str | None:
        nxt = self._next()
        return nxt.status if nxt else None
