let user=null;const $=id=>document.getElementById(id);const modules=['applications','repositories','incidents','workflows','sales','projects','support','finance','hr','subscriptions'];function el(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e}async function api(path,method='GET',body){const r=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':user?.csrf||''},...(body?{body:JSON.stringify(body)}:{})});const d=r.status===204?null:await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed');return d}function showError(e){$('error').textContent=e.message}function form(fields,submit){const f=el('form');for(const [name,type] of fields){const l=el('label',name);const i=el(type==='textarea'?'textarea':'input');i.name=name;if(type!=='textarea')i.type=type;i.required=true;l.append(i);f.append(l)}f.append(el('button','Submit'));f.onsubmit=async e=>{e.preventDefault();try{await submit(Object.fromEntries(new FormData(f)));$('error').textContent=''}catch(e){showError(e)}};return f}const PAGE_META = {
    overview: ['Overview', 'WORKSPACE', 'A clear view of company operations, work in progress and connected services.'],
    briefing: ['Executive briefing', 'WORKSPACE', 'A concise summary generated from records currently stored in JARVIS.'],
    assistant: ['AI assistant', 'WORKSPACE', 'Your conversational workspace for company knowledge and supported assistant tools.'],
    conversations: ['Conversations', 'WORKSPACE', 'Continue private conversations and keep useful context together.'],
    knowledge: ['Company knowledge', 'WORKSPACE', 'Search and manage the staff documents available to JARVIS.'],
    applications: ['Applications', 'BUSINESS OPERATIONS', 'Track application records and their current status.'],
    repositories: ['Repositories', 'BUSINESS OPERATIONS', 'Track repository records and ownership notes.'],
    incidents: ['Incidents', 'BUSINESS OPERATIONS', 'Review incident records and their current status.'],
    workflows: ['Workflows', 'BUSINESS OPERATIONS', 'Review operational workflow records.'],
    sales: ['Sales', 'BUSINESS OPERATIONS', 'Review sales records available to your role.'],
    projects: ['Projects', 'BUSINESS OPERATIONS', 'Track projects and delivery status.'],
    support: ['Support', 'BUSINESS OPERATIONS', 'Review support records and service status.'],
    finance: ['Finance', 'BUSINESS OPERATIONS', 'Review finance records available to your role.'],
    hr: ['HR', 'BUSINESS OPERATIONS', 'Review HR records available to your role.'],
    subscriptions: ['Subscriptions', 'BUSINESS OPERATIONS', 'Review subscription records.'],
    approvals: ['Approvals', 'GOVERNANCE', 'Review requests, record independent decisions and execute only permitted approved actions.'],
    audit: ['Audit logs', 'GOVERNANCE', 'Review recorded actions and verify the audit integrity chain.'],
    'users and roles': ['Users and roles', 'GOVERNANCE', 'Manage access roles for provisioned JARVIS accounts.'],
    'n8n workflows': ['n8n management', 'AUTOMATION', 'Manage workflow lifecycle requests through independent approval.'],
    'automation catalog': ['Automation catalog', 'AUTOMATION', 'Run available local review definitions. These are not external automations.'],
    'workflow history': ['Workflow history', 'AUTOMATION', 'Review locally recorded workflow review runs.'],
    'agent profiles': ['Agent profiles', 'AUTOMATION', 'Configure departmental summaries and supported tools.'],
    integrations: ['Integration centre', 'SYSTEM', 'See which services are configured and which connections have actually been verified.'],
    'operations health': ['Operations health', 'SYSTEM', 'Review available worker and service health markers.'],
    'production readiness': ['Production readiness', 'SYSTEM', 'See the remaining gates before governed production actions can be enabled.'],
    'public monitoring': ['Public monitoring', 'SYSTEM', 'Run the optional public endpoint checks when enabled.'],
    'public github': ['Public GitHub', 'SYSTEM', 'Read public GitHub repository activity when enabled.']
};

const NAV_GROUPS = [
    {title:'Workspace', items:[
        ['overview','Overview','⌂'],['briefing','Briefing','▤'],['assistant','Assistant','✧'],
        ['conversations','Conversations','▥'],['knowledge','Knowledge','◇']
    ]},
    {title:'Business operations', items:[
        ['applications','Applications','▣'],['repositories','Repositories','⌘'],['incidents','Incidents','◉'],
        ['workflows','Workflows','⇄'],['sales','Sales','↗'],['projects','Projects','▦'],
        ['support','Support','◌'],['finance','Finance','＄'],['hr','HR','♙'],['subscriptions','Subscriptions','▧']
    ]},
    {title:'Automation', items:[
        ['n8n workflows','n8n workflows','⌘'],['automation catalog','Automation catalog','▤'],
        ['workflow history','Workflow history','◷'],['agent profiles','Agent profiles','✧']
    ]},
    {title:'Governance', items:[
        ['approvals','Approvals','✓'],['audit','Audit logs','≡'],['users and roles','Users and roles','♙']
    ]},
    {title:'System', items:[
        ['integrations','Integrations','⌘'],['operations health','Operations health','◉'],
        ['production readiness','Production readiness','◇'],['public monitoring','Public monitoring','⌁'],
        ['public github','Public GitHub','⌘']
    ]}
];
const NAV_ICONS = {
    'overview':'⌂','briefing':'▤','assistant':'✧','conversations':'▥','knowledge':'◇',
    'applications':'▣','repositories':'⌘','incidents':'◉','workflows':'⇄','sales':'↗',
    'projects':'▦','support':'◌','finance':'＄','hr':'♙','subscriptions':'▧',
    'n8n workflows':'⌘','automation catalog':'▤','workflow history':'◷','agent profiles':'✧',
    'approvals':'✓','audit':'≡','users and roles':'♙','integrations':'⌘',
    'operations health':'◉','production readiness':'◇','public monitoring':'⌁','public github':'⌘'
};
let currentPage = 'overview';

