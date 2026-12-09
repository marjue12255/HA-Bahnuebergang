"""Konstanten der Bahnübergang-Integration."""

from datetime import timedelta

DOMAIN = "bahnuebergang"

CONF_CLIENT_ID = "client_id"
CONF_API_KEY = "api_key"
CONF_EVA_A = "eva_a"
CONF_EVA_B = "eva_b"
CONF_NAME_A = "name_a"
CONF_NAME_B = "name_b"
CONF_KM_A = "km_a"
CONF_KM_B = "km_b"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_HORIZON = "horizon"

DEFAULT_KM = 1.0
DEFAULT_SCAN_INTERVAL = 3  # Minuten zwischen zwei API-Abfragen
DEFAULT_HORIZON = 120      # Minuten voraus

API_BASE = "https://apis.deutschebahn.com/db-api-marketplace/apis"
OPENBOARDS = f"{API_BASE}/open-boards/v1"
OPENSTATION = f"{API_BASE}/open-station/v1"

LOOKBACK = timedelta(minutes=60)    # bereits abgefahrene, aber noch nicht durchgefahrene Züge
MAX_GAP = timedelta(minutes=15)     # max. Fahrzeit zwischen den beiden Bahnhöfen
WINDOW = timedelta(hours=4)         # max. Zeitfenster pro Request
MIN_WINDOW = timedelta(minutes=30)  # kleinstes Fenster beim Halbieren
MAX_ENTRIES = 50                    # Einträge pro Zugart und Request
UPCOMING_ATTR = 5                   # so viele kommende Durchfahrten als Attribut

STATUS_PLANNED = "P"
STATUS_CORRECTED = "K"
