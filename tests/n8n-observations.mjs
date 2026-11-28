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
    wf03: { http_status: 503 },
    wf06: { outcome: 'failure' },
    wf13: { outcome: 'missing' },
    wf19: { error_count: 10, window_minutes: 2 },
};
for (const [workflow, observation] of Object.entries(fixtures)) {
    const url = base + '/webhook/jarvis-' + workflow;
    const event = { event_id: 'synthetic.' + workflow, asset: 'Disposable service', ...observation };
    const request = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(event),
    };
    const rejected = await fetch(url, request);
    assert.ok([401, 403].includes(rejected.status), workflow + ' rejected unauthenticated delivery');
    request.headers.Authorization = 'Bearer ' + process.env.JARVIS_EVENT_SENDER_TOKEN;
    const sent = await fetch(url, request);
    const body = await sent.json();
    assert.equal(sent.status, 200, JSON.stringify(body));
    const result = Array.isArray(body) ? body[0] : body;
    assert.equal(result.status, 'attention_required', workflow);
    const retry = await fetch(url, request);
    const duplicate = await retry.json();
    assert.deepEqual(Array.isArray(duplicate) ? duplicate[0] : duplicate, {
        run_id: result.run_id, status: 'already_processed',
    });
}