function pageHeading(id) {
    const meta = PAGE_META[id] || [id.replace(/\b\w/g, x => x.toUpperCase()), 'WORKSPACE', ''];
    $('title').textContent = meta[0];
    $('eyebrow').textContent = meta[1];
    $('notice').textContent = meta[2];
    $('breadcrumb').textContent = meta[0];
    document.title = meta[0] + ' · Davethan JARVIS';
}
function statusBadge(text, tone) {
    const badge = el('span', text);
    badge.className = 'status-badge ' + (tone || 'neutral');
    return badge;
}
function uiCard(className) {
    const node = el('section');
    node.className = 'surface-card' + (className ? ' ' + className : '');
    return node;
}
function sectionHeader(title, description, action) {
    const head = el('div');
    head.className = 'section-header';
    const copy = el('div');
    copy.append(el('h2', title));
    if (description) copy.append(el('p', description));
    head.append(copy);
    if (action) head.append(action);
    return head;
}
function emptyState(title, description) {
    const box = el('div');
    box.className = 'empty-state';
    box.append(el('strong', title), el('p', description));
    return box;
}
function makeTable(columns, rows) {
    const wrap = el('div');
    wrap.className = 'table-wrap';
    const table = el('table');
    const head = el('thead'), header = el('tr');
    columns.forEach(col => header.append(el('th', col)));
    head.append(header);
    const body = el('tbody');
    rows.forEach(row => {
        const tr = el('tr');
        row.forEach(value => {
            const td = el('td');
            if (value instanceof Node) td.append(value);
            else td.textContent = value === null || value === undefined || value === '' ? '—' : String(value);
            tr.append(td);
        });
        body.append(tr);
    });
    table.append(head, body);
    wrap.append(table);
    return wrap;
}
function dateLabel(value) {
    if (!value) return '—';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat(undefined, {
        dateStyle:'medium', timeStyle:'short'
    }).format(date);
}
function countValue(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toLocaleString() : '—';
}
function metricCard(title, value, hint, symbol, tone) {
    const card = uiCard('metric-card');
    const top = el('div');
    top.className = 'metric-top';
    top.append(el('span', title));
    const icon = el('span', symbol || '•');
    icon.className = 'metric-icon ' + (tone || '');
    top.append(icon);
    card.append(top);
    card.append(el('strong', String(value)));
    if (hint) card.append(el('p', hint));
    return card;
}
function stateFromIntegration(label, config, live) {
    if (live && live.verified === true) return {label:'Connected and verified',tone:'success',detail:live.workflow_count === undefined ? 'The service responded to a live verification request.' : countValue(live.workflow_count) + ' workflows visible'};
    const raw = String(config || '').toLowerCase();
    if (live && live.enabled === true) return {label:'Configured · not verified',tone:'warning',detail:'Configuration is present, but a live connection has not been verified.'};
    if (raw.includes('not implemented')) return {label:'Not implemented',tone:'neutral',detail:'A monitoring adapter is not currently implemented.'};
    if (raw.includes('not enabled') || !config) return {label:'Not configured',tone:'neutral',detail:'No enabled connection is reported by the application.'};
    if (raw.includes('configured')) return {label:'Configured · not verified',tone:'warning',detail:String(config)};
    return {label:'Not verified',tone:'warning',detail:String(config)};
}
function integrationCard(name, icon, state, detail) {
    const card = uiCard('integration-card');
    const row = el('div');
    row.className = 'integration-heading';
    const mark = el('span', icon);
    mark.className = 'integration-mark';
    const title = el('div');
    title.append(el('h3', name), statusBadge(state.label, state.tone));
    row.append(mark, title);
    card.append(row, el('p', detail || state.detail));
    if (state.subtle) card.append(el('small', state.subtle));
    return card;
}
function renderStructuredResult(target, value) {
    target.replaceChildren();
    if (Array.isArray(value)) {
        if (!value.length) {
            target.append(emptyState('Nothing to display yet', 'The service returned an empty result.'));
            return;
        }
        if (typeof value[0] === 'object' && value[0] !== null) {
            const keys = Object.keys(value[0]).slice(0,5);
            target.append(makeTable(keys.map(x => x.replace(/_/g,' ')), value.map(row => keys.map(key => row[key] instanceof Object ? JSON.stringify(row[key]) : row[key]))));
        } else {
            const list = el('ul');
            value.forEach(item => list.append(el('li', String(item))));
            target.append(list);
        }
    } else if (value && typeof value === 'object') {
        const grid = el('dl');
        grid.className = 'detail-grid';
        Object.entries(value).forEach(([key,item]) => {
            const term = el('dt', key.replace(/_/g,' '));
            const desc = el('dd', item === null || item === undefined ? '—' : typeof item === 'object' ? JSON.stringify(item) : String(item));
            grid.append(term, desc);
        });
        target.append(grid);
    } else {
        target.append(el('p', String(value)));
    }
    const details = el('details');
    details.className = 'technical-details';
    const summary = el('summary', 'Technical response');
    const pre = el('pre');
    pre.textContent = JSON.stringify(value, null, 2);
    details.append(summary, pre);
    target.append(details);
}

