#!/usr/bin/env python3
"""
Schätzt, wann Züge einen Bahnübergang zwischen zwei benachbarten Bahnhöfen
passieren. Datenquelle: DB OpenBoards API (DB API Marketplace, Plan "Free").

Prinzip:
  - Abfahrten A, Ankünfte B, Abfahrten B, Ankünfte A laden (Fenster bis 4 h pro
    Request über timeStart/timeEnd; abgeschnittene Antworten werden halbiert)
  - Fahrten über journeyId verknüpfen: Abfahrt A + Ankunft B kurz danach = A→B
  - Durchfahrt = Abfahrt + (Ankunft - Abfahrt) * Anteil der Strecke bis zum Übergang
  - Flügelzüge (travelsWith, gleiche Zeiten) werden zu einem Zug zusammengefasst
  - Ausgefallene Fahrten fallen per noCancellations=true weg

Umgebung:
  export DB_CLIENT_ID=...  DB_API_KEY=...

Beispiel:
  ./bue_durchfahrten.py <EVA_A> <EVA_B> --km-a 1.0 --km-b 1.1
  ./bue_durchfahrten.py <EVA_A> <EVA_B> --date 2026-12-09 --hours 6-22
  ./bue_durchfahrten.py <EVA_A> <EVA_B> --km-a 1.0 --km-b 1.1 --next
      -> "07:03 K"  (nächste Durchfahrt, tatsächliche Zeit; P = planmäßig, K = korrigiert)
  ./bue_durchfahrten.py <EVA_A> <EVA_B> --km-a 1.0 --km-b 1.1 --till
      -> "7 K"      (Minuten bis zur nächsten Durchfahrt, tatsächliche Zeit)
  ./bue_durchfahrten.py <EVA_A> <EVA_B> --till --awtrix http://192.168.20.22/api/v1/apps/pushed/train1
      -> zusätzlich {"text":"7 Min","textColor":"#FFFF00"} per PUT an die Ulanzi/AWTRIX
         Farben: <=5 rot, <=10 gelb, 11-15 weiß, >15 grün, keine Durchfahrt grau "--"
"""
import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta

BASE = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1"
WINDOW = timedelta(hours=4)       # max. Zeitfenster pro Request (timeStart/timeEnd)
MIN_WINDOW = timedelta(minutes=30)
MAX_ENTRIES = 50                  # Einträge pro Zugart und Request
MAX_GAP = timedelta(minutes=15)  # max. Fahrzeit A<->B, sonst kein Nachbar-Abschnitt
LOOKBACK = timedelta(minutes=60)  # --next: so weit zurück nach Abfahrten suchen
RATE_SLEEP = 0.15               # API-Limit: 10 Requests/Sekunde
TZ = datetime.now().astimezone().tzinfo

names = {}  # evaNumber -> Name (aus stopPlaces)


