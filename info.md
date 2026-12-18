# Venta DNS Auto-Reconnect (HelgeK)

**Independent Home Assistant integration fork for Venta Wi-Fi devices with automatic DHCP IP recovery and optional direct local DNS lookup.**

Based on [Michsior14/ha-venta](https://github.com/Michsior14/ha-venta).
This fork retains the existing `venta` integration domain, entity IDs and device
controls. Do not install both implementations at the same time.

## DNS and automatic IP recovery

1. Install this repository as a custom HACS integration (category Integration).
   If HACS already manages the upstream integration, switch to this fork instead.
2. Restart Home Assistant after the update.
3. Go to Settings → Devices & services → Venta DNS Auto-Reconnect (HelgeK) → Configure.
4. Enter a DNS name (for instance `humidifier-device.fritz.box`) or a fixed IP.
   Use only the host, without a scheme, port or path.
5. Optionally enter the IP address of your local DNS server (e.g. your router).
   Leave it blank to use the Home Assistant system resolver. If a browser can
   resolve a local name but Home Assistant cannot, specify the local DNS server.
6. Save. The resolved IP is checked against the stored Venta device identity.

With a DNS hostname configured, the integration connects only to a numeric IP
address. It checks DNS every 60 seconds, verifies a changed address against the
same device identity, saves the new IP and automatically reloads only that
integration entry. A failed DNS lookup or wrong device identity does not cause
the saved IP to be replaced or trigger a reload. Explicit fixed IPs do not need
DNS checks. DNS caching by the router/server can delay recognition of a change.
The last verified IP is tried on startup if DNS temporarily fails.

No firmware or appliance control logic has been changed by this fork.

---

## Original Venta integration: supported devices and features



This is a custom integration for [Home Assistant](https://www.home-assistant.io/) allowing control over Venta air treatment devices equipped with a Wi-Fi module. It supports devices communicating via Venta protocols v0, v2, and v3.

---

**❗ IMPORTANT: Venta Device Compatibility Notice (Updated April 2025)**

Please be aware that many Venta devices, **especially those manufactured since late 2024** (including potentially older models), are now exclusively using Tuya-based infrastructure.

**These Tuya-based devices are NOT compatible with this `ha-venta` integration.**

It is highly likely that future Venta devices and firmware revisions will continue this trend.

**How to check?** If your device setup relies solely on the "Tuya Smart" / "Smart Life" app and does not involve the older "Venta Control" app or direct local network discovery identifiable by this integration, it's likely Tuya-based.

**If your device uses Tuya:** Please use alternative Home Assistant integrations:
* **Local Control:** [LocalTuya](https://github.com/rospogrigio/localtuya) (Requires retrieving local keys)
* **Cloud Control:** Official [Tuya Integration](https://www.home-assistant.io/integrations/tuya/)

For further discussion on identifying compatible models, see [Discussion #77](https://github.com/Michsior14/ha-venta/discussions/77).

---

## Supported Devices & Protocols

This integration has been tested with the following models based on their underlying Venta communication protocol:

* **Protocol v0:**
    * LP60 / LPH60
    * LW60 / LW60T
    * LW62 / LW62T
    * AP902 / AH902 / AW902
* **Protocol v2:**
    * LW73 / LW74
    * LP73 / LP74
* **Protocol v3:**
    * AS100 / AS150
    * AH510 / AH515 / AH530 / AH535 / AH550 / AH555

*(If your device works and isn't listed, please consider reporting it via a GitHub Issue!)*

## Features

* **Humidifier Control:**
    * Set Fan Speed / Level
    * Set Target Humidity (%)
    * Toggle Auto Mode
    * Toggle Sleep Mode
* **LED Strip Control:** (If applicable to model)
    * Turn On/Off
    * Set Color
    * Set Mode (e.g., cycle)
* **Sensors:**
    * Water Level
    * Current Humidity
    * Current Temperature
    * Service/Cleaning Reminders (Time remaining)
    * Device Status & Errors

### AirSense ECO (AS100) and PRO (AS150)

View your room's air quality in Home Assistant:

* **ECO (AS100):** Temperature, humidity and VOC concentration (ppb).
* **PRO (AS150):** All ECO measurements, plus CO₂, formaldehyde, fine dust (PM1.0, PM2.5 and PM10) and particle counts.
* **LED strip:** Switch it on or off and adjust its brightness on supported devices. The AirSense keeps its familiar air-quality colors.

## Prerequisites

1.  **Device Setup:** Your Venta device must be successfully set up using the appropriate Venta mobile app (potentially the older "Venta Control" app for non-Tuya devices) and connected to your local Wi-Fi network.
2.  **Stable address:** Use a DNS hostname with automatic IP tracking, or reserve a fixed IP address on your router. For local DNS names, optionally configure your router as the DNS server.

## Installation

### Method 1: HACS (Recommended)

1.  Ensure [HACS (Home Assistant Community Store)](https://hacs.xyz/) is installed.
2.  Navigate to HACS -> Integrations.
3.  Open the HACS menu and select **Custom repositories**.
4.  Add `https://github.com/helgek/ha-venta` in category **Integration**.
5.  Select **Venta DNS Auto-Reconnect (HelgeK)** and click **Download**. Do not install the upstream repository alongside this fork.
6.  Restart Home Assistant.

### Method 2: Manual Installation

1.  Download the latest [fork release](https://github.com/helgek/ha-venta/releases), or the [main branch ZIP](https://github.com/helgek/ha-venta/archive/refs/heads/main.zip). Unzip the downloaded file.
3.  Locate the `venta` directory inside the unzipped folder (it should contain files like `manifest.json`, `__init__.py`, etc.).
4.  Copy the entire `venta` directory into your Home Assistant's `<config>/custom_components/` directory. If the `custom_components` directory doesn't exist, create it.
    * Common paths for `<config>`:
        * Home Assistant OS/Supervised: `/config` or `/usr/share/hassio/homeassistant`
        * Home Assistant Core (venv/docker): The directory where your `configuration.yaml` is located.
5.  Restart Home Assistant.

## Configuration

Once installed, the Venta integration can be added via the Home Assistant UI:

1.  Go to **Settings** -> **Devices & Services**.
2.  Click the **+ ADD INTEGRATION** button.
3.  Search for **Venta DNS Auto-Reconnect (HelgeK)** and select it.
4.  Enter the DNS hostname (recommended for changing DHCP addresses) or the fixed IP address. If needed, enter the IP of your local DNS server.
5.  Click **Submit**.

The integration will attempt to connect to the device and automatically add the corresponding entities to Home Assistant.

## Contributing

Contributions are welcome!

### Translations

Help translate the integration into more languages! Translations are managed on [Weblate](https://hosted.weblate.org/engage/ha-venta/), feel free to contribute there.

[![Translation status](https://hosted.weblate.org/widget/ha-venta/svg-badge.svg)](https://hosted.weblate.org/engage/ha-venta/)

English texts live in `custom_components/venta/translations/en.json` and have to be mirrored in `custom_components/venta/strings.json` (a test checks both files are identical).

## Disclaimer

This is a third-party integration developed independently from Venta. Use it at your own risk. The developers are not responsible for any damage or issues caused by using this software.
