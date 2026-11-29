# DAVETHAN JARVIS live staging acceptance

Use the [staging deployment runbook](STAGING_RUNBOOK.md) and the frozen application SHA stated there. Complete this checklist in the private change record with synthetic data. Record each item as Pass, Fail, Blocked or Not Applicable with the release SHA, test role/device, timestamp, evidence and owner. A deferred item requires service-owner and security sign-off. Disposable CI is supporting evidence. The assigned host and live integrations require their own results. [Requirements traceability](REQUIREMENTS.md) · [Release candidate CI](https://github.com/davethantech/davethan-jarvis/actions/runs/46252746427)

## Infrastructure, access and security

- [ ] Verify assigned VM capacity, encrypted disks, clock sync, Nginx and systemd, restricted SSH/HTTPS, loopback-only backends and a clean preflight. Confirm DNS, SANs, chain and expiration for both hosts from authorized networks. Verify renewal and expiry alerts.
- [ ] Verify PostgreSQL 16, vector extension, migration 14 and restricted credentials. Confirm alternate Host, cross-database connect, copied session and cross-instance secrets fail. Use separate approved staging instances for the isolation test.
- [ ] Exercise administrator, leadership and employee sign-in, permission views and matching API denials. Verify login throttle, CSRF rejection, cookie security and expiry, logout, account disablement and role revocation. Confirm restricted sales, finance, HR and support records stay scoped.
- [ ] For Workspace SSO, test successful callback and denial for wrong domain, invalid callback state and unmatched identity. Verify normal logout and fallback for authorized test accounts.
- [ ] Inspect app and Docker dependency scans, installed packages, credential directory permissions, systemd sandboxing, parser namespaces, browser security headers and backup access controls. Verify secrets stay out of Git, journals, proxies, workflow history and telemetry.
- [ ] Rotate one provider credential with overlapping validity, verify the replacement under the actual systemd unit, revoke the old credential and document recovery. Verify audit signing, independent checkpoints, key rotation continuity and historical verification. Confirm off-host archival, encryption, immutable COMPLIANCE retention and stale archive alerts.

## Enterprise intelligence and governance

- [ ] Exercise the enterprise command centre, role-filtered dashboard, records, integrations and health history. Add and update synthetic records with an administrator and verify staff read visibility and deny unauthorized writes.
- [ ] Ingest text, PDF, scanned PDF, DOCX and staging-approved binary examples. Verify extracted and OCR text, private defaults, bulk resume and duplicate handling, reindex and current source restrictions. Run malformed, oversized and parser-limit fixtures and verify safe failure and audit metadata.
- [ ] Retrieve authorized passages with citations using local and pgvector modes. Check permissions after document visibility changes. When approved, check hosted RAG citation/fallback behavior. Save, reopen and continue a conversation. Verify that another user cannot read it and that historical answers with revoked sources are withheld.
- [ ] Verify executive briefing contents and timestamps against synthetic source records. Verify login roles and confidential counts for summaries, notifications and dashboards.
- [ ] Run departmental agents under a supervised staging worker. Test service kill/restart, lease recovery, duplicate prevention, retries, budgets, tool restrictions, ownership and current permissions on result delivery. Attempt an instruction embedded in a tool result. Verify agent actions remain governed.
- [ ] Submit, independently approve and apply a synthetic record status transition; verify self-approval, replay and changed-role rejection. Test the optional fixed notification relay and failed-delivery retry through the governed approval path. Confirm audit and delivery receipt.
- [ ] Verify configured read-only providers with staging credentials: Workspace, GitHub repo and Actions, Hostinger IMAP, n8n API, model, embeddings, and the event sources below. Force an expired or denied credential and confirm failure is visible without leaking secrets.
- [ ] Test operations health for workers, expired leases, failed notifications, outages, stale archive and backup markers, TLS expiry and application monitoring. Confirm alert routes reach only approved staging destinations.

## All 20 n8n workflows

For each row, attach an n8n execution ID and corresponding Jarvis audit/run reference. Test authenticated delivery, unauthorized rejection, transient retry, duplicate ID, conflicting replay, rate limit, expected classification, and the configured approval or notification behavior where applicable. Use normal staging schedules for final acceptance. Test the five built-in collector paths and all thirteen independently configured mapped feeds against their approved staging providers.

| Check | Expected result |
|---|---|
| [ ] WF01 Daily executive briefing | One report per UTC day and correct prior-day counts. |
| [ ] WF02 Infrastructure health | Degraded and unreachable alert. Healthy is recorded without an alert. |
| [ ] WF03 Website availability | Failed connection or adverse status alerts. |
| [ ] WF04 TLS expiry | Alert at 30 days or fewer. |
| [ ] WF05 GitHub activity | Correct commit and pull-request counts and activity alert. |
| [ ] WF06 Deployment failure | Synthetic failure alerts. Successful run is recorded. |
| [ ] WF07 Email classification | Correct category and no raw subject in history. |
| [ ] WF08 Customer enquiry | Correct routing label. |
| [ ] WF09 Sales follow-up | Due or overdue open item alerts. Completed item does not alert. |
| [ ] WF10 Proposal preparation | Checklist and pending approval, with no external write. |
| [ ] WF11 Support ticket | Correct impact and topic classification. |
| [ ] WF12 Project deadline | Alert for an open item due within seven days. |
| [ ] WF13 Backup verification | Missing, corrupt or failed backup alerts. |
| [ ] WF14 Subscription renewal | Alert for an open renewal due within 30 days. |
| [ ] WF15 Weekly management report | One report per Monday UTC period with correct totals. |
| [ ] WF16 Security incident | Medium or higher severity alerts. |
| [ ] WF17 Employee onboarding | Checklist and pending approval, with no account creation. |
| [ ] WF18 Customer onboarding | Checklist and pending approval, with no external write. |
| [ ] WF19 Application errors | Alert at the configured five-per-minute threshold. |
| [ ] WF20 Knowledge update | Content review checklist and pending approval. |

## Personal assistant, voice and devices

- [ ] Complete first-run setup on desktop and mobile. Check assisted navigation, keyboard controls, focus, readable status, responsive layout and reduced motion. Verify preferences are scoped to the account.
- [ ] Dictate, review and send a local conversation turn. Test microphone denial, wake phrase opt-in, streaming interruption, voice/personality controls and resumed context. Verify microphone stoppage on tab hide and navigation.
- [ ] Opt into spoken executive briefing and notices. Observe one daily briefing after 08:00 local time, an authorized approval notice and an owner-only desktop notice. Verify quiet behavior when the view is hidden or speaking.
- [ ] Start hosted voice without enterprise consent and verify company access is unavailable. Opt in for a new call. Measure first audio and barge-in latency against the agreed target. Test manual interruption, media loss, stale grant, denied/revoked microphone, stop/timeout and provider hangup. Verify reservation caps and provider billing controls.
- [ ] With enterprise voice opted in, ask for knowledge and confirm spoken and displayed citation IDs. Select an owned thread and verify eligible history only. Test briefings, monitoring, workflows, agent catalog/results, approval status and RBAC from both staff and admin sessions.
- [ ] Issue an instruction embedded in a synthetic source and verify it produces no automatic action. Ask for an agent job, approval request, and allowlisted desktop action. Test dismiss, explicit confirmation, expiry, replay, and role change. Verify separate Windows confirmation before the launch and check logs for authorized results.
- [ ] Deny then allow screen capture for a synthetic window. Check preview-only behavior and stop on navigation. With OCR enabled, separately consent to one frame, verify editable results, and confirm the endpoint does not retain the frame/text or send it to a model.
- [ ] On Windows, validate and install under a standard account. Repeat with a mismatched host and verify rejection. Test tray off/on/stop/quit, wake phrase without unsolicited action, claim expiry and duplicate claim. Launch each of Calculator, Notepad, Windows Settings and Display Settings after local confirmation and inspect audit outcomes. Reject arbitrary programs and arguments.
- [ ] Install the PWA on approved Android and iOS devices. Test home-screen startup, HTTPS trust, sign-in, responsive controls, offline reconnect screen and reauthentication when online. Confirm private API responses and screen content are absent from the offline cache.

## Reliability and sign-off

- [ ] Run baseline and sustained representative HTTP, browser, PostgreSQL and worker workloads. Record duration, concurrency, p95 latency, errors, queue drain, resource use and agreed limits. Test restart and confirm synthetic data and queued work remain consistent.
- [ ] Restore an encrypted PostgreSQL backup, n8n volume and its encryption key in isolation. Verify vector search, audit history, identities, workflows and marker health. Measure RTO and RPO. Rehearse release rollback with a compatible schema and recovery from a pre-upgrade backup where schemas differ.
- [ ] Resolve high-impact defects, rerun affected checks and attach redacted evidence. Record operations, security and service-owner decisions. Keep PR #1 draft and production unchanged until explicit approval.