async function overviewPage(container) {
    const data = await api('dashboard');
    let live = {};
    if (user.role === 'admin' || user.role === 'leadership') {
        try { live = await api('integrations'); } catch (_) {}
    }
    const counts = data.counts || {};
    const values = Object.values(counts).map(Number).filter(Number.isFinite);
    const total = values.reduce((sum, n) => sum + n, 0);
    const pending = data.pending_approvals === null || data.pending_approvals === undefined ? '—' : countValue(data.pending_approvals);
    const metrics = el('div');
    metrics.className = 'metric-grid';
    metrics.append(
        metricCard('Tracked records', countValue(total), 'Across modules visible to your role', '▦', 'blue'),
        metricCard('Pending approvals', pending, 'Requests awaiting a decision', '✓', 'amber'),
        metricCard('Modules with records', countValue(values.filter(n => n > 0).length), 'Non-empty record modules', '◫', 'violet'),
        metricCard('Production actions', data.production_actions ? 'Enabled' : 'Locked', 'Governed actions remain protected by readiness gates', '◇', data.production_actions ? 'green' : 'amber')
    );
    container.append(metrics);

    const twoCol = el('div');
    twoCol.className = 'content-grid two-col';
    const countsCard = uiCard();
    countsCard.append(sectionHeader('Business operations', 'Record counts from the JARVIS database.'));
    const rows = Object.entries(counts);
    if (!rows.length) countsCard.append(emptyState('No records yet', 'Create operational records in the relevant module to see them here.'));
    else {
        const bars = el('div');
        bars.className = 'bar-list';
        const max = Math.max(1, ...rows.map(([,n]) => Number(n) || 0));
        rows.sort((a,b) => Number(b[1]) - Number(a[1]));
        rows.forEach(([name,number]) => {
            const item = el('div');
            item.className = 'bar-item';
            const label = el('div');
            label.className = 'bar-label';
            label.append(el('span', name[0].toUpperCase()+name.slice(1)), el('strong', countValue(number)));
            const track = el('div');
            track.className = 'bar-track';
            const fill = el('span');
            fill.style.width = Math.max(2, (Number(number)||0) / max * 100) + '%';
            track.append(fill);
            item.append(label,track);
            bars.append(item);
        });
        countsCard.append(bars);
    }
    const serviceCard = uiCard();
    serviceCard.append(sectionHeader('Integration health', 'Configured state is not the same as a verified live connection.'));
    const map = [
        ['Google Workspace','google','G','Google Workspace'],
        ['Hostinger Mail','mail','M','Hostinger Mail'],
        ['GitHub','github','⌘','GitHub'],
        ['n8n','n8n','n8n','n8n'],
        ['Production monitoring','monitoring','◉','production monitoring']
    ];
    const compact = el('div');
    compact.className = 'compact-status-list';
    map.forEach(([label,key,icon,source]) => {
        const state = stateFromIntegration(label, data.integrations?.[source], live[key]);
        const item = el('div');
        item.className = 'compact-status';
        item.append(el('span', icon), el('strong', label), statusBadge(state.label, state.tone));
        compact.append(item);
    });
    serviceCard.append(compact);
    const serviceLink = el('button', 'Open integration centre');
    serviceLink.className = 'button-secondary';
    serviceLink.onclick = () => page('integrations');
    serviceCard.append(serviceLink);
    twoCol.append(countsCard, serviceCard);
    container.append(twoCol);

    const activity = uiCard();
    activity.append(sectionHeader('Recent activity', 'Latest audit events visible to your account.'));
    if (['admin','leadership'].includes(user.role)) {
        try {
            const events = await api('audit');
            if (!events.length) activity.append(emptyState('No activity recorded yet', 'Actions recorded by JARVIS will appear here.'));
            else activity.append(makeTable(['Event','Actor','Time'], events.slice(0,6).map(row => [row.event, row.actor ?? 'System', dateLabel(row.created)])));
        } catch (_) {
            activity.append(emptyState('Activity unavailable', 'The audit event feed could not be loaded.'));
        }
    } else {
        activity.append(emptyState('Audit access is restricted', 'Your role does not have access to audit events.'));
    }
    container.append(activity);
}

async function briefingPage(container) {
    const data = await api('briefing');
    const hero = uiCard('briefing-hero');
    hero.append(el('span','DAVETHAN · EXECUTIVE BRIEFING'), el('h2','Your operational snapshot'));
    hero.append(el('p','Generated ' + dateLabel(data.as_of) + ' · Source: ' + (data.source || 'local records')));
    hero.append(statusBadge(data.live_data ? 'Live connected data' : 'Local records only', data.live_data ? 'success' : 'neutral'));
    container.append(hero);
    const metrics = el('div');
    metrics.className = 'metric-grid';
    const entries = Object.entries(data.counts || {});
    entries.forEach(([key,value]) => metrics.append(metricCard(key[0].toUpperCase()+key.slice(1),countValue(value),'Current stored records','▦')));
    if (data.pending_approvals !== null && data.pending_approvals !== undefined) metrics.append(metricCard('Pending approvals',countValue(data.pending_approvals),'Awaiting a decision','✓','amber'));
    container.append(metrics);
    if (!entries.length) container.append(emptyState('No operational data yet','The briefing will populate as records are added.'));
}

async function integrationsPage(container) {
    const [dashboard, connections] = await Promise.all([
        api('dashboard'),
        api('integrations').catch(() => ({}))
    ]);
    const info = [
        ['Google Workspace','G','Google Workspace','google'],
        ['Hostinger Mail','M','Hostinger Mail','mail'],
        ['GitHub','⌘','GitHub','github'],
        ['n8n','n8n','n8n','n8n'],
        ['Production monitoring','◉','production monitoring','monitoring']
    ];
    const grid = el('div');
    grid.className = 'integration-grid';
    info.forEach(([name,icon,source,key]) => {
        const state = stateFromIntegration(name, dashboard.integrations?.[source], connections[key]);
        const card = integrationCard(name,icon,state,state.detail);
        const capabilities = {
            'Google Workspace':'Sign-in through the configured Workspace identity provider.',
            'Hostinger Mail':'Read-only mailbox header preview when enabled.',
            'GitHub':'Read-only repository activity when enabled.',
            'n8n':'Workflow inventory and governed workflow lifecycle requests.',
            'Production monitoring':'External uptime and alerting are not implemented in this release.'
        };
        card.append(el('small',capabilities[name]));
        if (key === 'n8n') {
            const check = el('button','Refresh connection status');
            check.className = 'button-secondary';
            check.onclick = async () => { check.disabled=true; await page('integrations'); };
            card.append(check);
        }
        if (key === 'mail' || key === 'github') {
            const inspect = el('button', key === 'mail' ? 'Preview mailbox headers' : 'Read repository activity');
            inspect.className = 'button-secondary';
            const output = el('div');
            output.className = 'result-panel';
            inspect.onclick = async () => {
                inspect.disabled = true;
                try {
                    const response = await api(key === 'mail' ? 'mail/preview' : 'github/activity');
                    renderStructuredResult(output,response);
                } catch (error) {
                    output.replaceChildren(emptyState('Connection not available',error.message));
                } finally { inspect.disabled=false; }
            };
            card.append(inspect,output);
        }
        grid.append(card);
    });
    container.append(sectionHeader('Your connected services','Only live checks mark a service as connected and verified.'));
    container.append(grid);
}