def api_post(endpoint, eva, start, end):
    """liefert (Einträge, abgeschnitten?)"""
    body = {
        "stopPlaceOrStation": {"evaNumbers": [eva]},
        "timeWindow": {"timeStart": start.isoformat(timespec="seconds"),
                       "timeEnd": end.isoformat(timespec="seconds")},
        "maxViaStops": 0,
        "maxEntriesPerTransportType": MAX_ENTRIES,
        "noCancellations": True,
        "languages": ["deu"],
    }
    req = urllib.request.Request(
        f"{BASE}/{endpoint}",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "DB-Client-Id": os.environ["DB_CLIENT_ID"],
            "DB-Api-Key": os.environ["DB_API_KEY"],
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace").strip()
        hint = ""
        if e.code in (401, 403):
            hint = "\nHinweis: Ist die Application für 'OpenBoards' abonniert?"
        sys.exit(f"HTTP {e.code} bei {endpoint} {eva}\n{msg}{hint}")
    finally:
        time.sleep(RATE_SLEEP)

    for sp in data.get("stopPlaces", []):
        ln = sp.get("localizedNames") or [{}]
        names.setdefault(sp.get("evaNumber"), ln[0].get("name"))
    trunc = bool(data.get("meta", {}).get("truncatedTransportTypes"))
    return data.get(endpoint, []), trunc


def fetch(endpoint, eva, start, end):
    """Fenster abfragen; wird die Antwort abgeschnitten, Fenster halbieren"""
    entries, trunc = api_post(endpoint, eva, start, end)
    if not trunc:
        return entries
    if end - start <= MIN_WINDOW:
        print(f"Warnung: {endpoint} {eva} {start:%H:%M}-{end:%H:%M} abgeschnitten",
              file=sys.stderr)
        return entries
    mid = start + (end - start) / 2
    return fetch(endpoint, eva, start, mid) + fetch(endpoint, eva, mid, end)


def board(endpoint, eva, t0, t1):
    """journeyId -> (Planzeit, aktuelle Zeit, Zugbezeichnung)"""
    out = {}
    t = t0
    while t < t1:
        for e in fetch(endpoint, eva, t, min(t + WINDOW, t1)):
            tr = e.get("transport", {})
            label = tr.get("journeyDescription") or tr.get("category", "?")
            num = tr.get("journeyNumber")
            if num and str(num) not in label:
                label += f" ({num})"
            out[e["journeyId"]] = (
                datetime.fromisoformat(e["timeSchedule"]),
                datetime.fromisoformat(e.get("time") or e["timeSchedule"]),
                label,
            )
        t += WINDOW
    return out


def crossings(dep, arr, frac, direction):
    rows = []
    for jid in dep.keys() & arr.keys():
        (dp, dr, label), (ap, ar, _) = dep[jid], arr[jid]
        if not timedelta(0) < ap - dp <= MAX_GAP:
            continue  # kein direkter Abschnitt (oder Rückfahrt derselben Fahrt)
        plan = dp + (ap - dp) * frac
        real = dr + (ar - dr) * frac
        rows.append((plan, real, direction, label))
    return rows


COLOR_RED, COLOR_YELLOW, COLOR_WHITE, COLOR_GREEN = "#FF0000", "#FFFF00", "#FFFFFF", "#00FF00"
COLOR_NONE = "#808080"  # keine Durchfahrt im Suchzeitraum


def awtrix_color(mins):
    if mins <= 5:
        return COLOR_RED
    if mins <= 10:
        return COLOR_YELLOW
    if mins > 15:
        return COLOR_GREEN
    return COLOR_WHITE  # 11-15 min


def awtrix_push(url, text, color):
    """an AWTRIX senden; ein Fehler dort bricht das Script nicht ab"""
    req = urllib.request.Request(
        url, method="PUT",
        data=json.dumps({"text": text, "textColor": color}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            r.read()
    except (urllib.error.URLError, OSError) as e:
        print(f"Warnung: AWTRIX nicht erreichbar ({url}): {e}", file=sys.stderr)


def to_minute(t):
    """auf volle Minute runden (Durchfahrtszeiten sind interpoliert)"""
    return (t + timedelta(seconds=30)).replace(second=0, microsecond=0)


def parse_hours(s):
    a, _, b = s.partition("-")
    return int(a), int(b or a)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("eva_a")
    p.add_argument("eva_b")
    p.add_argument("--km-a", type=float, default=1.0, help="km vom Übergang zu Bahnhof A")
    p.add_argument("--km-b", type=float, default=1.0, help="km vom Übergang zu Bahnhof B")
    p.add_argument("--date", type=date.fromisoformat, default=date.today())
    p.add_argument("--hours", type=parse_hours, default=(0, 23), help="z.B. 6-22")
    p.add_argument("--next", action="store_true",
                   help="nur nächste Durchfahrt mit tatsächlicher Zeit: 'HH:MM P' (planmäßig) "
                        "oder 'HH:MM K' (korrigiert)")
    p.add_argument("--till", action="store_true",
                   help="wie --next, aber Minuten bis zur Durchfahrt: 'N P' bzw. 'N K'")
    p.add_argument("--awtrix", metavar="URL",
                   help="mit --till: Ergebnis zusätzlich an AWTRIX senden, z.B. "
                        "http://192.168.20.22/api/v1/apps/pushed/train1")
    p.add_argument("--horizon", type=int, default=120,
                   help="mit --next/--till: so viele Minuten voraus suchen (Standard 120)")
    args = p.parse_args()

    if not (os.environ.get("DB_CLIENT_ID") and os.environ.get("DB_API_KEY")):
        sys.exit("DB_CLIENT_ID und DB_API_KEY setzen")

    if args.next or args.till:
        now = datetime.now(TZ)
        # Rückblick: Züge, die schon (verspätet) abgefahren sind, den Übergang aber noch vor sich haben
        t0 = now - LOOKBACK
        t1 = now + timedelta(minutes=args.horizon)
    else:
        h0, h1 = args.hours
        t0 = datetime(args.date.year, args.date.month, args.date.day, h0, tzinfo=TZ)
        t1 = datetime(args.date.year, args.date.month, args.date.day, h1, tzinfo=TZ) + timedelta(hours=1)
    # Ankünfte etwas länger laden, damit Fahrten kurz vor Fensterende vollständig sind
    t1_arr = t1 + MAX_GAP

    a, b = args.eva_a, args.eva_b
    total = args.km_a + args.km_b
    rows = crossings(board("departures", a, t0, t1), board("arrivals", b, t0, t1_arr),
                     args.km_a / total, "A→B")
    rows += crossings(board("departures", b, t0, t1), board("arrivals", a, t0, t1_arr),
                      args.km_b / total, "B→A")

    # Flügelzüge (mehrere journeyIds, gleiche Zeiten) zusammenfassen
    merged = defaultdict(list)
    for plan, real, d, label in rows:
        merged[(plan, real, d)].append(label)

    if args.next or args.till:
        upcoming = [(real, plan) for (plan, real, _d) in merged if real >= now]
        if not upcoming:
            if args.till and args.awtrix:
                awtrix_push(args.awtrix, "--", COLOR_NONE)
            sys.exit(f"keine Durchfahrt in den nächsten {args.horizon} min")
        real, plan = min(upcoming)
        flag = "K" if to_minute(real) != to_minute(plan) else "P"
        if args.till:
            mins = max(0, math.ceil((real - now).total_seconds() / 60))  # angebrochene Minute zählt voll
            print(f"{mins} {flag}")
            if args.awtrix:
                awtrix_push(args.awtrix, f"{mins} Min", awtrix_color(mins))
        else:
            print(f"{to_minute(real).astimezone(TZ):%H:%M} {flag}")
        return

    na, nb = names.get(a, a), names.get(b, b)
    print(f"A = {na}, B = {nb}, {args.date:%d.%m.%Y}\n")
    for (plan, real, d), labels in sorted(merged.items()):
        delay = round((real - plan).total_seconds() / 60)
        extra = f"  +{delay} min → {real.astimezone(TZ):%H:%M}" if delay > 0 else ""
        print(f"{plan.astimezone(TZ):%H:%M}  {d}  {' + '.join(sorted(set(labels)))}{extra}")


if __name__ == "__main__":
    main()
