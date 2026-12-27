# Homcontrols Relay

Use the exact relay address shown in your account. For homes on `homcontrols.cloud`, HTTPS ends on the Azure relay, which can read dashboard traffic. An encrypted FRP connection carries it onward to the app. For homes paired before the move, open your new address through the portal. Existing installations retain their pairing. Always keep Home Assistant authentication enabled.

Use the same Homcontrols account for the gateway and both voice providers. The operator must deploy the voice-enabled portal before pairing. A Homcontrols pilot account has one gateway slot. Keep an existing gateway paired until you are ready to move it.

1. Verify the normal Home Assistant login is enabled. Under **Settings → Apps → Homcontrols Relay → Configuration**, set **Home Assistant port** (`home_assistant_port`) to the HTTP port that Home Assistant listens on internally. Leave **8123** unless you changed the internal port. A router mapping or external HTTPS port does not change this value. Only use a port serving your authenticated Home Assistant dashboard. Save and restart Homcontrols Relay. Changing this setting keeps the current pairing, and the app web UI shows the configured address. HTTPS-only local dashboards are not supported. Do not use trusted-network login bypass for the app network. Home Assistant sees requests from the proxy, so IP bans may affect all remote users.
2. In Home Assistant go to Settings → Voice assistants → Expose. Select one test light. Review all other exposed devices before linking a voice account.
3. Check **Configuration → Exposure**. New installs default to **assist**. Both linked services can control supported devices exposed to Assist, including automatically exposed devices. Review the Assist list first, especially if you want to keep some devices local. Choose **provider** to use separate Alexa and Google Assistant lists, or **disabled** for no voice access. Existing installs keep their saved choice. Save changes and restart the app, check the active mode in the app web UI, then rediscover devices.
4. Start the app and open its web UI. Follow the link to the Homcontrols portal. Sign in, choose **Get Home Assistant pairing code** and confirm the portal password there. Paste the single-use code into this app within ten minutes. Keep it private.
5. Return to the portal and wait for FRPC connected. From a different network open the relay address. Verify the normal Home Assistant login and a live state change. Do not continue through any certificate warning.
6. Link the same Homcontrols user from Google Home or Alexa, approve the prompt and run device discovery. Test an exposed light. Hide it in Home Assistant, then verify the assistant can no longer control it. Repeat discovery after changes.

The app supports on/off for individual lights, switches and fans plus dimming for compatible lights. Other device types and groups are excluded. Do not expose switches that operate locks, gates or hazardous loads. Discovery is on demand. The local Supervisor credential stays inside the app.

Disconnect providers on the portal or stop this app for immediate local isolation. To move accounts, revoke the old gateway on the portal and remove the old app data before reinstalling. Protect backups as credentials.

## State updates

From 0.1.11 the app listens to local state changes. For shared lights, switches and fans it sends a signed refresh signal to Homcontrols. The signal identifies the home and affected assistants, with no device names or state values. This can reveal when activity occurs. Select Disabled under Exposure and restart to stop it. The relay independently checks each assistant’s current list before sharing power, brightness and reachability. Background reporting requires separate provider setup and account linking. Ordinary commands and status checks still work without it.
