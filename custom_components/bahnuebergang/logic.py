"""Berechnung der Durchfahrten aus OpenBoards-Tafeln (ohne Home-Assistant-Abhängigkeiten)."""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .const import MAX_GAP, STATUS_CORRECTED, STATUS_PLANNED

DIR_A_B = "A→B"
DIR_B_A = "B→A"


@dataclass(frozen=True)
class Stop:
    """Halt einer Fahrt an einem Bahnhof."""

    planned: datetime
    real: datetime
    label: str


@dataclass
class Crossing:
    """Eine (geschätzte) Durchfahrt am Bahnübergang."""

    planned: datetime
    real: datetime
    direction: str
    trains: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return STATUS_CORRECTED if to_minute(self.real) != to_minute(self.planned) else STATUS_PLANNED

    @property
    def delay(self) -> int:
        return round((self.real - self.planned).total_seconds() / 60)

    def minutes_until(self, now: datetime) -> int:
        """Restminuten, angebrochene Minute zählt voll."""
        return max(0, math.ceil((self.real - now).total_seconds() / 60))

    def as_dict(self) -> dict:
        return {
            "zeit": to_minute(self.real).isoformat(),
            "planzeit": to_minute(self.planned).isoformat(),
            "status": self.status,
            "verspaetung_min": self.delay,
            "richtung": self.direction,
            "zug": " + ".join(self.trains),
        }


def to_minute(t: datetime) -> datetime:
    """Auf volle Minute runden (Durchfahrtszeiten sind interpoliert)."""
    return (t + timedelta(seconds=30)).replace(second=0, microsecond=0)


def parse_board(entries: list[dict]) -> dict[str, Stop]:
    """OpenBoards-Einträge -> journeyId: Stop."""
    out: dict[str, Stop] = {}
    for e in entries:
        tr = e.get("transport", {})
        label = tr.get("journeyDescription") or tr.get("category", "?")
        num = tr.get("journeyNumber")
        if num and str(num) not in label:
            label += f" ({num})"
        sched = e.get("timeSchedule")
        if not sched or "journeyId" not in e:
            continue
        planned = datetime.fromisoformat(sched)
        real = datetime.fromisoformat(e.get("time") or sched)
        out[e["journeyId"]] = Stop(planned, real, label)
    return out


def _pair(dep: dict[str, Stop], arr: dict[str, Stop], frac: float, direction: str) -> list[Crossing]:
    rows = []
    for jid in dep.keys() & arr.keys():
        d, a = dep[jid], arr[jid]
        if not timedelta(0) < a.planned - d.planned <= MAX_GAP:
            continue  # kein direkter Abschnitt
        rows.append(
            Crossing(
                planned=d.planned + (a.planned - d.planned) * frac,
                real=d.real + (a.real - d.real) * frac,
                direction=direction,
                trains=[d.label],
            )
        )
    return rows


def compute_crossings(
    dep_a: dict[str, Stop],
    arr_b: dict[str, Stop],
    dep_b: dict[str, Stop],
    arr_a: dict[str, Stop],
    km_a: float,
    km_b: float,
) -> list[Crossing]:
    """Durchfahrten beider Richtungen, Flügelzüge zusammengefasst, nach tatsächlicher Zeit sortiert."""
    total = km_a + km_b
    rows = _pair(dep_a, arr_b, km_a / total, DIR_A_B) + _pair(dep_b, arr_a, km_b / total, DIR_B_A)

    merged: dict[tuple, Crossing] = {}
    trains: dict[tuple, set[str]] = defaultdict(set)
    for c in rows:
        key = (c.planned, c.real, c.direction)
        merged.setdefault(key, c)
        trains[key].update(c.trains)
    for key, c in merged.items():
        c.trains = sorted(trains[key])
    return sorted(merged.values(), key=lambda c: c.real)


def upcoming(crossings: list[Crossing], now: datetime) -> list[Crossing]:
    return [c for c in crossings if c.real >= now]


# --- OpenStation (NeTEx) ---------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(el: ET.Element, name: str) -> str | None:
    for c in el:
        if _local(c.tag) == name and c.text:
            return c.text.strip()
    return None


def parse_netex_stations(xml_bytes: bytes) -> list[tuple[str, str]]:
    """NeTEx-Antwort von OpenStation -> [(EVA, Name)], ohne Duplikate."""
    root = ET.fromstring(xml_bytes)
    seen: set[str] = set()
    out = []
    for sp in root.iter():
        if _local(sp.tag) != "StopPlace":
            continue
        eva = None
        for kv in sp.iter():
            if _local(kv.tag) == "KeyValue" and (_child_text(kv, "Key") or "").upper() == "EVA":
                eva = _child_text(kv, "Value")
                break
        if eva and eva not in seen:
            seen.add(eva)
            out.append((eva, _child_text(sp, "Name") or eva))
    return out
