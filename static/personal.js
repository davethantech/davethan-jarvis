/* Authenticated assistant UI. Microphone and display sessions are foreground-only. */
let disposeAssistant = () => {};
if (navigator.serviceWorker && window.isSecureContext) {
    navigator.serviceWorker.register('/jarvis-sw.js').catch(() => {});
}

function assistantButton(label, handler) {
    const button = el('button', label);
    button.type = 'button';
    button.onclick = handler;
    return button;
}

function assistantSelect(label, values) {
    const element = el('label', label);
    const select = el('select');
    for (const [value, text] of values) {
        const option = el('option', text);
        option.value = value;
        select.append(option);
    }
    element.append(select);
    return [element, select];
}

async function readAssistantStream(response, consume) {
    if (!response.ok) {
        const error = await response.json();
        throw Error(typeof error.detail === 'string' ? error.detail : 'Conversation unavailable');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    try {
        for (;;) {
            const part = await reader.read();
            if (part.done) break;
            buffer += decoder.decode(part.value, {stream: true});
            let newline;
            while ((newline = buffer.indexOf('\n')) !== -1) {
                const event = JSON.parse(buffer.slice(0, newline));
                buffer = buffer.slice(newline + 1);
                consume(event);
            }
        }
    } finally {
        reader.releaseLock();
    }
}

function personalAssistantPage(container) {
    const view = el('section');
    view.className = 'personal-assistant';
    const hero = el('div');
    hero.className = 'assistant-hero';
    const orb = el('div');
    orb.className = 'assistant-orb';
    orb.setAttribute('aria-hidden', 'true');
    orb.append(el('i'), el('i'), el('i'));
    const status = el('p', 'Ready');
    status.setAttribute('role', 'status');
    const intro = el('div');
    intro.append(el('h2', 'Personal command centre'), status);
    hero.append(orb, intro);
    view.append(hero);
    container.append(view);
    const account = user;
    let active = true;
    let request = null;
    let recognition = null;
    let display = null;
    let capturing = false;
    let notificationTimer = null;
    let speaking = 0;
    let speechEpoch = 0;
    let priorApprovals = null;
    let screenOcr = false;
    let briefingCheck = false;
    let preferences = {mode: 'focused', voice: '', speech_rate: 1, speak_replies: false, daily_briefing: false, speak_alerts: false};

    function state(value, text) {
        view.dataset.state = value;
        if (text) status.textContent = text;
    }

    function stopSpeech() {
        speechEpoch++;
        speaking = 0;
        window.speechSynthesis?.cancel();
    }

    function interrupt() {
        request?.abort();
        request = null;
        stopSpeech();
        if (recognition) {
            const current = recognition;
            recognition = null;
            try { current.abort(); } catch { /* An ended recognizer has nothing to cancel. */ }
        }
        if (active) {
            send.disabled = false;
            thread.disabled = false;
            state('idle', 'Interrupted');
        }
    }

    function speak(text) {
        if (!active || !text.trim() || !window.speechSynthesis || !window.SpeechSynthesisUtterance) return;
        const message = new SpeechSynthesisUtterance(text);
        const epoch = speechEpoch;
        const voice = (speechSynthesis.getVoices?.() || []).find(item => item.voiceURI === preferences.voice);
        if (voice) message.voice = voice;
        message.rate = Math.max(0.7, Math.min(1.4, preferences.speech_rate * (preferences.mode === 'executive' ? 1.08 : 1)));
        speaking++;
        message.onstart = () => {
            if (epoch === speechEpoch) state('speaking', 'Speaking');
        };
        const finishSpeech = () => {
            if (epoch !== speechEpoch) return;
            speaking = Math.max(0, speaking - 1);
            if (!speaking && !request) state('idle', 'Ready');
        };
        message.onend = finishSpeech;
        message.onerror = finishSpeech;
        speechSynthesis.speak(message);
    }

    const threadRow = el('div');
    threadRow.className = 'assistant-controls';
    const [threadLabel, thread] = assistantSelect('Conversation', [['', 'New conversation']]);
    const chat = el('div');
    chat.className = 'assistant-transcript';
    const prompt = el('form');
    const promptLabel = el('label', 'Message');
    const input = el('textarea');
    input.required = true;
    input.maxLength = 4000;
    promptLabel.append(input);
    const controls = el('div');
    controls.className = 'assistant-controls';
    const send = el('button', 'Send');
    send.type = 'submit';
    const mic = assistantButton('Dictate', () => listen(false));
    const wake = assistantButton('Listen for “Hey Jarvis”', () => listen(true));
    controls.append(send, mic, wake, assistantButton('Interrupt', interrupt));
    prompt.append(promptLabel, controls);

    async function loadHistory() {
        if (request) interrupt();
        chat.replaceChildren();
        const selected = thread.value;
        const turns = selected ? await api('conversations/' + selected) : [];
        if (!active || request || selected !== thread.value) return;
        for (const turn of turns) {
            chat.append(el('p', turn.prompt), el('pre', turn.answer));
        }
    }

    function addThread(id, title) {
        const option = el('option', title);
        option.value = id;
        thread.append(option);
    }
    thread.onchange = () => loadHistory().catch(showError);
    threadRow.append(threadLabel, assistantButton('New conversation', () => {
        thread.value = '';
        loadHistory().catch(showError);
    }));
    view.append(threadRow, chat, prompt);

    prompt.onsubmit = async event => {
        event.preventDefault();
        if (request || !active || !input.value.trim()) return;
        stopSpeech();
        const text = input.value.trim();
        input.value = '';
        const abort = new AbortController();
        request = abort;
        send.disabled = true;
        thread.disabled = true;
        const answer = el('pre');
        chat.append(el('p', text), answer);
        state('thinking', 'Retrieving sources');
        try {
            if (!thread.value) {
                const title = text.slice(0, 80);
                const created = await api('conversations', 'POST', {title});
                if (!active || request !== abort) return;
                addThread(created.id, title);
                thread.value = created.id;
            }
            const response = await fetch('/api/conversations/' + thread.value + '/stream', {
                method: 'POST', signal: abort.signal,
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': account.csrf},
                body: JSON.stringify({prompt: text}),
            });
            await readAssistantStream(response, event => {
                if (!active || request !== abort || event.type !== 'text') return;
                answer.textContent += event.text;
                if (preferences.speak_replies) speak(event.text);
            });
        } catch (error) {
            if (active && request === abort && error.name !== 'AbortError') showError(error);
        } finally {
            if (request === abort) {
                request = null;
                send.disabled = false;
                thread.disabled = false;
                if (!speaking) state('idle', 'Ready');
            }
        }
    };

    function listen(wakeOnly) {
        const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Speech) return state('idle', 'Speech recognition is unavailable');
        interrupt();
        thread.disabled = false;
        const engine = new Speech();
        recognition = engine;
        engine.lang = document.documentElement.lang || 'en';
        engine.continuous = wakeOnly;
        engine.interimResults = !wakeOnly;
        engine.onsoundstart = () => {
            if (recognition === engine) state('voice', 'Voice detected');
        };
        engine.onresult = event => {
            if (!active || recognition !== engine) return;
            const result = event.results[event.resultIndex || 0];
            let text = result[0].transcript;
            if (wakeOnly) {
                if (!/\bhey jarvis\b/i.test(text)) return;
                text = text.replace(/^.*?\bhey jarvis\b[,\s]*/i, '');
            }
            input.value = text.slice(0, 4000);
            if (result.isFinal !== false || wakeOnly) {
                recognition = null;
                engine.stop?.();
                state('idle', text ? 'Review the transcript and send when ready' : 'Wake phrase heard. Choose Dictate to speak');
            }
        };
        engine.onerror = () => {
            if (recognition === engine) {
                recognition = null;
                state('idle', 'Microphone unavailable or permission denied');
            }
        };
        engine.onend = () => {
            if (recognition === engine) {
                recognition = null;
                state('idle', 'Listening ended');
            }
        };
        try {
            state('listening', wakeOnly ? 'Listening for “Hey Jarvis” in this tab' : 'Listening');
            engine.start();
        } catch {
            recognition = null;
            state('idle', 'Could not start the microphone');
        }
    }

    const extras = el('div');
    extras.className = 'assistant-controls';
    const preview = el('video');
    preview.hidden = true;
    preview.autoplay = true;
    preview.muted = true;
    preview.playsInline = true;
    const screenButton = assistantButton('Preview a screen', toggleScreen);
    const screenInfo = el('p');
    screenInfo.hidden = true;
    const analyze = assistantButton('Extract text from one frame', async () => {
        if (!display || !preview.videoWidth || !window.confirm(
            'Send one frame of this preview to the Jarvis server for text extraction?'
        )) return;
        const screen = display;
        const canvas = el('canvas');
        const ratio = Math.min(1, 1024 / preview.videoWidth, 768 / preview.videoHeight);
        canvas.width = Math.max(1, Math.round(preview.videoWidth * ratio));
        canvas.height = Math.max(1, Math.round(preview.videoHeight * ratio));
        canvas.getContext('2d').drawImage(preview, 0, 0, canvas.width, canvas.height);
        const png = canvas.toDataURL('image/png').split(',')[1];
        if (!png || png.length > 160000) return state('idle', 'Frame is too large. Select a smaller window.');
        analyze.disabled = true;
        try {
            const result = await api('assistant/screen-text', 'POST', {png_base64: png});
            if (!active || display !== screen) return;
            input.value = result.text.slice(0, 4000);
            state('idle', 'Review the extracted screen text before sending');
        } catch (error) {
            if (active && display === screen) showError(error);
        } finally {
            analyze.disabled = false;
        }
    });
    analyze.hidden = true;
    async function screenEvent(event) {
        await api('assistant/screen-events', 'POST', {event});
    }
    function stopScreen() {
        if (!display) return;
        const stream = display;
        display = null;
        for (const track of stream.getTracks()) track.stop();
        preview.srcObject = null;
        preview.hidden = true;
        analyze.hidden = true;
        screenInfo.hidden = true;
        screenButton.textContent = 'Preview a screen';
        screenEvent('stopped').catch(() => {});
    }
    async function toggleScreen() {
        if (display) return stopScreen();
        if (capturing) return;
        if (!navigator.mediaDevices?.getDisplayMedia) return state('idle', 'Screen capture is unavailable');
        capturing = true;
        try {
            const stream = await navigator.mediaDevices.getDisplayMedia({video: true, audio: false});
            if (!active || document.hidden) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            display = stream;
            stream.getVideoTracks()[0].addEventListener('ended', stopScreen, {once: true});
            await screenEvent('started');
            if (!active || display !== stream) return;
            preview.srcObject = stream;
            preview.hidden = false;
            analyze.hidden = !screenOcr;
            screenInfo.hidden = false;
            screenInfo.textContent = screenOcr
                ? 'Screen preview is local until you explicitly send one frame for text extraction.'
                : 'Local screen preview only. No images are uploaded.';
            screenButton.textContent = 'Stop screen preview';
        } catch {
            stopScreen();
            state('idle', 'Screen preview was unavailable or declined');
        } finally {
            capturing = false;
        }
    }

    async function briefing(summary) {
        if (!summary) summary = await api('briefing');
        if (!active) return;
        const counts = Object.entries(summary.counts).map(([name, count]) => name + ': ' + count);
        const text = 'Executive briefing. ' + (counts.join('. ') || 'No records in the available modules.') +
            (summary.pending_approvals == null ? '' : '. Pending approvals: ' + summary.pending_approvals);
        chat.append(el('pre', text));
        speak(text);
    }
    const notify = assistantButton('Enable spoken updates in this tab', () => {
        if (notificationTimer !== null) {
            clearInterval(notificationTimer);
            notificationTimer = null;
            notify.textContent = 'Enable spoken updates in this tab';
            return;
        }
        if (!preferences.daily_briefing && !preferences.speak_alerts) return state('idle', 'Choose spoken updates in preferences first');
        if (!window.speechSynthesis) return state('idle', 'Speech playback is unavailable');
        const tick = async () => {
            if (!active || document.hidden || request || recognition || speaking || briefingCheck) return;
            briefingCheck = true;
            try {
                const today = new Date().toLocaleDateString('en-CA');
                const key = 'jarvis-briefing-day:' + account.id;
                const due = preferences.daily_briefing && new Date().getHours() >= 8 && localStorage.getItem(key) !== today;
                if (!due && !preferences.speak_alerts) return;
                const summary = await api('briefing');
                if (!active || document.hidden || notificationTimer === null || request || recognition || speaking) return;
                if (due && localStorage.getItem(key) !== today) {
                    localStorage.setItem(key, today);
                    await briefing(summary);
                } else if (preferences.speak_alerts && typeof summary.pending_approvals === 'number' &&
                    priorApprovals !== null && summary.pending_approvals > priorApprovals) {
                    speak('New items are awaiting your approval.');
                }
                priorApprovals = summary.pending_approvals;
            } catch (error) {
                if (active) showError(error);
            } finally {
                briefingCheck = false;
            }
        };
        notificationTimer = setInterval(tick, 60_000);
        notify.textContent = 'Disable spoken updates in this tab';
        tick();
    });
    extras.append(assistantButton('Read executive briefing', () => briefing().catch(showError)), notify, screenButton);
    view.append(extras, screenInfo, preview, analyze);

    const settings = el('details');
    settings.append(el('summary', 'Voice and privacy preferences'));
    const fields = el('form');
    const [modeLabel, mode] = assistantSelect('Assistant mode', [['focused', 'Focused'], ['conversational', 'Conversational'], ['executive', 'Executive']]);
    const [voiceLabel, voice] = assistantSelect('Voice', [['', 'Browser default']]);
    const [rateLabel, rate] = assistantSelect('Speech pace', [['0.85', 'Slow'], ['1', 'Normal'], ['1.15', 'Fast']]);
    function checkbox(title) {
        const label = el('label', title);
        const box = el('input');
        box.type = 'checkbox';
        label.append(box);
        return [label, box];
    }
    const [speakLabel, autoSpeak] = checkbox('Speak replies as passages arrive');
    const [dailyLabel, daily] = checkbox('Daily briefing after 08:00 local time');
    const [alertsLabel, alerts] = checkbox('Announce new pending approvals');
    fields.append(modeLabel, voiceLabel, rateLabel, speakLabel, dailyLabel, alertsLabel, el('button', 'Save preferences'));
    fields.onsubmit = async event => {
        event.preventDefault();
        try {
            preferences = await api('assistant/preferences', 'PUT', {
                mode: mode.value, voice: voice.value, speech_rate: Number(rate.value),
                speak_replies: autoSpeak.checked, daily_briefing: daily.checked, speak_alerts: alerts.checked,
            });
            if (active) {
                view.dataset.mode = preferences.mode;
                state('idle', 'Preferences saved');
            }
        } catch (error) { showError(error); }
    };
    function voices() {
        const selected = voice.value || preferences.voice;
        voice.replaceChildren(new Option('Browser default', ''));
        for (const item of window.speechSynthesis?.getVoices?.() || []) {
            voice.append(new Option(item.name + ' · ' + item.lang, item.voiceURI));
        }
        if ([...voice.options].some(option => option.value === selected)) voice.value = selected;
    }
    window.speechSynthesis?.addEventListener?.('voiceschanged', voices);
    settings.append(fields, el('p', 'The browser may use a speech provider. Listening stops when this view or tab is left.'));
    view.append(settings);

    const desktop = el('details');
    desktop.hidden = true;
    desktop.append(el('summary', 'Windows companion'));
    const [desktopLabel, action] = assistantSelect('Desktop action', [['calculator', 'Open Calculator'], ['windows_settings', 'Open Windows Settings']]);
    desktop.append(desktopLabel, assistantButton('Request desktop action', async () => {
        try {
            await api('assistant/desktop', 'POST', {action: action.value});
            state('idle', 'Request queued for two minutes. Confirm locally in the companion.');
        } catch (error) { showError(error); }
    }));
    view.append(desktop);

    function hidden() {
        if (!document.hidden) return;
        interrupt();
        thread.disabled = false;
        stopScreen();
    }
    document.addEventListener('visibilitychange', hidden);
    disposeAssistant = () => {
        active = false;
        interrupt();
        stopScreen();
        clearInterval(notificationTimer);
        document.removeEventListener('visibilitychange', hidden);
        window.speechSynthesis?.removeEventListener?.('voiceschanged', voices);
        disposeAssistant = () => {};
    };
    Promise.all([api('assistant/preferences'), api('conversations'), api('assistant/capabilities')]).then(([saved, threads, capabilities]) => {
        if (!active) return;
        preferences = saved;
        mode.value = saved.mode;
        view.dataset.mode = saved.mode;
        rate.value = [...rate.options].some(item => Number(item.value) === saved.speech_rate) ? String(saved.speech_rate) : '1';
        autoSpeak.checked = saved.speak_replies;
        daily.checked = saved.daily_briefing;
        alerts.checked = saved.speak_alerts;
        desktop.hidden = !capabilities.desktop;
        screenOcr = capabilities.screen_ocr;
        if (display) {
            analyze.hidden = !screenOcr;
            screenInfo.textContent = screenOcr
                ? 'Screen preview is local until you explicitly send one frame for text extraction.'
                : 'Local screen preview only. No images are uploaded.';
        }
        voices();
        for (const item of threads) addThread(item.id, item.title);
    }).catch(error => { if (active) showError(error); });
}
