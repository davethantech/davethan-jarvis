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
    let voiceConversation = false;
    let voiceRestartTimer = null;
    let display = null;
    let capturing = false;
    let notificationTimer = null;
    let speaking = 0;
    let speechEpoch = 0;
    let priorInbox = null;
    const inbox = el('p');
    inbox.setAttribute('aria-live', 'polite');

    async function refreshInbox() {
        const counts = await api('assistant/inbox');
        if (!active) return counts;
        const approvals = counts.pending_approvals;
        inbox.textContent = 'Desktop requests: ' + counts.desktop_requests +
            (approvals == null ? '' : ' · Pending approvals: ' + approvals);
        return counts;
    }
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

    function stopRecognition() {
        const current = recognition;
        recognition = null;
        if (!current) return;
        current.onend = null;
        current.onerror = null;
        current.onresult = null;
        try { current.abort(); } catch { /* An ended recognizer has nothing to cancel. */ }
    }

    function updateVoiceControls() {
        voiceStart.disabled = voiceConversation;
        voiceStop.disabled = !voiceConversation;
        voiceStart.setAttribute('aria-pressed', String(voiceConversation));
    }

    function stopVoiceConversation(message) {
        voiceConversation = false;
        clearTimeout(voiceRestartTimer);
        voiceRestartTimer = null;
        request?.abort();
        request = null;
        send.disabled = false;
        thread.disabled = false;
        stopRecognition();
        stopSpeech();
        updateVoiceControls();
        if (active && message) state('idle', message);
    }

    function scheduleVoiceRecognition() {
        clearTimeout(voiceRestartTimer);
        if (!voiceConversation || !active || request || speaking || recognition) return;
        voiceRestartTimer = setTimeout(() => {
            voiceRestartTimer = null;
            startVoiceRecognition();
        }, 350);
    }

    function startVoiceRecognition() {
        if (!voiceConversation || !active || request || speaking || recognition) return;
        const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Speech) {
            stopVoiceConversation('Browser speech recognition is unavailable. Use Dictate or type instead.');
            return;
        }
        const engine = new Speech();
        recognition = engine;
        engine.lang = document.documentElement.lang || 'en';
        engine.continuous = true;
        engine.interimResults = true;
        engine.onsoundstart = () => {
            if (recognition === engine) state('voice', 'Voice detected · listening');
        };
        engine.onresult = event => {
            if (!active || !voiceConversation || recognition !== engine) return;
            let transcript = '';
            for (let index = event.resultIndex || 0; index < event.results.length; index++) {
                const result = event.results[index];
                if (result.isFinal) transcript += result[0].transcript + ' ';
            }
            transcript = transcript.trim().slice(0, 4000);
            if (!transcript) return;
            input.value = transcript;
            recognition = null;
            engine.onend = null;
            try { engine.stop(); } catch { /* The final result already ended recognition. */ }
            prompt.requestSubmit();
        };
        engine.onerror = event => {
            if (recognition !== engine) return;
            if (['not-allowed', 'service-not-allowed', 'audio-capture'].includes(event.error)) {
                stopVoiceConversation('Microphone permission or hardware unavailable. Voice conversation stopped.');
            } else {
                state('listening', 'Listening · waiting for speech');
            }
        };
        engine.onend = () => {
            if (recognition === engine) recognition = null;
            scheduleVoiceRecognition();
        };
        try {
            state('listening', 'Listening · microphone active in this tab');
            engine.start();
        } catch {
            if (recognition === engine) recognition = null;
            stopVoiceConversation('Could not start the microphone. Check browser permission.');
        }
    }

    function startVoiceConversation() {
        const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Speech) {
            state('idle', 'Browser speech recognition is unavailable. Use Dictate or type instead.');
            return;
        }
        stopHosted();
        interrupt();
        voiceConversation = true;
        updateVoiceControls();
        state('listening', window.speechSynthesis
            ? 'Voice conversation active · listening in this tab'
            : 'Listening · browser speech output is unavailable');
        startVoiceRecognition();
    }

    function interrupt() {
        voiceConversation = false;
        clearTimeout(voiceRestartTimer);
        voiceRestartTimer = null;
        request?.abort();
        request = null;
        stopSpeech();
        stopRecognition();
        if (active) {
            send.disabled = false;
            thread.disabled = false;
            updateVoiceControls();
            state('idle', 'Interrupted');
        }
    }

    function pauseSpeech() {
        if (!window.speechSynthesis?.speaking) {
            state('idle', 'No browser speech is playing');
            return;
        }
        window.speechSynthesis.pause();
        state('speaking', 'Speech paused');
    }

    function resumeSpeech() {
        if (!window.speechSynthesis?.paused) {
            state('idle', 'Browser speech is not paused');
            return;
        }
        window.speechSynthesis.resume();
        state('speaking', 'Speaking');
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
            if (!speaking && !request) {
                if (voiceConversation) scheduleVoiceRecognition();
                else state('idle', 'Ready');
            }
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
    const wake = assistantButton('Try “Hey Jarvis” in this tab', () => listen(true));
    const voiceStart = assistantButton('Start voice conversation', startVoiceConversation);
    const voiceStop = assistantButton('Stop voice conversation', () => stopVoiceConversation('Voice conversation stopped'));
    const pause = assistantButton('Pause speech', pauseSpeech);
    const resume = assistantButton('Resume speech', resumeSpeech);
    voiceStop.disabled = true;
    voiceStart.setAttribute('aria-pressed', 'false');
    controls.append(send, mic, wake, voiceStart, voiceStop, pause, resume, assistantButton('Interrupt', interrupt));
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
        stopHosted();
        stopRecognition();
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
                if (preferences.speak_replies || voiceConversation) speak(event.text);
            });
        } catch (error) {
            if (active && request === abort && error.name !== 'AbortError') showError(error);
        } finally {
            if (request === abort) {
                request = null;
                send.disabled = false;
                thread.disabled = false;
                if (voiceConversation && !speaking) scheduleVoiceRecognition();
                else if (!speaking) state('idle', 'Ready');
            }
        }
    };

    function listen(wakeOnly) {
        stopHosted();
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
            if (!active || document.hidden || request || recognition || hostedSession || speaking || briefingCheck) return;
            briefingCheck = true;
            try {
                const today = new Date().toLocaleDateString('en-CA');
                const key = 'jarvis-briefing-day:' + account.id;
                const due = preferences.daily_briefing && new Date().getHours() >= 8 && localStorage.getItem(key) !== today;
                if (!due && !preferences.speak_alerts) return;
                const [counts, summary] = await Promise.all([refreshInbox(), due ? api('briefing') : null]);
                if (!active || document.hidden || notificationTimer === null || request || recognition || hostedSession || speaking) return;
                if (due && localStorage.getItem(key) !== today) {
                    localStorage.setItem(key, today);
                    await briefing(summary);
                } else if (preferences.speak_alerts && priorInbox) {
                    const messages = [];
                    if (counts.pending_approvals > priorInbox.pending_approvals) messages.push('New items are awaiting your approval.');
                    if (counts.desktop_requests > priorInbox.desktop_requests) messages.push('A desktop action is ready for local review.');
                    if (messages.length) speak(messages.join(' '));
                }
                priorInbox = counts;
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
    const refreshNotices = assistantButton('Refresh notifications', () => refreshInbox().catch(showError));
    view.append(extras, inbox, refreshNotices, screenInfo, preview, analyze);
    refreshInbox().then(counts => { priorInbox = counts; }).catch(showError);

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
    const [alertsLabel, alerts] = checkbox('Announce new approvals and desktop requests');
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
    settings.append(fields, el('p', 'Browser speech uses the capabilities available on this device. Microphone access is active only after you start it and stops when this view or tab is left. No background or operating-system wake-word listener is running.'));
    view.append(settings);

    const desktop = el('details');
    desktop.hidden = true;
    desktop.append(el('summary', 'Windows companion'));
    const [desktopLabel, action] = assistantSelect('Desktop action', [['calculator', 'Open Calculator'], ['windows_settings', 'Open Windows Settings'], ['notepad', 'Open Notepad'], ['display_settings', 'Open Display Settings']]);
    desktop.append(desktopLabel, assistantButton('Request desktop action', async () => {
        try {
            await api('assistant/desktop', 'POST', {action: action.value});
            state('idle', 'Request queued for two minutes. Confirm locally in the companion.');
            await refreshInbox();
        } catch (error) { showError(error); }
    }));
    view.append(desktop);

    const hosted = el('details');
    hosted.className = 'assistant-setup';
    hosted.append(el('summary', 'Assistant setup'));
    const setupKey = 'jarvis-assistant-setup:' + account.id;
    try { hosted.open = localStorage.getItem(setupKey) !== 'complete'; } catch { /* Storage can be disabled. */ }
    const steps = el('ol');
    steps.append(
        el('li', 'Start with text or choose a voice mode below.'),
        el('li', 'Review your voice and privacy preferences. Microphone and screen access each require your permission.'),
        el('li', 'If you use Windows, install the companion from the staging release and confirm desktop requests in its tray.'),
    );
    hosted.append(steps, assistantButton('Finish setup', () => {
        try { localStorage.setItem(setupKey, 'complete'); } catch { /* Setup remains available. */ }
        hosted.open = false;
    }));
    view.prepend(hosted);
    const hostedAvailability = el('p', 'Checking hosted voice availability');
    hosted.append(hostedAvailability);
    const hostedControls = el('div');
    hostedControls.hidden = true;
    hosted.append(hostedControls);
    hostedControls.append(el('p', 'Choose a voice and style, then start and allow your microphone. Audio goes directly to the voice provider until you stop or leave this page.'));
    const [hostedVoiceLabel, hostedVoice] = assistantSelect('Hosted voice', [['marin', 'Marin'], ['cedar', 'Cedar'], ['alloy', 'Alloy']]);
    const [hostedModeLabel, hostedMode] = assistantSelect('Conversation style', [['focused', 'Focused'], ['executive', 'Executive'], ['friendly', 'Friendly']]);
    hostedVoice.setAttribute('aria-label', 'Hosted voice');
    hostedMode.setAttribute('aria-label', 'Conversation style');
    const [enterpriseLabel, shareEnterprise] = checkbox('Allow approved company context in this call');
    enterpriseLabel.hidden = true;
    const enterpriseHelp = el('p', 'Shares authorized excerpts and status with the voice provider. Select a conversation above to share its eligible history.');
    enterpriseHelp.hidden = true;
    const reviews = el('section');
    reviews.setAttribute('aria-label', 'Voice action review');
    const citations = el('ul');
    citations.setAttribute('aria-label', 'Hosted voice sources');
    const outcome = el('p');
    outcome.setAttribute('aria-live', 'polite');
    const playback = el('audio');
    playback.autoplay = true;
    let hostedSession = null;
    const hostedEndpoint = 'assistant/hosted-voice/';
    const csrf = account.csrf;

    async function releaseGrant(grant) {
        try {
            await fetch('/api/' + hostedEndpoint + 'close', {
                method: 'POST', keepalive: true,
                headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
                body: JSON.stringify({grant}),
            });
        } catch { /* The server expires the lease if the client disconnects. */ }
    }

    function stopHosted(message) {
        const session = hostedSession;
        hostedSession = null;
        if (!session) return;
        clearTimeout(session.timer);
        session.stream?.getTracks().forEach(track => track.stop());
        session.peer?.close();
        playback.srcObject = null;
        reviews.replaceChildren();
        citations.replaceChildren();
        outcome.textContent = '';
        shareEnterprise.checked = false;
        hostedStart.disabled = false;
        hostedStop.disabled = true;
        hostedInterrupt.disabled = true;
        if (session.grant) void releaseGrant(session.grant);
        if (message) state('idle', message);
    }

    function showReview(session, call, review) {
        const labels = {
            request_agent_job: 'Queue departmental agent job',
            request_approval: 'Submit record-change approval request',
            request_desktop: 'Send Windows request for separate local confirmation',
        };
        if (!labels[review.name]) return;
        const card = el('div');
        card.className = 'card';
        card.append(el('strong', labels[review.name]));
        for (const [key, value] of Object.entries(review.details)) {
            card.append(el('p', key.replaceAll('_', ' ') + ' · ' + value));
        }
        const approve = assistantButton('Confirm voice request', async event => {
            if (!event.isTrusted || hostedSession !== session) return;
            approve.disabled = decline.disabled = true;
            try {
                const result = await api(hostedEndpoint + 'confirm', 'POST', {grant: session.grant, call_id: call});
                if (hostedSession === session) outcome.textContent = 'Request submitted. Reference ' + result.id + '.';
            } catch (error) {
                if (hostedSession === session) showError(error);
            } finally {
                card.remove();
            }
        });
        const decline = assistantButton('Dismiss voice request', async () => {
            approve.disabled = decline.disabled = true;
            try {
                await api(hostedEndpoint + 'dismiss', 'POST', {grant: session.grant, call_id: call});
            } catch (error) {
                if (hostedSession === session) showError(error);
            } finally {
                card.remove();
            }
        });
        card.append(approve, decline);
        reviews.append(card);
        card.scrollIntoView({block: 'nearest'});
    }

    async function handleToolResponse(session, response) {
        if (!session.enterprise || response?.status !== 'completed' || !Array.isArray(response.output)) return;
        const calls = response.output.filter(item => item?.type === 'function_call').slice(0, 12);
        let handled = 0;
        for (const call of calls) {
            if (hostedSession !== session || session.events.readyState !== 'open') return;
            if (typeof call.call_id !== 'string' || session.seenCalls.has(call.call_id)) continue;
            if (session.seenCalls.size >= 12) break;
            session.seenCalls.add(call.call_id);
            handled++;
            let output;
            try {
                output = await api(hostedEndpoint + 'tool', 'POST', {
                    grant: session.grant, call_id: call.call_id, name: call.name, arguments: call.arguments,
                });
            } catch {
                output = {status: 'unavailable', message: 'This tool is unavailable for this session or account.'};
            }
            if (hostedSession !== session || session.events.readyState !== 'open') return;
            if (call.name === 'search_knowledge' && Array.isArray(output.data?.sources)) {
                citations.replaceChildren(...output.data.sources.map(
                    source => el('li', '[' + source.id + '] ' + source.title)
                ));
            }
            if (output.status === 'confirmation_required') {
                showReview(session, call.call_id, output.review);
                output = {status: 'confirmation_required', message: 'Ask the user to review on screen.'};
            }
            session.events.send(JSON.stringify({type: 'conversation.item.create', item: {
                type: 'function_call_output', call_id: call.call_id, output: JSON.stringify(output),
            }}));
        }
        if (handled && hostedSession === session && session.events.readyState === 'open') {
            session.events.send(JSON.stringify({type: 'response.create', response: {tool_choice: 'none'}}));
        }
    }

    const hostedStart = assistantButton('Start hosted voice', async () => {
        if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) {
            return state('idle', 'Hosted voice needs a secure browser with WebRTC');
        }
        interrupt();
        const session = {
            peer: null, stream: null, grant: null, timer: null, seenCalls: new Set(),
            enterprise: shareEnterprise.checked, conversation: Number(thread.value) || null,
        };
        hostedSession = session;
        hostedStart.disabled = true;
        hostedStop.disabled = false;
        state('listening', 'Waiting for microphone permission');
        session.timer = setTimeout(() => stopHosted('Hosted voice setup timed out'), 30_000);
        try {
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: {echoCancellation: true, noiseSuppression: true}, video: false,
            });
            if (hostedSession !== session) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            session.stream = stream;
            state('listening', 'Connecting hosted voice');
            const peer = session.peer = new RTCPeerConnection();
            peer.ontrack = event => {
                if (hostedSession === session) {
                    playback.srcObject = event.streams[0] || new MediaStream([event.track]);
                    playback.play().catch(() => {
                        if (hostedSession === session) {
                            playback.controls = true;
                            state('idle', 'Press play to enable hosted audio');
                        }
                    });
                }
            };
            peer.onconnectionstatechange = () => {
                if (hostedSession === session && peer.connectionState === 'failed') {
                    stopHosted('Hosted voice connection ended');
                }
            };
            for (const track of stream.getAudioTracks()) {
                track.onended = () => {
                    if (hostedSession === session) stopHosted('Microphone access ended');
                };
                peer.addTrack(track, stream);
            }
            const events = session.events = peer.createDataChannel('oai-events');
            events.onopen = () => {
                if (hostedSession === session) {
                    hostedInterrupt.disabled = false;
                    state('listening', 'Hosted microphone active');
                }
            };
            events.onmessage = event => {
                if (hostedSession !== session) return;
                let data;
                try { data = JSON.parse(event.data); } catch { return; }
                if (data?.type === 'response.done') {
                    handleToolResponse(session, data.response).catch(() => {
                        if (hostedSession === session) state('listening', 'Voice tool response could not be delivered');
                    });
                }
                if (data?.type === 'output_audio_buffer.started') state('speaking', 'Jarvis is speaking');
                if (['input_audio_buffer.speech_started', 'output_audio_buffer.stopped',
                    'output_audio_buffer.cleared'].includes(data?.type)) state('listening', 'Hosted microphone active');
            };
            const offer = await peer.createOffer();
            await peer.setLocalDescription(offer);
            if (hostedSession !== session) return;
            const {grant} = await api(hostedEndpoint + 'grant', 'POST', {
                consent: true, voice: hostedVoice.value, personality: hostedMode.value,
                ...(session.enterprise ? {enterprise: true, conversation_id: session.conversation} : {}),
            });
            if (hostedSession !== session) return void releaseGrant(grant);
            session.grant = grant;
            const {sdp, seconds} = await api(hostedEndpoint + 'offer', 'POST', {grant, sdp: peer.localDescription.sdp});
            if (hostedSession !== session) return;
            clearTimeout(session.timer);
            session.timer = setTimeout(() => stopHosted('Hosted voice time limit reached'), seconds * 1000);
            await peer.setRemoteDescription({type: 'answer', sdp});
        } catch (error) {
            if (hostedSession === session) {
                stopHosted('Hosted voice could not start');
                showError(error);
            }
        }
    });
    const hostedStop = assistantButton('Stop hosted voice', () => stopHosted('Hosted microphone off'));
    const hostedInterrupt = assistantButton('Interrupt hosted reply', () => {
        const events = hostedSession?.events;
        if (events?.readyState !== 'open') return;
        events.send(JSON.stringify({type: 'response.cancel'}));
        events.send(JSON.stringify({type: 'output_audio_buffer.clear'}));
        state('listening', 'Hosted microphone active');
    });
    hostedStop.disabled = hostedInterrupt.disabled = true;
    hostedControls.append(hostedVoiceLabel, hostedModeLabel, enterpriseLabel, enterpriseHelp,
        hostedStart, hostedStop, hostedInterrupt, playback, citations, reviews, outcome);
    api('assistant/hosted-voice').then(result => {
        if (!active) return;
        hostedControls.hidden = !result.enabled;
        enterpriseLabel.hidden = enterpriseHelp.hidden = !result.enterprise;
        hostedAvailability.textContent = result.enabled ? 'Hosted voice is ready' : 'Hosted voice is disabled on this server';
    }).catch(() => { hostedAvailability.textContent = 'Hosted voice availability could not be checked'; });

    function hidden() {
        if (!document.hidden) return;
        interrupt();
        stopHosted('Hosted microphone off');
        thread.disabled = false;
        stopScreen();
    }
    document.addEventListener('visibilitychange', hidden);
    disposeAssistant = () => {
        active = false;
        stopHosted();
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
