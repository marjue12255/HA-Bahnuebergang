# Bahnübergang für Home Assistant

Zeigt an, wann der nächste Zug einen Bahnübergang zwischen zwei benachbarten Bahnhöfen passiert,
mit Echtzeit (Verspätungen) aus der **DB OpenBoards API**. Dazu ein Blueprint, der einen Countdown
auf einer Ulanzi-Uhr mit AWTRIX anzeigt.

Die Durchfahrtszeit wird geschätzt: Abfahrt am einen Bahnhof, Ankunft am anderen, linear
interpoliert über die Abstände zum Übergang. Bei ~1 km Abstand liegt die Schätzung meist innerhalb
von ±1 Minute. Güterzüge sind in der API nicht enthalten.

## Voraussetzungen

- Home Assistant 2026.11 oder neuer
- Application im [DB API Marketplace](https://developers.deutschebahn.com/db-api-marketplace/apis/) mit Abo für
  - **OpenBoards** (Plan „Free“) – Pflicht
  - **OpenStation** – nur für die Bahnhofssuche beim Einrichten (alternativ EVA-Nummern direkt eingeben)

## Installation

**Über den Marketplace:** *Einstellungen → Marketplace → Add from link* →
`marjue12255/HA-Bahnuebergang` eintragen, Typ ggf. *Integration* wählen, installieren, Home Assistant neu starten.

**Manuell:** Ordner `custom_components/bahnuebergang` nach `/config/custom_components/` kopieren und neu starten.

## Einrichtung

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Bahnübergang*

1. Client-ID und API-Key der Application
2. Bahnhof A suchen (oder EVA-Nummer eingeben) und auswählen
3. Bahnhof B ebenso
4. Abstand des Übergangs zu A und B in km, Name

Mehrere Bahnübergänge = mehrere Einträge. Unter *Konfigurieren* lassen sich nachträglich Abstände,
Abfrageintervall (Standard 3 min) und Suchhorizont (Standard 120 min) ändern.

## Sensoren

| Sensor | Wert | Attribute |
|---|---|---|
| Nächste Durchfahrt | Zeitstempel (tatsächliche Zeit) | `planzeit`, `status`, `verspaetung_min`, `richtung`, `zug`, `kommende` (nächste 5) |
| Minuten bis Durchfahrt | Minuten, angebrochene Minute zählt voll | `status` |
| Durchfahrt Status | `P` = planmäßig, `K` = korrigiert | – |

Der Countdown wird alle 15 s neu berechnet, ohne zusätzliche API-Abfragen. Eine API-Abfrage
kostet 4 Requests (Abfahrten/Ankünfte an beiden Bahnhöfen, Fenster bis 4 h); das Limit des
Free-Plans liegt bei 10 Requests/s.

## AWTRIX-Countdown (Blueprint)

1. In der `configuration.yaml` einmalig einen `rest_command` anlegen und HA neu starten:

   ```yaml
   rest_command:
     awtrix_push:
       url: "{{ url }}"
       method: put
       content_type: "application/json"
       payload: '{"text": {{ text | to_json }}, "textColor": {{ color | to_json }}}'
   ```

2. Blueprint importieren:

   [![Blueprint importieren](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fmarjue12255%2FHA-Bahnuebergang%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fbahnuebergang%2Fawtrix_countdown.yaml)

   oder manuell: *Einstellungen → Automationen & Szenen → Blueprints → Blueprint importieren* mit
   `https://github.com/marjue12255/HA-Bahnuebergang/blob/main/blueprints/automation/bahnuebergang/awtrix_countdown.yaml`

3. Automation aus dem Blueprint erstellen: Minuten-Sensor und AWTRIX-URL
   (z. B. `http://192.168.20.22/api/v1/apps/pushed/train1`) auswählen.

Jedem Zeitabschnitt ist eine Farbe zugeordnet; Grenzen und Farben sind in der Automation anpassbar:

| Restzeit | Standardfarbe |
|---|---|
| Abschnitt 1: bis 5 min | Rot `#FF0000` |
| Abschnitt 2: 6–10 min | Gelb `#FFFF00` |
| Abschnitt 3: 11–15 min | Weiß `#FFFFFF` |
| Abschnitt 4: ab 16 min | Grün `#00FF00` |
| `--` kein Zug im Suchzeitraum | Grau `#808080` |
| `?` keine Daten (z. B. DB-API nicht erreichbar) | Magenta `#FF00FF` |

Gesendet wird bei jeder Änderung, beim HA-Start und
zusätzlich alle 5 Minuten (falls die Uhr neu gestartet wurde).

## Kommandozeile

`scripts/` enthält die eigenständigen Python-Skripte (nur Standardbibliothek):

- `bue_durchfahrten.py <EVA_A> <EVA_B> [--next | --till [--awtrix URL]]`
- `eva_suche.py <Name>`

Zugangsdaten über `DB_CLIENT_ID` und `DB_API_KEY`.

## Entwicklung

```bash
pip install pytest-homeassistant-custom-component
pytest
```
