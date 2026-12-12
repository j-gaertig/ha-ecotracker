"""Constants for the everHome EcoTracker integration."""

DOMAIN = "ecotracker"

CONF_ADDRESS_CONFLICT = "address_conflict"
CONF_SERIAL = "serial"
DEFAULT_SCAN_INTERVAL = 10
MIN_SCAN_INTERVAL = 1
MAX_SCAN_INTERVAL = 300

# Power values older than this (agePower, ms) are reported as unavailable
STALE_POWER_MS = 120_000
