<h1 align="center">everHome EcoTracker</h1>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/ecotracker/brand/dark_logo@2x.png">
    <img src="custom_components/ecotracker/brand/logo@2x.png" alt="everHome EcoTracker" height="96">
  </picture>
</p>

<p align="center">Local Home Assistant integration for the everHome EcoTracker energy meter reader.</p>

## Data

- Power (total, per phase, one-minute average). Positive values mean import, negative values mean export.
- Energy import (total, tariff 1, tariff 2)
- Energy export
- Device address, Wi-Fi network, signal strength, reading age

Only values reported by your meter appear. Wi-Fi network, signal strength and reading age are disabled by default. Power readings older than two minutes are marked unavailable without hiding the energy counters.

## Install

Requires Home Assistant 2026.11.0 or newer. Enable **Local HTTP Server** in the everHome app. Home Assistant must be able to reach `http://<address>/v1/json`.

1. In Home Assistant, go to **Settings > Marketplace > Add from link** and enter:

   ```
   j-gaertig/ha-ecotracker
   ```

2. Install the integration and restart Home Assistant.
3. Add the EcoTracker under **Settings > Devices & services**. If it is not discovered, enter its hostname, IP address or local HTTP API URL. A custom port is optional.

## Usage

- Under **Configure**, set the polling interval to 1 to 300 whole seconds (default: 10).
- In the Energy dashboard, use **Energy import** for grid consumption and **Energy export** for return to grid. If using separate tariffs, select their counters instead of the import total to avoid double counting. Home Assistant converts Wh to kWh by default.
- Some devices do not report a serial number. Reserve an IP address in your router if discovery is unavailable. Use **Reconfigure** to change the address without losing entity history.

## Tests

In a Python 3.14 virtual environment, run:

```sh
python -m pip install homeassistant==2026.12.2 pytest pytest-asyncio ruff
python -m pytest
ruff check .
ruff format --check .
```

The tests start isolated Home Assistant instances and simulate the local API. No physical meter is required.

## License

MIT, see [LICENSE](LICENSE).