async function approvalsPage(container) {
    const createCard = uiCard('approval-create');
    createCard.append(sectionHeader('Request an action','A request is not an execution. Only implemented, permitted actions can be executed.'));
    const create = form([['action','text'],['payload','textarea']], async values => {
        const payload = JSON.parse(values.payload);
        const response = await api('approvals','POST',{action:values.action.trim(),payload});
        create.reset();
        await page('approvals');
        showError(new Error('Approval request #' + response.id + ' submitted. It has not been executed.'));
    });
    create.querySelector('input').placeholder = 'email.send, deployment.request or record.change';
    create.querySelector('textarea').placeholder = '{"key":"value"}';
    create.querySelector('button').textContent = 'Submit approval request';
    createCard.append(create);
    container.append(createCard);

    const rows = await api('approvals');
    container.append(sectionHeader('Approval queue', countValue(rows.length) + ' requests visible to your account.'));
    if (!rows.length) {
        container.append(emptyState('No approval requests','New requests will appear here with their independent review status.'));
        return;
    }
    const list = el('div');
    list.className = 'approval-list';
    rows.forEach(item => {
        const card = uiCard('approval-card');
        const top = el('div');
        top.className = 'approval-top';
        const heading = el('div');
        heading.append(el('h3','#' + item.id + ' · ' + String(item.action || 'Action').replace(/[._]/g,' ')));
        heading.append(el('p','Requested ' + dateLabel(item.created) + ' · Requester ' + (item.actor ?? 'System') + ' · Reviewer ' + (item.reviewer ?? 'Not assigned')));
        top.append(heading, statusBadge(item.status || 'unknown', item.status === 'approved' ? 'success' : item.status === 'rejected' ? 'danger' : 'warning'));
        card.append(top);
        let payload = item.payload;
        try { if (typeof payload === 'string') payload = JSON.parse(payload); } catch (_) {}
        const details = el('details');
        details.className = 'payload-details';
        details.append(el('summary','View requested payload and integrity hash'));
        const pre = el('pre');
        pre.textContent = typeof payload === 'string' ? payload : JSON.stringify(payload,null,2);
        details.append(pre,el('small','SHA-256 · ' + (item.payload_hash || 'not available')));
        card.append(details);
        const actions = el('div');
        actions.className = 'button-row';
        if (item.status === 'pending' && Number(item.actor) !== Number(user.id) && ['admin','leadership'].includes(user.role)) {
            ['approved','rejected'].forEach(decision => {
                const button = el('button',decision === 'approved' ? 'Approve request' : 'Reject request');
                button.className = decision === 'approved' ? 'button-primary' : 'button-secondary';
                button.onclick = async () => {
                    button.disabled = true;
                    try {
                        await api('approvals/' + item.id + '/decision','POST',{decision,payload_hash:item.payload_hash});
                        await page('approvals');
                    } catch (error) { showError(error); button.disabled=false; }
                };
                actions.append(button);
            });
        }
        if (user.role === 'admin' && item.status === 'approved' &&
            ['record.status.change','notification.relay','workflow.delivery.retry','n8n.workflow.change'].includes(item.action)) {
            const execute = el('button','Execute approved action');
            execute.className = 'button-primary';
            execute.onclick = async () => {
                if (!window.confirm('Execute this independently approved action?')) return;
                execute.disabled=true;
                try { await api('approvals/' + item.id + '/execute','POST'); await page('approvals'); }
                catch (error) { showError(error); execute.disabled=false; }
            };
            actions.append(execute);
        }
        if (actions.childElementCount) card.append(actions);
        list.append(card);
    });
    container.append(list);
}

async function recordsPage(container, kind) {
    const rows = await api('records/' + encodeURIComponent(kind));
    const toolbar = el('div');
    toolbar.className = 'section-header';
    toolbar.append(el('div',''));
    if (user.role === 'admin') {
        const create = form([['name','text'],['status','text'],['notes','textarea']], async values => {
            await api('records','POST',{...values,kind});
            await page(kind);
        });
        create.querySelector('button').textContent = 'Add record';
        const disclosure = el('details');
        disclosure.className = 'create-disclosure';
        disclosure.append(el('summary','Add a record'),create);
        container.append(disclosure);
    }
    if (!rows.length) {
        container.append(emptyState('No ' + kind + ' records yet','Add the first record to begin tracking this area.'));
        return;
    }
    container.append(makeTable(['Name','Status','Created','Notes'],rows.map(row => [
        row.name,
        statusBadge(row.status || 'Unspecified',String(row.status||'').toLowerCase().includes('open') ? 'warning' : 'neutral'),
        dateLabel(row.created),
        row.notes
    ])));
}

