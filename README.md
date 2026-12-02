<h1 align="center">everHome EcoTracker</h1>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/ecotracker/brand/dark_logo@2x.png">
    <img src="custom_components/ecotracker/brand/logo@2x.png" alt="everHome EcoTracker" height="96">
  </picture>
</p>

<p align="center">Local Home Assistant integration for the everHome EcoTracker energy meter reader.</p>

## Data

- Power (total, per phase, average)
- Energy import (total, tariff 1, tariff 2)
- Energy export
- IP address, Wi-Fi network, signal strength, reading age

Which values appear depends on your meter.

## Install

1. In Home Assistant, go to **Settings > Marketplace > Add from link** and enter:

   ```
   j-gaertig/ha-ecotracker
   ```

2. Install the integration and restart Home Assistant.
3. Add the EcoTracker under **Settings > Devices & services**. It is usually discovered automatically, otherwise enter its IP address.

## License

MIT, see [LICENSE](LICENSE).
