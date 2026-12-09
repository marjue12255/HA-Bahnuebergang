"""Logik ohne Home Assistant."""

from datetime import datetime

from custom_components.bahnuebergang.logic import (
    DIR_A_B,
    compute_crossings,
    parse_board,
    parse_netex_stations,
    upcoming,
)

from .conftest import EVA_A, EVA_B, NETEX, dataset


def crossings():
    d = dataset()
    return compute_crossings(parse_board(d[("departures", EVA_A)]), parse_board(d[("arrivals", EVA_B)]),
                             {}, {}, 1.0, 1.0)


def test_coupled_trains_merged_and_delay():
    cs = crossings()
    first = next(c for c in cs if "RB20 (30007)" in c.trains)
    assert first.trains == ["RB20 (30007)", "RB20 (30057)"]
    assert first.direction == DIR_A_B
    assert first.status == "K"
    assert first.delay == 2  # halbe Strecke, 4 min Verspätung in B


def test_minutes_until_rounds_up():
    now = datetime.fromisoformat("2026-12-09T07:04:00+01:00")
    nxt = upcoming(crossings(), now)[0]
    assert nxt.minutes_until(now) == 1 and nxt.status == "K"


def test_netex():
    assert parse_netex_stations(NETEX) == [("8000001", "Aachen Hbf"), ("8000406", "Aachen-Rothe Erde")]
