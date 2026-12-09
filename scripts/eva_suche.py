#!/usr/bin/env python3
"""
Sucht Bahnhöfe/Haltestellen nach Namen und gibt die EVA-Nummer aus.
Datenquelle: DB OpenStation API (DB API Marketplace, Application muss
"OpenStation" abonniert haben). Die Antwort kommt im NeTEx-XML-Format.

Umgebung:
  export DB_CLIENT_ID=...  DB_API_KEY=...

Beispiel:
  ./eva_suche.py Coburg
  ./eva_suche.py "Rödental" --limit 20
  ./eva_suche.py Coburg --raw > coburg.xml   # Roh-XML zum Nachsehen
"""
import argparse
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-station/v1"


def local(tag):
    return tag.rsplit("}", 1)[-1]  # Namespace entfernen


def child(el, name):
    return next((c for c in el if local(c.tag) == name), None)


def find_all(el, name):
    return [c for c in el.iter() if local(c.tag) == name]


def text_of(el, name):
    c = child(el, name)
    return c.text.strip() if c is not None and c.text else None


def search(name, limit):
    q = urllib.parse.urlencode({"stopPlaceName": name, "limit": limit})
    req = urllib.request.Request(
        f"{BASE}/netex?{q}",
        headers={
            "DB-Client-Id": os.environ["DB_CLIENT_ID"],
            "DB-Api-Key": os.environ["DB_API_KEY"],
            "Accept": "application/xml",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace").strip()
        hint = ""
        if e.code in (401, 403):
            hint = "\nHinweis: Ist die Application für 'OpenStation' abonniert?"
        sys.exit(f"HTTP {e.code}\n{msg}{hint}")


def parse(xml_bytes):
    root = ET.fromstring(xml_bytes)
    rows = []
    for sp in find_all(root, "StopPlace"):
        eva = None
        for kv in find_all(sp, "KeyValue"):
            if (text_of(kv, "Key") or "").upper() == "EVA":
                eva = text_of(kv, "Value")
                break
        if not eva:
            continue
        name = text_of(sp, "Name") or "?"
        lat = lon = None
        for loc in find_all(sp, "Location"):
            lat, lon = text_of(loc, "Latitude"), text_of(loc, "Longitude")
            if lat and lon:
                break
        stada = None
        for pc in find_all(sp, "PrivateCode"):
            if "stada" in (pc.get("type") or "") and pc.text:
                stada = pc.text.strip()
                break
        rows.append((eva, name, stada, lat, lon))
    # gleiche EVA nur einmal (verschachtelte StopPlaces)
    seen, out = set(), []
    for r in rows:
        if r[0] not in seen:
            seen.add(r[0])
            out.append(r)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("name", help="Name oder Namensteil des Bahnhofs")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--raw", action="store_true", help="Roh-XML ausgeben")
    args = p.parse_args()

    if not (os.environ.get("DB_CLIENT_ID") and os.environ.get("DB_API_KEY")):
        sys.exit("DB_CLIENT_ID und DB_API_KEY setzen")

    data = search(args.name, args.limit)
    if args.raw:
        sys.stdout.buffer.write(data)
        return

    rows = parse(data)
    if not rows:
        sys.exit("Keine Treffer (mit --raw die Antwort prüfen)")
    print(f"{'EVA':<9} {'Stada':<6} {'Lat':<10} {'Lon':<10} Name")
    for eva, name, stada, lat, lon in rows:
        print(f"{eva:<9} {stada or '':<6} {lat or '':<10} {lon or '':<10} {name}")


if __name__ == "__main__":
    main()
