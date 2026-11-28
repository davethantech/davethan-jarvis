import assert from 'node:assert/strict';
import { setTimeout } from 'node:timers/promises';

const base = 'http://127.0.0.1:5678';
for (let attempt = 0; ; attempt++) {
    const response = await fetch(base + '/healthz/readiness').catch(() => null);
    if (response?.ok) break;
    if (attempt === 29) throw new Error('Disposable n8n instance did not start');
    await setTimeout(1000);
}

const fixtures = {
    wf02: { state: 'degraded' },
    wf03: { http_status: 503 },
    wf04: { days_remaining: 7 },
    wf05: { commits: 1, pull_requests: 1 },
    wf06: { outcome: 'failure' },
    wf07: { subject: 'Fixture support request' },
    wf08: { topic: 'billing' },
    wf09: { days_remaining: 1, completed: false },
    wf10: {},
    wf11: { impact: 'service_down', topic: 'technical' },
    wf12: { days_remaining: 5, completed: false },
    wf13: { outcome: 'missing' },
    wf14: { days_remaining: 20, completed: false },
    wf16: { severity: 'critical' },
    wf17: {},
    wf18: {},
    wf19: { error_count: 10, window_minutes: 2 },
    wf20: {},
};
const approvalWorkflows = new Set(['wf10', 'wf17', 'wf18', 'wf20']);
for (const [workflow, observation] of Object.entries(fixtures)) {
    const url = base + '/webhook/jarvis-' + workflow;
    const event = { event_id: 'synthetic.' + workflow, asset: 'Disposable service', ...observation };
    const request = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(event),
    };
    // The readiness endpoint can become healthy before published webhooks register.
    let rejected;
    for (let attempt = 0; attempt < 30; attempt++) {
        rejected = await fetch(url, { ...request, signal: AbortSignal.timeout(10000) });
        if (rejected.status !== 404) break;
        await rejected.body?.cancel();
        await setTimeout(1000);
    }
    assert.ok([401, 403].includes(rejected.status), workflow + ' rejected unauthenticated delivery');
    request.headers.Authorization = 'Bearer ' + process.env.JARVIS_EVENT_SENDER_TOKEN;
    const sent = await fetch(url, request);
    const body = await sent.json();
    assert.equal(sent.status, 200, JSON.stringify(body));
    const result = Array.isArray(body) ? body[0] : body;
    assert.equal(result.status, approvalWorkflows.has(workflow) ? 'pending_approval' : 'attention_required', workflow);
    const retry = await fetch(url, request);
    const duplicate = await retry.json();
    assert.deepEqual(Array.isArray(duplicate) ? duplicate[0] : duplicate, {
        run_id: result.run_id, status: 'already_processed',
    });
}