async function publicServicePage(container, kind) {
    const isGithub = kind === 'public github';
    const title = isGithub ? 'Public repository activity' : 'Public endpoint checks';
    const description = isGithub ? 'Reads public repositories for the configured account. Private repository access is not provided by this endpoint.' : 'Runs the fixed public endpoint checks configured in JARVIS. These are not independent uptime monitoring.';
    const panel = uiCard();
    panel.append(sectionHeader(title,description));
    const run = el('button',isGithub ? 'Load public repositories' : 'Run public endpoint checks');
    run.className = 'button-primary';
    const output = el('div');
    output.className = 'result-panel';
    run.onclick = async () => {
        run.disabled=true;
        try {
            const result = await api(isGithub ? 'github/public' : 'monitor/public');
            renderStructuredResult(output,result);
        } catch (error) {
            output.replaceChildren(emptyState('Check unavailable',error.message));
        } finally { run.disabled=false; }
    };
    panel.append(run,output);
    container.append(panel);
}

async function page(p) {
    disposeAssistant();
    currentPage = p;
    pageHeading(p);
    const content = $('content');
    content.replaceChildren();
    $('error').textContent = '';
    $('page-actions').replaceChildren();
    const loading = el('div','Loading workspace…');
    loading.className = 'loading-state';
    content.append(loading);
    try {
        content.replaceChildren();
        if (p === 'overview') await overviewPage(content);
        else if (p === 'briefing') await briefingPage(content);
        else if (p === 'assistant') personalAssistantPage(content);
        else if (p === 'conversations') await conversationsPage(content);
        else if (p === 'knowledge') knowledgePage(content);
        else if (p === 'integrations') await integrationsPage(content);
        else if (p === 'approvals') await approvalsPage(content);
        else if (p === 'production readiness') await productionReadinessPage(content);
        else if (p === 'operations health') await operationsHealth(content);
        else if (p === 'workflow history') await workflowHistory(content);
        else if (p === 'automation catalog') await automationCatalogPage(content);
        else if (p === 'agent profiles') await agentProfilesPage(content);
        else if (p === 'n8n workflows') await n8nWorkflowsPage(content);
        else if (p === 'audit') await auditPage(content);
        else if (p === 'users and roles') await userRolesPage(content);
        else if (p === 'public monitoring' || p === 'public github') await publicServicePage(content,p);
        else if (PAGE_META[p]) await recordsPage(content,p);
        else content.append(emptyState('Page unavailable','This section is not mapped to a supported application feature.'));
    } catch (error) {
        content.replaceChildren(emptyState('Unable to load this section',error.message));
        showError(error);
    }
    const active = $('nav').querySelector('[data-page="' + CSS.escape(p) + '"]');
    $('nav').querySelectorAll('.nav-link').forEach(button => {
        button.classList.toggle('active', button === active);
        if (button === active) button.setAttribute('aria-current','page');
        else button.removeAttribute('aria-current');
    });
    $('nav').classList.remove('nav-open');
    $('workspace').classList.remove('nav-open');
    window.scrollTo({top:0,behavior:'instant'});
}

function enter() {
    $('login').hidden = true;
    $('workspace').hidden = false;
    $('logout').hidden = false;
    $('headerUser').textContent = user.email;
    $('profileBadge').textContent = (user.role || 'user').toUpperCase();
    const nav = $('nav');
    nav.replaceChildren();
    NAV_GROUPS.forEach(group => {
        const permitted = group.items.filter(([id]) => {
            if (id === 'sales' || id === 'finance' || id === 'hr' || id === 'support') return user.role === 'admin';
            if (['n8n workflows','automation catalog','workflow history','agent profiles','integrations','operations health','production readiness','public monitoring','public github','users and roles'].includes(id)) return user.role === 'admin';
            if (id === 'audit') return ['admin','leadership'].includes(user.role);
            return true;
        });
        if (!permitted.length) return;
        const section = el('section');
        section.className = 'nav-group';
        section.append(el('p',group.title));
        permitted.forEach(([id,label,ico]) => {
            const button = el('button');
            button.type = 'button';
            button.className = 'nav-link';
            button.dataset.page = id;
            button.dataset.label = label.toLowerCase();
            const mark = el('span',ico);
            mark.className = 'nav-icon';
            mark.setAttribute('aria-hidden','true');
            const text = el('span',label);
            text.className = 'nav-label';
            button.append(mark,text);
            button.title = label;
            button.onclick = () => page(id);
            section.append(button);
        });
        nav.append(section);
    });
    $('login').hidden = true;
    $('workspace').hidden = false;
    page('overview');
}
$('loginForm').onsubmit = async event => {
    event.preventDefault();
    const button = $('loginForm').querySelector('button[type=submit],button:not([type])');
    button.disabled = true;
    try {
        await api('login','POST',Object.fromEntries(new FormData(event.target)));
        user = await api('me');
        enter();
    } catch (error) {
        showError(error);
    } finally {
        button.disabled = false;
    }
};
$('logout').onclick = async () => {
    disposeAssistant();
    try { await api('logout','POST'); location.reload(); }
    catch (error) { showError(error); }
};
$('sidebarToggle').onclick = () => $('workspace').classList.toggle('sidebar-collapsed');
$('mobileNav').onclick = () => $('workspace').classList.toggle('nav-open');
$('themeToggle').onclick = () => {
    const next = document.body.dataset.theme === 'dark' ? 'light' : 'dark';
    document.body.dataset.theme = next;
    localStorage.setItem('jarvis-theme',next);
    $('themeToggle').textContent = next === 'dark' ? 'Light mode' : 'Dark mode';
};
$('themeToggle').textContent = (localStorage.getItem('jarvis-theme') || 'light') === 'dark' ? 'Light mode' : 'Dark mode';
document.body.dataset.theme = localStorage.getItem('jarvis-theme') || 'light';
$('quickConversation').onclick = () => page('conversations');
$('sectionSearch').addEventListener('input', event => {
    const term = event.target.value.trim().toLowerCase();
    $('nav').querySelectorAll('.nav-link').forEach(button => {
        button.hidden = term && !button.dataset.label.includes(term);
    });
    $('nav').querySelectorAll('.nav-group').forEach(group => {
        group.hidden = !group.querySelector('.nav-link:not([hidden])');
    });
});
api('me').then(account => {
    user = account;
    enter();
}).catch(() => {});


