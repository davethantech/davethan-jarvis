let user=null;const $=id=>document.getElementById(id);const modules=['applications','repositories','incidents','workflows','sales','projects','support','finance','hr','subscriptions'];function el(tag,text){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e}async function api(path,method='GET',body){const r=await fetch('/api/'+path,{method,headers:{'Content-Type':'application/json','X-CSRF-Token':user?.csrf||''},...(body?{body:JSON.stringify(body)}:{})});const d=await r.json();if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed');return d}function showError(e){$('error').textContent=e.message}function form(fields,submit){const f=el('form');for(const [name,type] of fields){const l=el('label',name);const i=el(type==='textarea'?'textarea':'input');i.name=name;if(type!=='textarea')i.type=type;i.required=true;l.append(i);f.append(l)}f.append(el('button','Submit'));f.onsubmit=async e=>{e.preventDefault();try{await submit(Object.fromEntries(new FormData(f)));$('error').textContent=''}catch(e){showError(e)}};return f}async function page(p){$('title').textContent=p[0].toUpperCase()+p.slice(1);const c=$('content');c.replaceChildren();$('error').textContent='';try{if(p==='overview'){const d=await api('dashboard');const cards=el('div');cards.className='cards';for(const [k,v] of Object.entries(d.counts)){const x=el('div',k);x.className='card';x.append(el('strong',v));cards.append(x)}c.append(cards,el('h2','Integration status'),el('pre',JSON.stringify(d.integrations,null,2)));return}if(p==='briefing'){c.append(el('pre',JSON.stringify(await api('briefing'),null,2)));return}if(p==='workflow history'){await workflowHistory(c);return}if(p==='automation catalog'){const out=el('pre');for(const w of await api('workflow-catalog')){const b=el('button',w.id+' · '+w.name);b.onclick=async()=>{try{out.textContent=JSON.stringify(await api('workflow-catalog/'+w.id+'/run','POST'),null,2)}catch(e){showError(e)}};c.append(b)}c.append(out);return}if(p==='agent profiles'){await agentProfilesPage(c);return}if(p==='knowledge'){c.append(form([['query','text']],async v=>{const d=await api('knowledge/ranked?q='+encodeURIComponent(v.query));out.textContent=JSON.stringify(d,null,2)}));const out=el('pre');c.append(out);if(user.role==='admin')c.append(el('h2','Add authorised document'),form([['title','text'],['body','textarea'],['visibility','text']],async v=>{await api('documents','POST',v);out.textContent='Document saved'}));return}if(p==='integrations'){const out=el('pre');c.append(el('pre',JSON.stringify(await api('integrations'),null,2)));for(const [label,path] of [['Read mailbox headers','mail/preview'],['List n8n workflows','n8n/workflows']]){const b=el('button',label);b.onclick=async()=>{try{out.textContent=JSON.stringify(await api(path),null,2)}catch(e){showError(e)}};c.append(b)}c.append(out);return}if(p==='conversations'){await conversationsPage(c);return}if(p==='assistant'){const out=el('pre');c.append(el('p','Local retrieval by default. Hosted AI is optional and must be explicitly configured.'),form([['prompt','textarea']],async v=>{const d=await api('chat','POST',v);out.textContent=d.mode+'\n\n'+d.answer}),out);const speech=el('button','Read response aloud');speech.onclick=()=>{if(!window.speechSynthesis)return showError(Error('Speech synthesis unavailable'));speechSynthesis.speak(new SpeechSynthesisUtterance(out.textContent))};const mic=el('button','Dictate prompt');mic.onclick=()=>{const R=window.SpeechRecognition||window.webkitSpeechRecognition;if(!R)return showError(Error('Speech recognition unavailable'));const r=new R();r.lang='en-GB';r.onresult=e=>{c.querySelector('textarea').value=e.results[0][0].transcript};r.onerror=()=>showError(Error('Speech recognition failed'));r.start()};c.append(el('p','Voice uses browser speech services; audio may be processed by your browser provider.'),mic,speech);return}if(p==='approvals'){const out=el('div');c.append(form([['action','text'],['payload','textarea']],async v=>{await api('approvals','POST',{action:v.action,payload:JSON.parse(v.payload)});await page(p)}),el('p','Actions: email.send, deployment.request, record.change. Approval does not execute anything.'),out);for(const a of await api('approvals')){const box=el('div');box.className='card';box.append(el('pre',JSON.stringify(a,null,2)));if(a.status==='pending'&&a.actor!==user.id&&['admin','leadership'].includes(user.role)){for(const decision of ['approved','rejected']){const b=el('button',decision);b.onclick=async()=>{try{await api('approvals/'+a.id+'/decision','POST',{decision,payload_hash:a.payload_hash});await page(p)}catch(e){showError(e)}};box.append(b)}}out.append(box)}return}if(p==='public monitoring'||p==='public github'){const out=el('pre');const b=el('button','Run read-only check');b.onclick=async()=>{try{out.textContent=JSON.stringify(await api(p==='public monitoring'?'monitor/public':'github/public'),null,2)}catch(e){showError(e)}};c.append(el('p','Optional public network reads; disabled by default.'),b,out);return}if(p==='audit'){c.append(el('pre',JSON.stringify(await api('audit'),null,2)));return}const out=el('pre',JSON.stringify(await api('records/'+p),null,2));c.append(out);if(user.role==='admin')c.append(form([['name','text'],['status','text'],['notes','textarea']],async v=>{await api('records','POST',{...v,kind:p});await page(p)}))}catch(e){showError(e)}}function enter(){ $('login').hidden=true;$('workspace').hidden=false;$('logout').hidden=false;const nav=$('nav');nav.replaceChildren();for(const p of ['overview','briefing','assistant','conversations','knowledge',...modules.filter(x=>user.role==='admin'||!['sales','finance','hr','support'].includes(x)),'approvals',...(user.role==='admin'?['public monitoring','public github','automation catalog','workflow history','agent profiles','integrations']:[]),...(['admin','leadership'].includes(user.role)?['audit']:[])]){const b=el('button',p[0].toUpperCase()+p.slice(1));b.onclick=()=>page(p);nav.append(b)}page('overview')}$('loginForm').onsubmit=async e=>{e.preventDefault();try{await api('login','POST',Object.fromEntries(new FormData(e.target)));user=await api('me');enter()}catch(e){showError(e)}};$('logout').onclick=async()=>{try{await api('logout','POST');location.reload()}catch(e){showError(e)}};api('me').then(u=>{user=u;enter()}).catch(()=>{});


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
        detail.replaceChildren(el('h2', title), history, prompt, remove);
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
    for (const name of ['operations', 'sales', 'support', 'projects', 'finance', 'hr', 'executive']) {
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
        card.append(output);
        container.append(card);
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
