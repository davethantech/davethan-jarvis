# n8n business workflows

| Export | Schedule (UTC) | Output |
|---|---|---|
| WF01 · Daily executive briefing | Every day at 08:00 | Prior day's new applications, repositories, projects and incidents, grouped by current status |
| WF15 · Weekly management report | Monday at 08:00 | Prior Monday-to-Monday period's new applications, projects, sales and finance records, grouped by current status |

Both workflows can also be run manually from n8n. Reports are based on local Jarvis records. Successful runs create a notification and a report in the administrator-only **Workflow History** page. They also produce an audit event. The service response contains a run ID and status. Report contents stay in Jarvis.

## Disposable setup

1. Generate a random ASCII token of at least 32 characters and pass it to the isolated Jarvis process as `JARVIS_REPORT_WORKER_TOKEN`.
2. In an isolated n8n instance, create a Header Auth credential named **Jarvis report worker**. Set the header name to `Authorization` and its value to `Bearer <token>`. Store the token in n8n's credential store.
3. Import the exports from `workflows/`, choose that credential in **Generate report**, and configure the isolated Jarvis URL if n8n and Jarvis do not share a host network. For connections beyond loopback, use HTTPS.
4. Run the workflow manually to check the output. The JSON exports are inactive. Publish in the test instance only if you want to verify the schedule.

The HTTP node attempts each request up to three times. A retry in the same reporting period returns the existing run ID. Failure details are available in n8n execution history. General error routing and delivery to email or chat are outstanding.

## Monitoring events

| Export | Incoming fields in addition to `event_id` and `asset` | Notification rule |
|---|---|---|
| WF02 · Infrastructure health | `state`: healthy, degraded, unreachable | Degraded or unreachable |
| WF03 · Website availability | `http_status`, an HTTP code or null on connection failure | Connection failure or a code outside 200–399 |
| WF04 · TLS expiry | `days_remaining` | 30 days or fewer |
| WF05 · GitHub activity | `commits`, `pull_requests` | At least one item |
| WF06 · Deployment failure | `outcome`: success, failure, cancelled | Failure |
| WF07 · Email classification | `subject` | Classify into security, support, finance, sales or general. Jarvis omits the subject from history |
| WF08 · Customer enquiry | `topic`: sales, billing, support, general | Route to the corresponding queue label |
| WF09 · Sales follow-up | `days_remaining`, `completed` | Open and due within one day or overdue |
| WF10 · Proposal preparation | Record reference in `asset` | Create preparation checklist and approval request |
| WF11 · Support ticket classification | `impact`: one_user, multiple_users, service_down. `topic`: access, billing, technical, general | Set urgency and route |
| WF12 · Project deadline | `days_remaining`, `completed` | Open and due within seven days or overdue |
| WF13 · Backup verification | `outcome`: verified, missing, corrupt, failed | Any result other than verified |
| WF14 · Subscription renewal | `days_remaining`, `completed` | Open and due within 30 days or overdue |
| WF16 · Security incident | `severity`: low, medium, high, critical | Medium or higher |
| WF17 · Employee onboarding | Record reference in `asset` | Create onboarding checklist and approval request |
| WF18 · Customer onboarding | Record reference in `asset` | Create onboarding checklist and approval request |
| WF19 · Application errors | `error_count` and `window_minutes` | At least five errors per minute in the supplied window |
| WF20 · Knowledge update | Record reference in `asset` | Create content review checklist and approval request |

Configure a second random secret as `JARVIS_OBSERVATION_WORKER_TOKEN` for **Jarvis observation worker**, and a third random secret as the **Jarvis event sender** Header Auth credential in n8n. Both credentials use the Authorization header with a Bearer value. The isolated source sends normalized JSON to the matching n8n webhook after the workflow is published in the test instance. Give each observation a stable event ID. Send an asset label that is suitable for an administrator to see. The exports authenticate the sender, pin the workflow ID, and retry delivery to Jarvis. Repeated identical events return the existing run. Reusing an ID with different data returns a conflict. The workflow records observations and administrator notifications in history and does not execute follow-up actions.

CI imports the health workflow and both report exports and publishes all 18 webhook exports in a disposable n8n instance. It uses generated credentials and synthetic events. API tests verify report periods, classification, history permissions, validation, duplicate handling and audit entries. Workflow approvals are visible to administrators and record a human decision. The approval decision itself does not apply the proposed change.

The observation workflows accept pushed events. Run daily polling sources and reminder scans on the upstream collector's schedule. Provider-side verification and the selection of notification destinations remain open.

The disposable timer test accelerates copies of WF01 and WF15 to five seconds and verifies that each schedule creates exactly one run for its period. Deployed exports retain their regular UTC schedules.

Run `python -m workflow_collectors SOURCE` with `website` (WF03), `tls` (WF04), `github` (WF05), `github-ci` (WF06), or `mail` (WF07). For the other 13 event workflows, export a configuration object from [the source examples](../deploy/workflow-sources.example.json), set the provider's HTTPS URL and paths, then run `python -m workflow_collectors /etc/jarvis-staging/sources/WFXX.json --provider-file`.

The provider adapter reads one bounded JSON page (100 items and 256 KB maximum), maps dot-separated object fields, validates the resulting workflow schema, and forwards only allowlisted fields. Supply stable record IDs and revisions. Deadline events also deduplicate by UTC day. Expose a current, bounded feed or filtered view if the provider paginates. Use a dedicated read-only token per source and distinct source names. Generic feeds, native collectors and delivery have mock coverage. The 13 mapped fixture events are also sent through actual disposable n8n to Jarvis. A feed requiring distinct authentication, pagination or transformations may still need a provider-specific wrapper.

Enable `JARVIS_COLLECTORS_ENABLED` and supply `JARVIS_COLLECTOR_N8N_URL`, `JARVIS_COLLECTOR_N8N_HOST` and `JARVIS_COLLECTOR_N8N_TOKEN`. Built-in HTTPS probes also use `JARVIS_COLLECTOR_MONITOR_URL` and `JARVIS_COLLECTOR_MONITOR_HOST`. IMAP uses `JARVIS_COLLECTOR_MAILBOX_ID`. Private GitHub CI needs Actions read access. Observations use stable IDs, transient delivery retries and an authenticated per-minute ingress limit. Jarvis audits accepted runs without retaining unrelated provider fields.

With both relay and workflow delivery enabled, the transactional outbox sends workflow code and run ID only. Configure `JARVIS_NOTIFICATION_RELAY_URL`, `JARVIS_NOTIFICATION_RELAY_HOST`, `JARVIS_NOTIFICATION_RELAY_TOKEN` and a unique `JARVIS_NOTIFICATION_INSTANCE`. The receiver must honor the Idempotency-Key header and return that value as `idempotency_key`. The optional delivery timer dispatches retries. The same relay supports a separately approved notice action at `/api/approval-actions/notification`. This path accepts a fixed notice category and no request-supplied destination. Queue degradation is visible to administrators at `/api/operations/queue-health`.
