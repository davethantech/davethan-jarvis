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
| WF03 · Website availability | `http_status`, an HTTP code or null on connection failure | Connection failure or a code outside 200–399 |
| WF06 · Deployment failure | `outcome`: success, failure, cancelled | Failure |
| WF13 · Backup verification | `outcome`: verified, missing, corrupt, failed | Any result other than verified |
| WF19 · Application errors | `error_count` and `window_minutes` | At least five errors per minute in the supplied window |

Configure a second random secret as `JARVIS_OBSERVATION_WORKER_TOKEN` for **Jarvis observation worker**, and a third random secret as the **Jarvis event sender** Header Auth credential in n8n. Both credentials use the Authorization header with a Bearer value. The isolated source sends normalized JSON to the matching n8n webhook after the workflow is published in the test instance. Give each observation a stable event ID. Send an asset label that is suitable for an administrator to see. The exports authenticate the sender, pin the workflow ID, and retry delivery to Jarvis. Repeated identical events return the existing run. Reusing an ID with different data returns a conflict. The workflow records observations and administrator notifications in history and does not execute follow-up actions.

CI imports the health workflow and both report exports and publishes the four webhook exports in a disposable n8n instance. It uses generated credentials and synthetic events. API tests verify chart periods, outcome classification, history permissions, data validation, duplicate handling and audit entries. The production or staging collectors that generate normalized events and any external notification destinations require separate integration configuration. Fourteen additional business workflows still need dedicated n8n implementations.
