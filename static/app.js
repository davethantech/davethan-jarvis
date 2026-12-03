let user=null;const $=id=>document.getElementById(id);const modules=['applications','repositories','incidents','workflows','sales','projects','support','finance','hr','subscriptions'];function el(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e}async function api(path,method='GET',body){const r=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':user?.csrf||''},...(body?{body:JSON.stringify(body)}:{})});const d=r.status===204?null:await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed');return d}function showError(e){$('error').textContent=e.message}function form(fields,submit){const f=el('form');for(const [name,type] of fields){const l=el('label',name);const i=el(type==='textarea'?'textarea':'input');i.name=name;if(type!=='textarea')i.type=type;i.required=true;l.append(i);f.append(l)}f.append(el('button','Submit'));f.onsubmit=async e=>{e.preventDefault();try{await submit(Object.fromEntries(new FormData(f)));$('error').textContent=''}catch(e){showError(e)}};return f}async function page(p){disposeAssistant();$('title').textContent=p[0].toUpperCase()+p.slice(1);const c=$('content');c.replaceChildren();$('error').textContent='';try{if(p==='overview'){const d=await api('dashboard');const cards=el('div');cards.className='cards';for(const [k,v] of Object.entries(d.counts)){const x=el('div',k);x.className='card';x.append(el('strong',v));cards.append(x)}c.append(cards,el('h2','Integration status'),el('pre',JSON.stringify(d.integrations,null,2)));return}if(p==='briefing'){c.append(el('pre',JSON.stringify(await api('briefing'),null,2)));return}if(p==='operations health'){await operationsHealth(c);return}if(p==='production readiness'){await productionReadinessPage(c);return}if(p==='workflow history'){await workflowHistory(c);return}if(p==='automation catalog'){const out=el('pre');for(const w of await api('workflow-catalog')){const b=el('button',w.id+' · '+w.name);b.onclick=async()=>{try{out.textContent=JSON.stringify(await api('workflow-catalog/'+w.id+'/run','POST'),null,2)}catch(e){showError(e)}};c.append(b)}c.append(out);return}if(p==='agent profiles'){await agentProfilesPage(c);return}if(p==='knowledge'){knowledgePage(c);return}if(p==='integrations'){const out=el('pre');c.append(el('pre',JSON.stringify(await api('integrations'),null,2)));for(const [label,path] of [['Read mailbox headers','mail/preview'],['List n8n workflows','n8n/workflows'],['Read configured GitHub activity','github/activity']]){const b=el('button',label);b.onclick=async()=>{try{out.textContent=JSON.stringify(await api(path),null,2)}catch(e){showError(e)}};c.append(b)}c.append(out);return}if(p==='n8n workflows'){await n8nWorkflowsPage(c);return}if(p==='conversations'){await conversationsPage(c);return}if(p==='assistant'){personalAssistantPage(c);return}if(p==='approvals'){const out=el('div');c.append(form([['action','text'],['payload','textarea']],async v=>{await api('approvals','POST',{action:v.action,payload:JSON.parse(v.payload)});await page(p)}),el('p','Actions: email.send, deployment.request, record.change. Approval does not execute anything.'),out);for(const a of await api('approvals')){const box=el('div');box.className='card';box.append(el('pre',JSON.stringify(a,null,2)));if(a.status==='pending'&&a.actor!==user.id&&['admin','leadership'].includes(user.role)){for(const decision of ['approved','rejected']){const b=el('button',decision);b.onclick=async()=>{try{await api('approvals/'+a.id+'/decision','POST',{decision,payload_hash:a.payload_hash});await page(p)}catch(e){showError(e)}};box.append(b)}}if(user.role==='admin'&&a.status==='approved'&&['record.status.change','notification.relay','workflow.delivery.retry','n8n.workflow.change'].includes(a.action)){const execute=el('button','Execute approved action');execute.onclick=async()=>{if(!window.confirm('Execute this independently approved action?'))return;execute.disabled=true;try{await api('approvals/'+a.id+'/execute','POST');await page(p)}catch(e){showError(e);execute.disabled=false}};box.append(execute)}out.append(box)}return}if(p==='public monitoring'||p==='public github'){const out=el('pre');const b=el('button','Run read-only check');b.onclick=async()=>{try{out.textContent=JSON.stringify(await api(p==='public monitoring'?'monitor/public':'github/public'),null,2)}catch(e){showError(e)}};c.append(el('p','Optional public network reads; disabled by default.'),b,out);return}if(p==='audit'){await auditPage(c);return}if(p==='users and roles'){await userRolesPage(c);return}const out=el('pre',JSON.stringify(await api('records/'+p),null,2));c.append(out);if(user.role==='admin')c.append(form([['name','text'],['status','text'],['notes','textarea']],async v=>{await api('records','POST',{...v,kind:p});await page(p)}))}catch(e){showError(e)}}function enter(){ $('login').hidden=true;$('workspace').hidden=false;$('logout').hidden=false;const nav=$('nav');nav.replaceChildren();for(const p of ['overview','briefing','assistant','conversations','knowledge',...modules.filter(x=>user.role==='admin'||!['sales','finance','hr','support'].includes(x)),'approvals',...(user.role==='admin'?['production readiness','public monitoring','public github','automation catalog','workflow history','n8n workflows','operations health','agent profiles','integrations','users and roles']:[]),...(['admin','leadership'].includes(user.role)?['audit']:[])]){const b=el('button',p[0].toUpperCase()+p.slice(1));b.onclick=()=>page(p);nav.append(b)}page('overview')}$('loginForm').onsubmit=async e=>{e.preventDefault();try{await api('login','POST',Object.fromEntries(new FormData(e.target)));user=await api('me');enter()}catch(e){showError(e)}};$('logout').onclick=async()=>{disposeAssistant();try{await api('logout','POST');location.reload()}catch(e){showError(e)}};api('me').then(u=>{user=u;enter()}).catch(()=>{});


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
