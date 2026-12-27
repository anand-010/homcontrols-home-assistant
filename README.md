# Homcontrols Relay for Home Assistant

[![Add this repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fanand-010%2Fhomcontrols-home-assistant)

**Developer preview** for Home Assistant OS with Supervisor. The app combines a remote
HTTPS dashboard and selected voice devices in a single outbound relay tunnel. Pairing
requires an active account on a voice-enabled Homcontrols portal. Availability of
Alexa and Google Home linking depends on the operator's pilot configuration.

## Install

1. Open the button above or use Settings → Apps → Install app → ⋮ → Repositories.
2. Add `https://github.com/anand-010/homcontrols-home-assistant` and select **Homcontrols Relay**.
3. Install the app. The first installation builds locally and requires internet access.
4. Review the [pairing and exposure guide](homcontrols_relay/DOCS.md) before starting.

The app supports amd64 and aarch64. Set the internal Home Assistant HTTP port in
**Configuration → Home Assistant port** (default 8123). Save and restart the app. Keep Home Assistant login enabled. Do not use a trusted
network login bypass for the app. Each account has one gateway slot. Never publish
your pairing code, device credentials or backup files.

**Voice sharing** defaults to **assist** for new installations. Linked Alexa and
Google Home accounts can control supported devices on the Home Assistant Assist
list. Check automatically exposed devices too. Choose **provider** for independent
lists or **disabled** for dashboard access only.

## Verify a release

For 0.1.10 the public PEM SHA-256 is
`65ff3b3503b69b1aee136dc536725ad48be127405cbd052c5e6fbfad0d5de7e4`.
Check the pin against your separately saved copy. Run `python -I verify_release.py`
in the app folder with OpenSSL 3 installed. Review the Dockerfile before building.
The image build verifies its copied payload before installing Python dependencies.
Repository access alone cannot establish the identity of a new signing key.

## Permissions

Home Assistant API access lets the app read the local exposure lists and entity states
and call supported services. The Supervisor credential stays on the home server.
Use **disabled** to turn off voice discovery and control. The dashboard still requires
normal Home Assistant authentication. Stop the app to disconnect the local tunnel.

The build verifies the downloaded [FRP](https://github.com/fatedier/frp) and
[Caddy](https://github.com/caddyserver/caddy) releases against pinned SHA-256 checksums.
The original app source is licensed under [Apache 2.0](LICENSE). Third-party
software retains its own terms. See the [notices](homcontrols_relay/THIRD-PARTY-NOTICES.txt).
This grant excludes brand marks, logos and the hosted relay service.

This repository contains the app only. It does not include a relay server.
