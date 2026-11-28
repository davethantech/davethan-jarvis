# Isolated provider verification

Use a disposable database, an isolated n8n instance, fictional records and dedicated test accounts. Keep the feature flags off unless their specific test is underway. Configure secrets through the application's process environment and n8n's credential store.

| Integration | Isolated configuration and test evidence | Remaining external verification |
|---|---|---|
| PostgreSQL and pgvector | CI provisions a disposable PostgreSQL 16 instance and runs real migrations and API requests with fixture embeddings | Capacity, migration rehearsal, backups and restore against representative non-production data |
| n8n | CI imports 20 inactive exports, manually runs both report exports, publishes the 18 event exports inside its own instance, and delivers synthetic observations with generated secrets | Real event publishers and schedule operation, source-specific authentication, external notifications and production-scale retries |
| GitHub activity | Set `JARVIS_GITHUB_ACTIVITY_ENABLED=1`, `JARVIS_GITHUB_ACTIVITY_REPO` and an optional fine-grained read-only `JARVIS_GITHUB_ACTIVITY_TOKEN` for one test repository. The adapter reports recent default-branch commits and new pull requests with completeness flags. The HTTP transport test exercises pagination and data minimization. | Verify access and search behavior on an isolated repository. Connecting this collector to a scheduled WF05 sender remains separate |
| Google sign-in | Create a test OAuth client and Workspace domain with a test HTTPS callback URL. Set client ID, client secret, allowed domain and redirect URI as listed in `.env.example`. Tests simulate the token exchange and validated claims. | Live consent, PKCE, issuer-key retrieval, domain restrictions and tenant policy |
| Hostinger mail | Use a dedicated test mailbox and `MAIL_USERNAME` / `MAIL_PASSWORD`. A simulated IMAP session verifies TLS checks, read-only mailbox selection and header-only PEEK retrieval. Use synthetic subjects for WF07. | Provider connectivity, collector-to-n8n routing, retention and alert delivery |
| Hosted model and embeddings | Use an isolated API project and spending cap with `OPENAI_API_KEY`, the selected model and any needed embedding model. Mock tests use deterministic embeddings and structured model choices; the browser checks the disabled-provider path. | Live model schema support, timeouts, costs, model refusal behavior and tenant data policy |
| CRM, service desk, HR, projects, backup, TLS and monitoring | Event contracts and synthetic webhook fixtures in [Workflows](WORKFLOWS.md). Each real source must supply its test endpoint, access token or webhook authentication, and route normalization. | Provider-specific source adapters and disposable contract environments. Test recipients or mock notification destinations are needed before external delivery |

## Manual voice check

1. Run the test instance on loopback or HTTPS. Use a clean browser profile and an approved synthetic phrase. Confirm the browser's speech processing policy before using a real microphone.
2. Open **Conversations**, create a thread, and send an initial prompt against a synthetic document. Click **Dictate prompt** and speak a follow-up. Check the transcript and confirm that the server receives it only after **Send**. Repeat after reopening the conversation.
3. Click **Read response aloud**. Check intelligibility and verify that the browser reads the response associated with the latest turn.
4. Deny microphone permission, then repeat with the microphone disconnected. Verify that the UI reports an error or allows manual entry.
5. In an administrator session, dictate an agent prompt. Verify that dictation alone creates no task. With an approved test model, manually run the task and verify that requests for a review stop at the human checkpoint. Submit a test review manually and confirm that a separate authorized reviewer is required.
6. Sign in as an employee and verify that agent and workflow controls remain hidden and protected by the API.

The Playwright acceptance check runs Chromium against a disposable Jarvis server and substitutes the speech-recognition and speech-synthesis browser interfaces. Actual microphone behavior, browser-provider compatibility and audio quality require the manual test.
