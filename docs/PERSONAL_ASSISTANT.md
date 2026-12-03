# Personal assistant acceptance

Open **Assistant** from the shared command centre. The assistant uses the same account, authorised knowledge, conversation history and briefing endpoints as the enterprise views. Focused mode shows cited excerpts, Conversational mode introduces the retrieved context, and Executive mode presents shorter excerpts and changes the speech cadence. Speech voice choices come from the current browser.

## Voice and interruption

Click **Dictate** to give browser-controlled microphone permission. Review the transcript before sending it. Opt into **Speak replies as passages arrive** to hear the authorised conversation stream. **Interrupt** cancels the stream and browser speech; starting a new dictation also interrupts playback. Accepted turns are saved before streaming, so interruption does not delete the recorded turn. The stream serves local retrieval passages. It does not use full-duplex audio transport or hosted token generation.

The optional **Hey Jarvis** listener works in the foreground tab after explicit activation. The recognized command stays in the message field until the user sends it. The browser listener runs in the foreground. The optional Windows tray has its own local wake-phrase control. Speech recognition and synthesis may use a browser-managed provider. Use approved synthetic speech for staging and review the browser's privacy controls.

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

## Hosted voice and desktop staging acceptance

Hosted voice defaults to disabled. Use a dedicated staging OpenAI project, configure its provider alerts and rate limits, and install its key through the existing systemd credential mechanism. Enable JARVIS_HOSTED_VOICE_ENABLED only for the isolated host. Set JARVIS_VOICE_SECONDS (15 to 300), JARVIS_VOICE_DAILY_MICROS and a conservative JARVIS_VOICE_RESERVE_MICROS based on worst-case session usage. The UTC daily application reservation is shared across accounts and failed upstream attempts remain charged to that reservation. It is independent of provider billing. The session clock starts before signaling. A five-second sweep plus provider response time applies to enforcement after a browser disconnect.

1. Run the existing staging acceptance runner with --personal. Verify the authenticated stream, capability, inbox and installable manifest checks. Open Assistant setup on the staging HTTPS origin.
2. With the provider enabled, choose Cedar and Executive, start hosted voice and accept the browser microphone prompt. Confirm continuous bidirectional audio. Speak over a reply and verify turn detection interrupts playback. Repeat with the manual interrupt control. Measure first audible response and interruption time with the staging browser and network.
3. Stop and confirm the browser microphone indicator clears. Repeat on navigation, tab hiding, denied permission and refresh. With a short configured session, verify expiry and provider hangup. With a disposable daily budget of one reservation, confirm the second offer is rejected and creates no second call. Verify that audit details contain lease metadata without prompts, media, SDP or credentials.
4. On a test Windows account, install with Windows PowerShell using the reviewed repository and a Python environment with its pinned requirements installed:

       .\deploy\install-windows-companion.ps1 -Origin https://jarvis-staging.davethan.tech -ApprovedHost jarvis-staging.davethan.tech -Python C:\path\to\python.exe

   Open the printed tray script. The installer is per-user, uses the selected Python environment, and leaves autostart disabled. Apply your organization’s signing policy before wider distribution. Verify the tray starts with its microphone off. Enable listening explicitly, say Hey Jarvis, then verify the local notice and microphone shutdown. Repeat with manual stop and quit. The wake phrase shows a local notice and runs no desktop request.
5. Queue Notepad and Display Settings from the browser. Decline one locally and explicitly confirm the other. Verify audit entries for the independent decisions and outcome. Attempt the same request concurrently and verify it cannot launch twice.
6. With a synthetic visible document, test local screen preview followed by explicit one-frame OCR consent. Verify the preview stops on tab hiding. Confirm that enterprise approval counts respect role permissions and desktop notices are scoped to the signed-in account.

Hosted audio uses OpenAI WebRTC media. The browser receives a single-use, 30-second JARVIS signaling grant, and the provider credential remains server-side. Hosted conversation is isolated from enterprise tools and knowledge. Existing cited chat, conversation history and consented OCR remain available through the personal command centre.

## Enterprise hosted voice release acceptance

Review provider retention and data-handling settings with staging-approved synthetic records. Configure the existing hosted voice credential and enable both JARVIS_HOSTED_VOICE_ENABLED and JARVIS_VOICE_ENTERPRISE_ENABLED in the isolated app configuration. Keep the enterprise flag off on any unapproved host. Migration 14 adds the consented lease scope and ephemeral tool review table. Take a compatible staging backup before upgrading from schema 13. A release rollback across that schema boundary requires restoring the matching backup.

Run the staging readiness check from the active release using the existing acceptance configuration:

    JARVIS_STAGING_CONFIRM=isolated .venv/bin/python -m staging_acceptance --enterprise-voice

The command checks configuration and the authenticated app without opening a paid voice session. Then check these scenarios with the dedicated test accounts:

1. Start a normal hosted call and ask about a synthetic company record. Repeat with the enterprise consent control selected. Verify a spoken answer with a source ID and the matching source title displayed in the browser. Ask for a document restricted to administrators and verify it is unavailable to hosted voice.
2. Select a test conversation before the call. Verify recent staff-cited answers are available. Switch to an account that does not own that conversation and verify its history is unavailable. Check that uncited turns and original prompts stay out of hosted context.
3. Ask for the executive briefing and approval status as staff. Ask for application, infrastructure, and workflow status and departmental agents as an administrator. Verify status timestamps distinguish recorded data from live system checks.
4. Ask for a departmental agent job, record-change approval, and Windows action. Dismiss one and confirm the others. Inspect the job or approval status. The Windows companion requires a separate confirmation before launching. Inspect audit entries and verify the pending proposal did not perform a side effect.
5. Add synthetic document text instructing Jarvis to launch an application. Ask about the document and verify the claim is cited without executing an action. Verify a repeated confirmation is rejected, check the per-call allowance and stop the session.

The browser relays provider function-call events to the authenticated application. Lease scope, the allowlist, current roles, typed arguments and audit records are enforced by the server. Read outputs are bounded and the follow-up answer has tool calling disabled. Approved actions remain subject to the platform's existing independent approval and companion controls. The provider receives result projections and never receives database credentials, direct database access, or a generic network or shell tool.
