const base = ['5500', '5501'].includes(location.port) ? 'http://127.0.0.1:8000' : '/ai';
// Anonymous routing ID for this page. Each independent question gets its own session.
const userId = 'visitor-' + crypto.randomUUID();
const sessionsUrl = `${base}/apps/my_agent/users/${userId}/sessions`;

async function readEvents(response, onEvent) {
    if (!response.body) throw new Error('The assistant returned no response stream.');
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    const handle = frame => {
        const payload = frame.split(/\r?\n/).filter(line => line.startsWith('data:'))
            .map(line => line.slice(5).replace(/^ /, '')).join('\n');
        if (payload && payload !== '[DONE]') onEvent(JSON.parse(payload));
    };
    try {
        while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            const frames = (pending + value).split(/\r?\n\r?\n/);
            pending = frames.pop();
            frames.forEach(handle);
        }
        if (pending.trim()) handle(pending);
    } finally {
        await reader.cancel().catch(() => {});
        reader.releaseLock();
    }
}

async function readAnswer(response, onTool) {
    let panel = null;
    let finalText = '';
    await readEvents(response, event => {
        if (event.error || event.errorCode || event.errorMessage) {
            throw new Error('The assistant could not finish its response. Please try again.');
        }
        const parts = event.content?.parts ?? [];
        for (const part of parts) {
            if (part.functionCall) onTool(part.functionCall.name);
            const result = part.functionResponse;
            if (!event.partial && result?.name === 'present_response' && result.response?.panel) {
                panel = result.response.panel;
            }
        }
        // Older agents can return a complete text reply. Never publish a draft
        // or text that preceded another tool call if the stream ends early.
        if (event.partial || parts.some(p => p.functionCall || p.functionResponse)) {
            finalText = '';
        } else if (event.content?.role === 'model') {
            finalText = parts.filter(p => typeof p.text === 'string' && !p.thought).map(p => p.text).join('');
        }
    });
    if (panel) return { panel };
    if (finalText.trim()) return { finalText };
    throw new Error('No complete answer was returned. Please try again.');
}

export function createSession() {
    const controller = new AbortController();
    let id = crypto.randomUUID();
    let created = false;

    async function close(keepalive = false) {
        controller.abort();
        if (!created) return true;
        try {
            const response = await fetch(`${sessionsUrl}/${encodeURIComponent(id)}`, {
                method: 'DELETE', keepalive, signal: AbortSignal.timeout(10000),
            });
            return response.ok || response.status === 404;
        } catch { return false; }
    }

    async function start() {
        // Let creation finish even after cancellation so we can delete its ID.
        const response = await fetch(sessionsUrl, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ sessionId: id }), signal: AbortSignal.timeout(15000),
        });
        const data = response.ok ? await response.json() : null;
        if (!data?.id) throw new Error('Could not start your question. Please try again.');
        id = data.id;
        created = true;
        if (controller.signal.aborted) await close();
    }

    async function ask(question, onTool) {
        if (!created) await start();
        controller.signal.throwIfAborted();
        const response = await fetch(base + '/run_sse', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            signal: controller.signal,
            body: JSON.stringify({
                appName: 'my_agent', userId, sessionId: id,
                newMessage: { role: 'user', parts: [{ text: question }] }, streaming: true,
            }),
        });
        if (!response.ok) throw new Error('The assistant could not answer right now. Please try again.');
        return readAnswer(response, onTool);
    }

    return { ask, close };
}
