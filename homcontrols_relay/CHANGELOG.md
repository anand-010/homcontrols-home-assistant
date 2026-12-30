# Changelog

## 0.1.13

Alexa discovery uses the first enabled Home Assistant voice alias. Run discovery after updating. Device IDs, pairing, Google Home names and exposure settings stay unchanged.

## 0.1.12

Optional expanded voice devices, color and independent RGBW white controls. Review the exposure list before enabling. Existing installations keep basic sharing.

## 0.1.11

- Watch Home Assistant state changes locally. A signed refresh signal for shared devices lets the relay recheck state and reachability for linked assistants with reporting enabled.
- No changes to pairing, ports or exposure. Selecting Disabled stops the watcher after restart.

## 0.1.10

Choose the internal Home Assistant HTTP port in Configuration and restart the app.
The default remains 8123. The app shows the local address and keeps your pairing,
voice links and exposure settings. Use only your authenticated dashboard port.

## 0.1.9

Recently connected gateways retry sooner during a worker outage. Retries remain
randomized and slow down after two minutes. Expanded dependency notices include
links to the matching Go module sources. Pairing and exposure settings stay intact.

## 0.1.8

New installations default to Assist. Both linked services use the same Assist
exposure list, including automatically exposed devices. Review this list before
linking. The app web UI shows which mode is active. Existing configurations stay
in place. To switch, select assist under Configuration, save and restart the app.

## 0.1.7

Wait briefly for Home Assistant to confirm power and brightness changes before
replying to Alexa or Google Home. Only state checks are retried. Delayed devices
that cannot be confirmed return an error instead of a stale success response.
Existing pairings and voice links are preserved. This update does not enable
automatic reporting of changes made outside these apps.

## 0.1.6

Check the private device certificate daily and renew within 60 days of expiry.
Keep the current pairing and voice links. Requires a renewal-enabled control server.

## 0.1.5

Pin typing_extensions for the Python 3.12 image on ARM64 and AMD64.
This fixes the 0.1.4 dependency installation error and preserves pairing.

## 0.1.4

Pin the Python base image and wheel hashes for both architectures. Include
the app source license and third-party notices. Existing pairing is preserved.

## 0.1.3

Migrate paired gateways to homcontrols.cloud, including the FRP domain, TLS peer,
control address and local listener. The app keeps its device identity and voice links.
Open the dashboard from the portal after the update. Your browser may ask you to
sign in to Home Assistant again on the new address.

## 0.1.2

Use admin.homcontrols.cloud for pairing and homcontrols.cloud for remote dashboards.

## 0.1.1

Open the correct dashboard for both new homcontrols.cloud accounts and existing
relay.homcontrols.com accounts. Existing gateways keep their original pairing.

## 0.1.0

Initial pilot with Supervisor ingress, single-use pairing, HTTPS dashboard access,
WebSocket support and exposure-filtered light, switch and fan controls.
