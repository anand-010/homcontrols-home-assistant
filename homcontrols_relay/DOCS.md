# Homcontrols Relay

Use the exact relay address shown in your account. For homes on `homcontrols.cloud`, HTTPS ends on the Azure relay, which can read dashboard traffic. An encrypted FRP connection carries it onward to the app. For homes paired before the move, open your new address through the portal. Existing installations retain their pairing. Always keep Home Assistant authentication enabled.

Use the same Homcontrols account for the gateway and both voice providers. The operator must deploy the voice-enabled portal before pairing. A Homcontrols pilot account has one gateway slot. Keep an existing gateway paired until you are ready to move it.

1. Verify the normal Home Assistant login is enabled. Under **Settings → Apps → Homcontrols Relay → Configuration**, set **Home Assistant port** (`home_assistant_port`) to the HTTP port that Home Assistant listens on internally. Leave **8123** unless you changed the internal port. A router mapping or external HTTPS port does not change this value. Only use a port serving your authenticated Home Assistant dashboard. Save and restart Homcontrols Relay. Changing this setting keeps the current pairing, and the app web UI shows the configured address. HTTPS-only local dashboards are not supported. Do not use trusted-network login bypass for the app network. Home Assistant sees requests from the proxy, so IP bans may affect all remote users.
2. In Home Assistant go to Settings → Voice assistants → Expose. Select one test light. Review all other exposed devices before linking a voice account.
3. Check **Configuration → Exposure**. New installs default to **assist**. Both linked services can control supported devices exposed to Assist, including automatically exposed devices. Review the Assist list first, especially if you want to keep some devices local. Choose **provider** to use separate Alexa and Google Assistant lists, or **disabled** for no voice access. Existing installs keep their saved choice. Save changes and restart the app, check the active mode in the app web UI, then rediscover devices.
4. Start the app and open its web UI. Follow the link to the Homcontrols portal. Sign in, choose **Get Home Assistant pairing code** and confirm the portal password there. Paste the single-use code into this app within ten minutes. Keep it private.
5. Return to the portal and wait for FRPC connected. From a different network open the relay address. Verify the normal Home Assistant login and a live state change. Do not continue through any certificate warning.
6. Link the same Homcontrols user from Google Home or Alexa, approve the prompt and run device discovery. Test an exposed light. Hide it in Home Assistant, then verify the assistant can no longer control it. Repeat discovery after changes.

Basic mode supports on/off for individual lights, switches and fans plus dimming for compatible lights. Expanded devices is optional. Do not expose switches that operate locks, gates or hazardous loads. Discovery is on demand. The local Supervisor credential stays inside the app.

Disconnect providers on the portal or stop this app for immediate local isolation. To move accounts, revoke the old gateway on the portal and remove the old app data before reinstalling. Protect backups as credentials.

## Alexa names

From 0.1.13, Alexa discovery uses the first enabled name in **Settings → Voice assistants → Expose → entity → Aliases**. To use a custom name, turn off the default name and put the preferred alias first. Save, then say “Alexa, discover devices.” Alexa receives one name per device. An existing name edited in the Alexa app may need to be updated there. The separate white controls and remote buttons keep their suffixes. Pairing, device IDs, Google Home names and exposure selections stay unchanged.

The app reads registry entries locally for supported, exposed entities. Only the selected name is sent for Alexa discovery. If the registry lookup is unavailable, the app falls back to the normal display name.

## State updates

From 0.1.11 the app listens to local state changes. For supported shared devices it sends a signed refresh signal to Homcontrols. The signal identifies the home and affected assistants, with no device names or state values. This can reveal when activity occurs. Select Disabled under Exposure and restart to stop it. The relay independently checks each assistant’s current list before sharing state and reachability, including sensor data, climate readings, media inputs and settings when enabled. Background reporting requires separate provider setup and account linking. Ordinary commands and status checks still work without it.

