import { createSession } from './api.js?v=6f4053e47b56';
import { renderMarkdown } from './markdown.js?v=c41308d686e7';

const $ = selector => document.querySelector(selector);
const form = $('#question-form');
if (form) setupPanel();

function setupPanel() {
    const input = $('#question');
    const send = $('#send-question');
    const conversation = $('#conversation');
    const welcome = $('#welcome').cloneNode(true);
    const status = $('#panel-status');
    const choices = $('#product-choices');
    const actions = $('#answer-actions');
    const summary = $('#request-summary');
    const examples = $('#try-asking');
    const startOver = $('#start-over');
    const cancel = $('#cancel-request');
    const hint = $('#input-hint');
    const account = $('#account a');
    const loginUrl = account.href;
    const guestHint = hint.textContent;
    let username = '';
    let instructions = '';
    let identityCheck;

    function showHint(text = '') {
        instructions = text;
        const identity = username ? `Logged in as: ${username}` : '';
        hint.textContent = [identity, instructions].filter(Boolean).join(' · ') || guestHint;
    }

    async function refreshAccount() {
        identityCheck?.abort();
        const check = new AbortController();
        identityCheck = check;
        let name = '';
        try {
            const response = await fetch('/session-user', { cache: 'no-store', signal: check.signal });
            if (response.ok) {
                const data = await response.json();
                if (typeof data.username === 'string') name = data.username;
            }
        } catch {
            // The public assistant works even when the backoffice is offline.
        }
        if (check.signal.aborted) return;
        username = name;
        account.textContent = username || 'Login';
        account.href = username ? new URL('/', loginUrl).href : loginUrl;
        showHint(instructions);
    }
    window.addEventListener('pageshow', refreshAccount);
    window.addEventListener('focus', refreshAccount);
    let session = null;
    let revision = 0;
    let busy = false;
    let firstQuestion = '';

    function setStatus(text, tone = 'info') {
        status.className = 'panel-status is-' + tone;
        status.textContent = text;
    }
    function showStatus(panel) {
        if (panel.status === 'answer') return setStatus('Answer ready.', 'success');
        if (panel.status === 'clarification') {
            if (panel.reason === 'invalid_input') return setStatus('Please check your request.', 'warning');
            return setStatus('More details needed.');
        }
        if (panel.reason === 'unsupported') return setStatus('Request not supported.', 'warning');
        if (panel.reason === 'service_error') return setStatus('Service temporarily unavailable.', 'error');
        setStatus('Information unavailable.', 'warning');
    }
    function setBusy(value) {
        busy = value;
        send.disabled = value;
        input.disabled = value;
        cancel.hidden = !value;
        conversation.setAttribute('aria-busy', String(value));
        const indicators = conversation.querySelectorAll('.processing-dots');
        indicators.forEach((indicator, index) => {
            indicator.hidden = !value || index !== indicators.length - 1;
        });
        choices.querySelectorAll('button').forEach(button => { button.disabled = value; });
    }
    function addMessage(speaker, text) {
        const article = document.createElement('article');
        article.className = 'message ' + (speaker === 'You' ? 'message-user' : 'message-assistant');
        const label = document.createElement('span');
        label.className = 'message-label';
        label.textContent = speaker;
        if (speaker !== 'You') {
            const dots = document.createElement('span');
            dots.className = 'processing-dots';
            dots.hidden = true;
            dots.setAttribute('aria-hidden', 'true');
            for (let i = 0; i < 3; i++) dots.append(document.createElement('span'));
            label.append(dots);
        }
        const content = document.createElement('div');
        content.className = 'message-content';
        content.textContent = text;
        article.append(label, content);
        conversation.append(article);
        return content;
    }
    function clearDetails() {
        choices.replaceChildren();
        choices.hidden = true;
        summary.hidden = true;
        summary.textContent = '';
    }
    async function reset() {
        const currentRevision = ++revision;
        const oldSession = session;
        session = null;
        firstQuestion = '';
        conversation.replaceChildren(welcome.cloneNode(true));
        clearDetails();
        actions.hidden = true;
        examples.hidden = false;
        startOver.hidden = true;
        form.hidden = false;
        input.value = '';
        input.placeholder = 'Ask a question...';
        $('#question-label').textContent = 'Ask about products and stock';
        showHint();
        send.textContent = 'Ask AI';
        setStatus('');
        setBusy(false);
        input.focus();
        const removed = !oldSession || await oldSession.close();
        if (!removed && revision === currentRevision) {
            setStatus('Ready for a fresh question. The previous conversation could not be removed from the server.', 'error');
        }
    }
    function showPresentation(panel, reply) {
        if (!['clarification', 'answer', 'unavailable'].includes(panel.status) || typeof panel.message !== 'string' || !panel.message.trim()) {
            throw new Error('The assistant returned an incomplete response. Please try again.');
        }
        clearDetails();
        renderMarkdown(reply, panel.message);
        if (panel.status === 'clarification') {
            for (const product of Array.isArray(panel.choices) ? panel.choices : []) {
                if (typeof product?.sku !== 'string' || typeof product.name !== 'string') continue;
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'product-choice';
                const name = document.createElement('strong');
                name.textContent = product.name;
                const sku = document.createElement('span');
                sku.textContent = product.sku;
                button.append(name, sku);
                button.addEventListener('click', () => submit(product.sku));
                choices.append(button);
            }
            choices.hidden = !choices.childElementCount;
            input.placeholder = choices.hidden ? 'Add the missing details...' : 'Or type a different answer...';
            $('#question-label').textContent = 'Reply to the clarification';
            showHint('Your quantities and selections stay with this request.');
            send.textContent = 'Send';
        } else {
            // Collapse the resolved conversation into its summary and final answer.
            summary.textContent = typeof panel.summary === 'string' && panel.summary.trim() ? panel.summary : firstQuestion;
            summary.hidden = false;
            conversation.replaceChildren(reply.parentElement);
            form.hidden = true;
            actions.hidden = false;
        }
        showStatus(panel);
    }
    async function submit(text) {
        const question = text.trim();
        if (!question || question.length > 4000 || busy) return;
        const run = ++revision;
        session ??= createSession();
        if (!firstQuestion) {
            firstQuestion = question;
            conversation.replaceChildren();
        }
        form.hidden = false;
        actions.hidden = true;
        examples.hidden = true;
        startOver.hidden = false;
        input.value = '';
        addMessage('You', question);
        const reply = addMessage('Inventory assistant', '');
        setBusy(true);
        setStatus('Checking products and stock…');
        try {
            const { panel, finalText } = await session.ask(question, tool => {
                if (run !== revision) return;
                setStatus(tool === 'present_response' ? 'Preparing your response…' : 'Checking products and stock…');
            });
            if (run !== revision) return;
            if (panel) {
                showPresentation(panel, reply);
            } else {
                clearDetails();
                renderMarkdown(reply, finalText);
                send.textContent = 'Send';
                input.placeholder = 'Continue this request...';
                $('#question-label').textContent = 'Continue this request';
                showHint('Continue this request, or use Start over for a new question.');
                setStatus('Response received.');
            }
        } catch (error) {
            if (run !== revision) return;
            clearDetails();
            // Only show the friendly errors raised by the client, not browser diagnostics.
            reply.textContent = error?.constructor === Error ? error.message : 'Your request was interrupted. Please try again.';
            input.value = question;
            setStatus('Service temporarily unavailable.', 'error');
        } finally {
            if (run === revision) {
                setBusy(false);
                if (form.hidden) {
                    // Keep the beginning of a long answer in view, including after corrections.
                    summary.focus({ preventScroll: true });
                    summary.scrollIntoView({ block: 'nearest' });
                } else input.focus();
            }
        }
    }
    form.addEventListener('submit', event => { event.preventDefault(); submit(input.value); });
    input.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
            event.preventDefault();
            form.requestSubmit();
        }
    });
    document.querySelectorAll('[data-prompt]').forEach(button => {
        button.addEventListener('click', () => {
            input.value = button.dataset.prompt;
            input.focus();
            const placeholder = input.value.match(/\b[XYZ]\b/);
            if (placeholder) input.setSelectionRange(placeholder.index, placeholder.index + 1);
        });
    });
    startOver.addEventListener('click', reset);
    $('#new-question').addEventListener('click', reset);
    // Cancelling also discards context: a partial model turn must not leak into a retry.
    cancel.addEventListener('click', () => {
        const original = firstQuestion;
        reset();
        input.value = original;
        setStatus('Request cancelled. You can edit your question and try again.');
    });
    $('#change-request').addEventListener('click', () => {
        actions.hidden = true;
        form.hidden = false;
        input.placeholder = 'What would you like to change?';
        $('#question-label').textContent = 'Change the current request';
        showHint('This updates your current request. Use Start over for an unrelated question.');
        send.textContent = 'Update';
        setStatus('Tell us what to change.');
        input.focus();
    });
    window.addEventListener('pagehide', () => {
        ++revision;
        session?.close(true);
        session = null;
    });
    window.addEventListener('pageshow', event => {
        // A page restored from browser history has already released its session.
        if (event.persisted) reset();
    });
}