async function conversationsPage(container) {
    const list = el('div');
    const detail = el('div');
    const create = form([['title', 'text']], async values => {
        const conversation = await api('conversations', 'POST', values);
        create.reset();
        await refreshList();
        await openConversation(conversation.id, values.title);
    });
    create.querySelector('button').textContent = 'Create conversation';
    create.querySelector('input').maxLength = 200;
    container.append(create, list, detail);
    let selection = 0;

    async function refreshList() {
        const conversations = await api('conversations');
        list.replaceChildren();
        for (const conversation of conversations) {
            const button = el('button', conversation.title);
            button.onclick = async () => {
                try {
                    await openConversation(conversation.id, conversation.title);
                } catch (error) {
                    showError(error);
                }
            };
            list.append(button);
        }
    }

    function renderTurn(history, turn) {
        const item = el('article');
        item.append(el('h3', turn.prompt), el('pre', turn.answer));
        history.append(item);
    }

    async function openConversation(id, title) {
        const requested = ++selection;
        const endpoint = 'conversations/' + id;
        const turns = await api(endpoint);
        if (requested !== selection) return;
        const history = el('div');
        for (const turn of turns) renderTurn(history, turn);
        const prompt = form([['prompt', 'textarea']], async values => {
            const submit = prompt.querySelector('button');
            submit.disabled = true;
            try {
                const turn = await api(endpoint + '/turns', 'POST', values);
                renderTurn(history, { ...turn, prompt: values.prompt });
                prompt.reset();
            } finally {
                submit.disabled = false;
            }
        });
        prompt.querySelector('textarea').maxLength = 4000;
        prompt.querySelector('button').textContent = 'Send';
        const remove = el('button', 'Delete conversation');
        remove.onclick = async () => {
            if (!window.confirm('Delete this conversation and its turns?')) return;
            remove.disabled = true;
            try {
                await api(endpoint, 'DELETE');
                if (requested === selection) detail.replaceChildren();
                await refreshList();
            } catch (error) {
                showError(error);
            } finally {
                remove.disabled = false;
            }
        };
        detail.replaceChildren(
            el('h2', title), history, prompt,
            voiceControls(prompt.querySelector('textarea'), () => history.lastElementChild?.querySelector('pre').textContent),
            remove,
        );
    }

    await refreshList();
}


async function agentProfilesPage(pageContent) {
    const container = el('div');
    pageContent.append(container);
    const [profiles, tools] = await Promise.all([
        api('agent-profiles'),
        api('agent-tools'),
    ]);
    const create = form([['name', 'text'], ['department', 'text']], async values => {
        await api('agent-profiles', 'POST', values);
        await page('agent profiles');
    });
    create.querySelector('button').textContent = 'Create profile';
    const department = el('select');
    department.name = 'department';
    department.setAttribute('aria-label', 'department');
    for (const name of ['operations', 'sales', 'support', 'projects', 'finance', 'hr', 'executive', 'devops', 'knowledge']) {
        department.append(el('option', name));
    }
    create.elements.namedItem('department').replaceWith(department);
    container.append(create);
    const labels = {
        record_summary: ['Summarize records', 'Record module'],
        knowledge_lookup: ['Search staff documents', 'Search terms'],
        request_review: ['Request human review', 'Review note'],
    };
    for (const profile of profiles) {
        const card = el('section');
        card.className = 'card';
        const output = el('pre');
        const endpoint = 'agent-profiles/' + profile.id;
        const run = el('button', 'Run departmental summary');
        run.onclick = async () => {
            run.disabled = true;
            try {
                const result = await api(endpoint + '/run', 'POST');
                output.textContent = JSON.stringify(result.counts, null, 2);
            } catch (error) {
                showError(error);
            } finally {
                run.disabled = false;
            }
        };
        card.append(el('h2', profile.name), el('p', profile.department), run);
        for (const { name } of tools) {
            if (!Object.hasOwn(labels, name)) continue;
            const [action, input] = labels[name];
            const call = form([[input, 'text']], async values => {
                const submit = call.querySelector('button');
                submit.disabled = true;
                try {
                    const response = await api(endpoint + '/tools', 'POST', {
                        tool: name, argument: values[input],
                    });
                    output.textContent = JSON.stringify(response.result, null, 2);
                    call.reset();
                } finally {
                    submit.disabled = false;
                }
            });
            call.querySelector('button').textContent = action;
            call.querySelector('input').maxLength = 4000;
            card.append(call);
        }
        const task = form([['prompt', 'textarea']], async values => {
            const button = task.querySelector('button');
            button.disabled = true;
            try {
                const result = await api(endpoint + '/tasks', 'POST', values);
                output.textContent = JSON.stringify(result, null, 2);
                if (result.status === 'human_review_required') {
                    output.textContent += '\nUse Request human review to submit an approval request.';
                }
            } finally {
                button.disabled = false;
            }
        });
        task.querySelector('button').textContent = 'Run model-directed task';
        const taskInput = task.querySelector('textarea');
        taskInput.maxLength = 4000;
        card.append(task, voiceControls(taskInput), output);
        container.append(card);
    }
}



