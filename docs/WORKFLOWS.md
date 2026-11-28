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

The `n8n-health` CI job imports and manually executes the health workflow and both report exports against a disposable Jarvis database with a generated credential. API tests cover authentication, report boundaries, report history access and duplicate requests. The other 18 business workflows still have local review definitions in Jarvis and need dedicated n8n implementations.
