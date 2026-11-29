# Personal assistant acceptance

Open **Assistant** from the shared command centre. The assistant uses the same account, authorised knowledge, conversation history and briefing endpoints as the enterprise views. Focused mode shows cited excerpts, Conversational mode introduces the retrieved context, and Executive mode presents shorter excerpts and changes the speech cadence. Speech voice choices come from the current browser.

## Voice and interruption

Click **Dictate** to give browser-controlled microphone permission. Review the transcript before sending it. Opt into **Speak replies as passages arrive** to hear the authorised conversation stream. **Interrupt** cancels the stream and browser speech; starting a new dictation also interrupts playback. Accepted turns are saved before streaming, so interruption does not delete the recorded turn. The stream serves local retrieval passages. It does not use full-duplex audio transport or hosted token generation.

The optional **Hey Jarvis** listener works in the foreground tab after explicit activation. The recognized command stays in the message field until the user sends it. There is no background microphone service or OS-wide wake listener. Speech recognition and synthesis may use a browser-managed provider. Use approved synthetic speech for staging and review the browser's privacy controls.

Choose daily briefing or approval alerts in preferences, then explicitly enable spoken updates for the current tab. The daily briefing is eligible after 08:00 in the browser's local time. Pending-approval alerts are generic and follow the existing role-filtered briefing counts. Delivery pauses while hidden or speaking and ends when the view closes.

## Screen consent

**Preview a screen** invokes the browser's display picker with audio disabled. Preview frames stay on the device and are stopped on leaving the view or hiding the tab. The API audits start/stop metadata.

For optional one-frame OCR, first validate the Linux parser setup from the [provisioning checklist](STAGING.md), then enable both `JARVIS_SCREEN_OCR_ENABLED=1` and `JARVIS_DOCUMENT_OCR_ENABLED=1`. The user must separately confirm sending one bounded frame to Jarvis. The frame and text are not persisted by this endpoint or sent to a model. Text appears in the message field for review. A subsequent explicit submission stores it as a conversation prompt. OCR requests are rate-limited and audit only the request metadata.

## Windows companion

Use a non-admin Windows test account and an approved HTTPS staging origin. Set `JARVIS_DESKTOP_ENABLED=1` in isolated staging and restart the app. Run from a trusted checkout:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m windows_companion --origin https://jarvis-staging.davethan.tech --host jarvis-staging.davethan.tech
```

The hostnames shown are configurable examples. Request Calculator or Windows Settings in the web interface, sign in with the same account in the companion, and confirm locally. Requests expire after two minutes. Each request can be claimed once. Declines, claims and client-reported launch outcomes appear in the audit trail. A lost receipt does not trigger another launch. The companion accepts no command strings, remote URLs, file paths, click coordinates or keyboard input. It does not run as a background agent. The server cannot attest that Windows rendered the requested app.

## PWA and verification

Install the PWA through a supporting browser's install menu. Offline mode serves a static reconnect page. The service worker does not cache authenticated API responses, conversation history, screen frames or settings.

On the assigned staging host, use `python -m staging_acceptance --personal` to check the manifest, authenticated preferences and a synthetic conversation stream. Add `--full` for the wider enterprise checks. Then test real microphone consent, speech playback, interruption, a denied and a granted display selection, installed mobile behavior, and a locally approved Windows launch. Chromium CI simulates speech and display input, verifies stream cancellation and offline cache boundaries. Windows CI uses an injected launcher and checks the fixed OS mappings without opening applications.