async function n8nWorkflowsPage(container) {
    const output = el('pre');
    const list = el('div');
    const refresh = el('button', 'Refresh live n8n workflows');
    const explanation = el('p', 'Workflow changes are submitted as approval requests. An independent reviewer must approve the exact request, then an authorised manager must execute it. No workflow is changed by submitting a request.');
    container.append(explanation, refresh, list);

    async function requestChange(body) {
        const result = await api('approval-actions/n8n-workflow', 'POST', body);
        output.textContent = JSON.stringify({
            approval_id: result.approval_id,
            status: result.status,
            operation: result.operation,
            requires_independent_approval: result.requires_independent_approval
        }, null, 2);
    }

    const createForm = form([['workflow_json', 'textarea']], async values => {
        await requestChange({operation: 'create', workflow: JSON.parse(values.workflow_json)});
        createForm.reset();
    });
    createForm.querySelector('textarea').value = JSON.stringify({
        name: 'JARVIS - New workflow draft',
        nodes: [{
            id: 'c8b7a95e-2e1f-4d73-a041-1b6d68a10001',
            name: 'Manual Trigger',
            type: 'n8n-nodes-base.manualTrigger',
            typeVersion: 1,
            position: [240, 300],
            parameters: {}
        }],
        connections: {},
        settings: {}
    }, null, 2);
    createForm.querySelector('textarea').maxLength = 100000;
    createForm.querySelector('button').textContent = 'Request workflow creation';
    const createTitle = el('h2', 'Create workflow draft');
    container.append(createTitle, createForm);

    const updateForm = form([['workflow_id', 'text'], ['workflow_json', 'textarea']], async values => {
        await requestChange({
            operation: 'update',
            workflow_id: values.workflow_id.trim(),
            workflow: JSON.parse(values.workflow_json)
        });
        updateForm.reset();
    });
    updateForm.querySelector('textarea').maxLength = 100000;
    updateForm.querySelector('button').textContent = 'Request workflow update';
    container.append(el('h2', 'Update an existing workflow'), updateForm);

    const triggerForm = form([['workflow_id', 'text'], ['payload_json', 'textarea']], async values => {
        await requestChange({
            operation: 'trigger',
            workflow_id: values.workflow_id.trim(),
            payload: JSON.parse(values.payload_json)
        });
        triggerForm.reset();
    });
    triggerForm.querySelector('textarea').value = '{}';
    triggerForm.querySelector('button').textContent = 'Request webhook trigger';
    container.append(el('h2', 'Trigger a published POST-webhook workflow'), triggerForm);

    async function load() {
        refresh.disabled = true;
        try {
            const workflows = await api('n8n/workflows');
            list.replaceChildren();
            if (!workflows.length) {
                list.append(el('p', 'The n8n API is connected. No workflows exist yet.'));
            }
            for (const workflow of workflows) {
                const card = el('section');
                card.className = 'card';
                const state = workflow.active ? 'Published' : 'Unpublished';
                card.append(el('h3', workflow.name), el('p', workflow.id + ' · ' + state));
                const lifecycle = el('button', workflow.active ? 'Request unpublish' : 'Request publish');
                lifecycle.onclick = async () => {
                    lifecycle.disabled = true;
                    try {
                        await requestChange({
                            operation: workflow.active ? 'unpublish' : 'publish',
                            workflow_id: String(workflow.id)
                        });
                    } catch (error) {
                        showError(error);
                    } finally {
                        lifecycle.disabled = false;
                    }
                };
                const executions = el('button', 'Load executions');
                executions.onclick = async () => {
                    executions.disabled = true;
                    try {
                        const rows = await api('n8n/workflows/' + encodeURIComponent(workflow.id) + '/executions');
                        output.textContent = JSON.stringify(rows, null, 2);
                    } catch (error) {
                        showError(error);
                    } finally {
                        executions.disabled = false;
                    }
                };
                card.append(lifecycle, executions);
                list.append(card);
            }
        } catch (error) {
            showError(error);
            list.replaceChildren(el('p', 'Could not read the live n8n workflow inventory. Check the Integrations page and service connection.'));
        } finally {
            refresh.disabled = false;
        }
    }
    refresh.onclick = load;
    container.append(output);
    await load();
}


async function productionReadinessPage(container) {
    const result = await api('operations/readiness');
    container.append(
        el('p', 'Production status: ' + result.status.toUpperCase() +
            ' · Deployment profile: ' + result.mode),
        el('p', 'Governed action scope: ' + result.governed_action_scope),
        el('p', 'Unrestricted autonomous actions: not supported.')
    );
    const connection = el('div');
    connection.className = 'card';
    connection.append(el('h3', 'n8n live connection'));
    connection.append(el('p', result.n8n_connection.detail));
    container.append(connection);
    for (const check of result.checks) {
        const card = el('div');
        card.className = 'card';
        card.append(el('h3', (check.ok ? 'READY · ' : 'BLOCKED · ') + check.label));
        card.append(el('p', check.detail));
        container.append(card);
    }
    if (result.production_actions) {
        container.append(el('p', 'All configured production gates passed. Governed n8n workflow actions remain subject to independent approval and manager execution.'));
    } else {
        container.append(el('p', 'External workflow execution is locked. Resolve the blocked checks above; this page does not expose credentials.'));
    }
}

async function workflowHistory(container) {
    const list = el('div');
    container.append(list);
    const runs = await api('workflow-runs');
    if (!runs.length) list.append(el('p', 'No workflow runs yet.'));
    for (const run of runs) {
        const result = JSON.parse(run.result);
        const entry = el('details');
        entry.append(
            el('summary', run.workflow + ' · ' + result.name + ' · ' + run.created),
            el('pre', JSON.stringify(result, null, 2)),
        );
        list.append(entry);
    }
}