## Expanded devices in 0.1.12

The default stays off. Review Settings → Voice assistants → Expose, especially automatically exposed entities. Turn on **Expanded devices** (`expanded_devices`) only if you want linked providers to see and control these additional devices. The Assist option shares one list with both providers. Choose Provider for separate lists. Check who belongs to each linked smart home before enabling. Save, restart the app and rediscover devices in Alexa. Ask Google to sync your devices. No new gateway pairing is needed.

| Home Assistant entity | Supported features when available |
| --- | --- |
| Light | Power, brightness, color, white temperature and effects |
| RGBW / RGBWW light | Additional White or Cold White and Warm White dimmers. These share their parent’s exposure. |
| Switch, input boolean, remote | Power |
| Fan | Power, speed percentage and presets |
| AC / climate | Single target temperature, current temperature, supported modes and fan options. Power when Core advertises it. Alexa has fewer modes than Google. |
| Blinds, shades, curtains, shutters and awnings | Open, close and position if reported. No garage doors or gates. |
| TV, speaker or receiver | Available power, volume, mute, inputs, surround modes and playback commands |
| Humidifier | Power, target humidity and available modes |
| Vacuum | Start and stop on compatible models |
| Temperature, humidity, motion, occupancy and opening sensors | Read only. A water heater with current temperature is read only. |
| Air quality, CO, CO₂, PM2.5, PM10 and VOC sensors | Google only with compatible units. Never use as a safety alarm. |
| Selected scenes, scripts, buttons, helpers and Android TV remote keys | Additional approval list below |

### RGBW strips

Try “Alexa, set Theatre Strip to red” or “Hey Google, set Theatre Strip to blue”. Pure colors clear the white channels. Ask for “Theatre Strip White at 40 percent” to blend in white. Master brightness still affects the entire strip. The white dimmer represents the channel mix. Turning the last channel off powers off the strip. Independent white adjustment requires the hardware integration to report its raw RGBW or RGBWW channels. If the strip only reports RGB or HS, use ordinary colors. Recheck the color after a command on hardware that normalizes channel values.

### Denon and Android TV

Expose the Denon AVR and Android TV **media_player** entities for media controls. Try “Set Denon volume to 20 percent”, “Mute Denon”, “Switch Denon to Blu-ray” or “Pause Android TV”. Each player must advertise the corresponding operation. Alexa accepts a limited list of input names. For TV navigation also expose its **remote** entity. Name it differently from the media player.

### Extra actions require two approvals

Expose the entity in Home Assistant and add its exact ID to **Allowed actions** (`allowed_actions`). This is an optional list. Only use a remote here if it accepts Android TV key codes. Example options for a home that uses Assist sharing and the default port follow. Keep your own port, exposure setting and entity IDs.

```yaml
home_assistant_port: 8123
exposure: assist
expanded_devices: true
allowed_actions:
  - remote.android_tv
  - scene.movie_night
```

The remote creates scene shortcuts for Home, Back, Up, Down, Left, Right, OK and Play Pause. Try “Activate Android TV Home”. These are scene actions. No arbitrary text, key codes or commands are accepted from the relay. A linked assistant can trigger an approved action, even when it operates other devices that are hidden. Review the complete action before adding it.

- Eligible action IDs include scenes, scripts, buttons, input buttons, automation enable switches, select and input select helpers, and Alexa percentage number helpers with a 0–100 % range.
- Use a dedicated Home Assistant script or scene for a specific benign operation on other equipment. Do not expose scripts or helpers that unlock doors, disarm alarms, open gates, run hazardous loads or take untrusted arguments. No direct locks, camera streams, security controls, groups, valves or generic service execution.
- Remove the action from the list and restart, or hide the parent in Home Assistant. Rediscover after changes. Device state changes are reported separately from discovery. Provider apps may keep older tiles until refreshed. To return to basic coverage turn Expanded devices off, restart and sync both providers.