function voiceControls(input, getAnswer) {
    const controls = el('div');
    const mic = el('button', 'Dictate prompt');
    mic.type = 'button';
    const status = el('p');
    status.setAttribute('role', 'status');
    mic.onclick = () => {
        const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Recognition) {
            status.textContent = 'Speech recognition unavailable.';
            return;
        }
        try {
            const recognition = new Recognition();
            recognition.lang = document.documentElement.lang || 'en';
            mic.disabled = true;
            status.textContent = 'Listening…';
            recognition.onresult = event => {
                input.value = event.results[0][0].transcript.slice(0, input.maxLength);
                status.textContent = 'Review the transcript and submit when ready.';
            };
            recognition.onerror = () => {
                status.textContent = 'Speech recognition failed. You can enter the prompt manually.';
                mic.disabled = false;
            };
            recognition.onend = () => {
                if (status.textContent === 'Listening…') status.textContent = '';
                mic.disabled = false;
            };
            recognition.start();
        } catch (error) {
            status.textContent = 'Could not start speech recognition.';
            mic.disabled = false;
        }
    };
    controls.append(mic);
    if (getAnswer) {
        const speak = el('button', 'Read response aloud');
        speak.type = 'button';
        speak.onclick = () => {
            if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
                status.textContent = 'Speech synthesis unavailable.';
                return;
            }
            const answer = getAnswer();
            if (!answer) {
                status.textContent = 'Send a prompt before reading a response.';
                return;
            }
            const utterance = new SpeechSynthesisUtterance(answer);
            utterance.onerror = () => { status.textContent = 'Speech synthesis failed.'; };
            speechSynthesis.speak(utterance);
        };
        controls.append(speak);
    }
    controls.append(el('p', 'Your browser may use a speech service to process audio.'), status);
    return controls;
}

function knowledgePage(container) {
    const output = el('div');
    function render(sources, answer) {
        output.replaceChildren();
        if (answer) output.append(el('pre', answer));
        if (!sources.length) output.append(el('p', 'No matching sources.'));
        for (const source of sources) {
            const sourceLabel = '[' + source.id + '] ' + source.title;
            const entry = el('article');
            entry.append(el('h3', sourceLabel), el('pre', source.excerpt));
            output.append(entry);
        }
    }
    const search = form([['query', 'text']], async values => {
        render(await api('knowledge/ranked?q=' + encodeURIComponent(values.query)));
    });
    search.querySelector('button').textContent = 'Search documents';
    const question = form([['prompt', 'textarea']], async values => {
        const response = await api('intelligence/rag', 'POST', values);
        render(response.sources, response.answer);
    });
    question.querySelector('button').textContent = 'Ask with sources';
    question.querySelector('textarea').maxLength = 4000;
    container.append(search, question);
    if (user.role === 'admin') {
        const add = form([['title', 'text'], ['body', 'textarea'], ['visibility', 'text']], async values => {
            const saved = await api('documents', 'POST', values);
            output.replaceChildren(el('p', 'Document saved as ' + saved.id));
        });
        add.querySelector('button').textContent = 'Save document';
        const index = form([['document_id', 'number']], async values => {
            const result = await api('knowledge/index/' + encodeURIComponent(values.document_id), 'POST');
            output.replaceChildren(el('p', 'Indexed ' + result.passages + ' passages.'));
        });
        index.querySelector('button').textContent = 'Index staff document';
        container.append(add, index);
    }
    container.append(output);
}


async function auditPage(container) {
    const output = el('pre');
    const filters = form([['event', 'text'], ['actor', 'number']], async values => {
        const query = new URLSearchParams(Object.entries(values).filter(([, value]) => value));
        output.textContent = JSON.stringify(await api('audit?' + query), null, 2);
    });
    for (const input of filters.querySelectorAll('input')) input.required = false;
    filters.querySelector('button').textContent = 'Filter audit log';
    container.append(filters);
    if (user.role === 'admin') {
        const verify = el('button', 'Verify audit integrity');
        verify.onclick = async () => {
            try {
                output.textContent = JSON.stringify(await api('audit/integrity'), null, 2);
            } catch (error) {
                showError(error);
            }
        };
        container.append(verify);
    }
    container.append(output);
    output.textContent = JSON.stringify(await api('audit'), null, 2);
}

async function userRolesPage(container) {
    const list = el('div');
    container.append(list);
    const accounts = await api('admin/users');
    for (const account of accounts) {
        const entry = el('div');
        entry.append(el('p', account.email));
        if (account.id === user.id) {
            entry.append(el('p', account.role));
            list.append(entry);
            continue;
        }
        const label = el('label', 'Role for ' + account.email);
        const roles = el('select');
        for (const role of ['admin', 'leadership', 'employee']) roles.append(el('option', role));
        roles.value = account.role;
        label.append(roles);
        const save = el('button', 'Save role');
        save.onclick = async () => {
            if (roles.value === account.role) return;
            if (!window.confirm('Change this role and sign the user out?')) return;
            save.disabled = true;
            try {
                const response = await api('admin/users/' + account.id + '/role', 'PATCH', { role: roles.value });
                account.role = response.role;
                roles.value = response.role;
            } catch (error) {
                showError(error);
            } finally {
                save.disabled = false;
            }
        };
        entry.append(label, save);
        list.append(entry);
    }
}


async function operationsHealth(container) {
    const panel = el('div');
    const refresh = el('button', 'Refresh operations health');
    container.append(refresh, panel);
    async function load() {
        refresh.disabled = true;
        try {
            const status = await api('operations/queue-health');
            panel.replaceChildren(el('p', 'Overall status: ' + status.status));
            const services = el('ul');
            for (const [name, state] of Object.entries(status.services)) {
                const age = state.age_seconds === undefined ? '' : ' (' + state.age_seconds + ' seconds old)';
                services.append(el('li', name + ' · ' + state.status + age));
            }
            panel.append(services, el('pre', JSON.stringify({
                agent_jobs: status.agent_jobs, workflow_deliveries: status.workflow_deliveries,
                expired_agent_leases: status.expired_agent_leases,
            }, null, 2)));
            for (const run of status.failed_delivery_runs) {
                const button = el('button', 'Request retry approval for run ' + run);
                button.onclick = async () => {
                    button.disabled = true;
                    try {
                        const result = await api('approval-actions/retry-delivery', 'POST', {run_id: run});
                        button.replaceWith(el('p', 'Approval request ' + result.id + ' submitted.'));
                    } catch (error) {
                        showError(error);
                        button.disabled = false;
                    }
                };
                panel.append(button);
            }
        } catch (error) {
            showError(error);
        } finally {
            refresh.disabled = false;
        }
    }
    refresh.onclick = load;
    await load();
}
