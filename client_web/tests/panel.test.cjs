// Run: BROWSER_BIN=/path/to/chrome-headless-shell node --test client_web/tests/panel.test.cjs
// Uses Node built-ins and a local fake ADK server; no model or Docker needed.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const { spawn } = require('node:child_process');
const { once } = require('node:events');

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

test('panel clarification, corrections, reset, cancellation, safe formatting and mobile layout', { skip: !process.env.BROWSER_BIN }, async () => {
    const root = path.resolve(__dirname, '..');
    const sessions = new Map();
    const runs = [];
    const deletions = [];
    const timers = new Set();
    const replies = new Map([
        ['invalid', { status: 'clarification', reason: 'invalid_input', message: 'Check the SKU.' }],
        ['unsupported', { status: 'unavailable', reason: 'unsupported', message: "I can't reserve products." }],
        ['outage', { status: 'unavailable', reason: 'service_error', message: 'The lookup timed out.' }],
        ['short', { status: 'answer', message: 'There are 5 units.' }],
        ['long', {
            status: 'answer', summary: '7 × 24 inch Compact Monitor, 4 × Student Laptop 14',
            message: [
                '**Part of your order is available.**', '',
                '| Branch | Product | Collect |', '| --- | --- | --- |',
                '| Geelong | 24 inch Compact Monitor (HB-MON-2102) | 5 |',
                '| Melbourne CBD | 24 inch Compact Monitor (HB-MON-2102) | 2 |', '',
                '| Product | Requested | Total available | Shortfall |', '| --- | --- | --- | --- |',
                ...Array(25).fill('| Student Laptop 14 (HB-LAP-1001) | 4 | 0 | 4 |'),
            ].join('\n'),
        }],
    ]);
    let username = null;
    const server = http.createServer(async (req, res) => {
        let raw = '';
        for await (const chunk of req) raw += chunk;
        if (req.url === '/session-user') {
            if (username === undefined) return res.writeHead(503).end();
            res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({ username }));
            return;
        }
        if (req.url === '/legacy') {
            res.writeHead(200, { 'Content-Type': 'text/html' }).end('<!doctype html><link rel="stylesheet" href="/style.css"><p>Old homepage</p>');
            return;
        }
        if (req.url === '/style.css') {
            res.writeHead(200, { 'Content-Type': 'text/css', 'Cache-Control': 'max-age=86400' }).end('body { color: red; }');
            return;
        }
        if (req.url.startsWith('/ai/')) {
            if (req.method === 'DELETE') {
                const id = req.url.split('/').pop();
                deletions.push(id);
                sessions.delete(id);
                res.writeHead(200).end('{}');
                return;
            }
            const body = JSON.parse(raw || '{}');
            if (req.url.endsWith('/sessions')) {
                sessions.set(body.sessionId, { url: req.url, messages: [] });
                res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify({ id: body.sessionId }));
                return;
            }
            const question = body.newMessage.parts[0].text;
            runs.push(body);
            sessions.get(body.sessionId).messages.push(question);
            if (question === 'network-error') { res.writeHead(500).end(); return; }
            const clarification = question.includes('6 laptops');
            const panel = replies.get(question) ?? (clarification ? {
                status: 'clarification', summary: '6 laptops', message: 'Which **laptop** would you like?',
                choices: [{ name: 'Student Laptop 14', sku: 'HB-LAP-1001' }, { name: 'Student Laptop 16', sku: 'HB-LAP-1002' }],
            } : {
                status: 'answer', summary: '6 × Student Laptop 14',
                message: '**Your collection plan**\n\n| Branch | Collect |\n| --- | --- |\n| Melbourne CBD | 5 laptops |\n| Geelong | 1 laptop |\n\n<img src=x onerror="window.injected=true">', choices: [],
            });
            res.writeHead(200, { 'Content-Type': 'text/event-stream' });
            const modelText = (text, partial) => 'data: ' + JSON.stringify({
                partial, content: { role: 'model', parts: [{ text }] },
            }) + '\n\n';
            if (question === 'partial-only') return res.end(modelText('Unverified stock: 99', true));
            if (question === 'legacy-reply') return res.end(modelText('Completed legacy answer', false));
            if (question === 'HB-LAP-1001') {
                res.write(modelText('Unverified stock: 20', true) + modelText('Unverified stock: 25', false));
            }
            const event = 'data: ' + JSON.stringify({ content: { role: 'user', parts: [{ functionResponse: { name: 'present_response', response: { panel } } }] } }) + '\r\n\r\n';
            // Exercise fragmented SSE frames, CRLF delimiters and ignored comments.
            res.write(': keepalive\r\n\r\n' + event.slice(0, 37));
            const timer = setTimeout(() => { timers.delete(timer); res.end(event.slice(37)); }, question === 'slow' ? 650 : 15);
            timers.add(timer);
            return;
        }
        const file = path.join(root, req.url === '/' ? 'index.html' : req.url.split('?')[0]);
        try {
            const content = fs.readFileSync(file);
            res.writeHead(200, { 'Content-Type': file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html' }).end(content);
        } catch { res.writeHead(404).end(); }
    });
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'hbntory-browser-'));
    const browser = spawn(process.env.BROWSER_BIN, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', '--remote-debugging-pipe', `--user-data-dir=${profile}`], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'] });
    let sequence = 0;
    let pending = '';
    const calls = new Map();
    let browserErrors = '';
    browser.stderr.on('data', chunk => { browserErrors += chunk.toString(); });
    const rejectCalls = error => {
        for (const { reject, timer } of calls.values()) { clearTimeout(timer); reject(error); }
        calls.clear();
    };
    browser.on('error', rejectCalls);
    browser.on('exit', () => rejectCalls(new Error('Browser exited: ' + browserErrors)));
    browser.stdio[3].on('error', rejectCalls);
    browser.stdio[4].on('error', rejectCalls);
    browser.stdio[4].on('data', chunk => {
        pending += chunk.toString();
        let end;
        while ((end = pending.indexOf('\0')) !== -1) {
            const message = JSON.parse(pending.slice(0, end));
            pending = pending.slice(end + 1);
            if (message.id && calls.has(message.id)) {
                const { resolve, reject, timer } = calls.get(message.id);
                clearTimeout(timer);
                calls.delete(message.id);
                message.error ? reject(new Error(JSON.stringify(message.error))) : resolve(message.result);
            }
        }
    });
    const call = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
        const id = ++sequence;
        const timer = setTimeout(() => { calls.delete(id); reject(new Error('CDP timed out: ' + method)); }, 10000);
        calls.set(id, { resolve, reject, timer });
        browser.stdio[3].write(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }) + '\0');
    });
    try {
        const { targetId } = await call('Target.createTarget', { url: 'about:blank' });
        const { sessionId } = await call('Target.attachToTarget', { targetId, flatten: true });
        const evaluate = async expression => {
            const result = await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, sessionId);
            if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
            return result.result.value;
        };
        const wait = async expression => {
            for (let i = 0; i < 80; i++) {
                if (await evaluate(expression)) return;
                await pause(40);
            }
            throw new Error('UI condition timed out: ' + expression);
        };
        const click = selector => evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
        const ask = text => evaluate(`document.querySelector('#question').value=${JSON.stringify(text)}; document.querySelector('#question-form').requestSubmit()`);
        const checkStatus = async (text, color) => {
            await wait(`document.querySelector('#panel-status').textContent === ${JSON.stringify(text)}`);
            assert.equal(await evaluate("getComputedStyle(document.querySelector('#panel-status'), '::before').backgroundColor"), color);
        };
        await call('Page.enable', {}, sessionId);
        await call('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1100, deviceScaleFactor: 1, mobile: false }, sessionId);
        // Reproduce a returning visitor holding a still-fresh copy of the old CSS.
        await call('Page.navigate', { url: `http://127.0.0.1:${server.address().port}/legacy` }, sessionId);
        await wait("document.readyState === 'complete' && document.querySelector('p')?.textContent === 'Old homepage'");
        await call('Page.navigate', { url: `http://127.0.0.1:${server.address().port}/` }, sessionId);
        await wait("document.querySelectorAll('[data-prompt]').length === 3 && document.readyState === 'complete'");
        assert.equal(await evaluate("getComputedStyle(document.querySelector('.assistant-panel')).backgroundColor"), 'rgb(255, 255, 255)', 'new panel stylesheet must replace cached legacy styles');
        assert.equal(await evaluate("getComputedStyle(document.querySelector('#send-question')).backgroundColor"), 'rgb(37, 99, 235)', 'Ask AI must use the approved blue button styling');
        assert.equal(await evaluate("document.querySelector('#account a').textContent"), 'Login');
        assert.equal(await evaluate("document.querySelector('#input-hint').textContent"), 'No sign-in required.');
        const welcomeHeight = await evaluate("document.querySelector('#conversation').clientHeight");
        username = 'TyrenTest';
        await evaluate("window.dispatchEvent(new Event('focus'))");
        await wait("document.querySelector('#account a').textContent === 'TyrenTest'");
        assert.equal(await evaluate("document.querySelector('#account a').href"), 'http://localhost:8002/');
        assert.equal(await evaluate("document.querySelector('#input-hint').textContent"), 'Logged in as: TyrenTest');
        await click('[data-prompt]');
        assert.equal(runs.length, 0, 'prompt chip must not submit');
        assert.equal(await evaluate("document.querySelector('#question').value"), await evaluate("document.querySelector('[data-prompt]').dataset.prompt"));
        if (process.env.PANEL_SCREENSHOT_DIR) {
            const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, sessionId);
            fs.writeFileSync(path.join(process.env.PANEL_SCREENSHOT_DIR, 'homepage-desktop.png'), Buffer.from(shot.data, 'base64'));
        }
        await ask('I need 6 laptops');
        await wait("document.querySelectorAll('.product-choice').length === 2 && !document.querySelector('#question').disabled");
        assert.equal(await evaluate("document.querySelector('#try-asking').hidden"), true);
        assert.equal(await evaluate("document.querySelector('#request-summary').hidden"), true);
        assert.equal(await evaluate("document.querySelector('.message-user .message-content').textContent"), 'I need 6 laptops');
        await checkStatus('More details needed.', 'rgb(37, 99, 235)');
        // Catch draft text even if a later panel replaces it immediately.
        await evaluate(`
            window.draftShown = false;
            new MutationObserver(records => {
                if (records.some(r => [...r.addedNodes].some(n => n.textContent.includes('Unverified stock')))) {
                    window.draftShown = true;
                }
            }).observe(document.querySelector('#conversation'), { childList: true, subtree: true });
        `);
        await click('.product-choice');
        await wait("!document.querySelector('#answer-actions').hidden");
        await checkStatus('Answer ready.', 'rgb(22, 128, 60)');
        assert.equal(await evaluate("document.querySelector('#request-summary:not([hidden])').textContent"), '6 × Student Laptop 14');
        assert.equal(await evaluate("document.querySelectorAll('.processing-dots:not([hidden])').length"), 0, 'dots must stop when the answer is ready');
        assert.equal(runs[0].sessionId, runs[1].sessionId, 'clarification must retain session');
        assert.equal(runs[1].newMessage.parts[0].text, 'HB-LAP-1001');
        assert.equal(await evaluate("document.querySelectorAll('#conversation table tbody tr').length"), 2);
        assert.equal(await evaluate('window.draftShown'), false, 'the structured panel must supersede earlier model text');
        assert.equal(await evaluate("document.querySelectorAll('#conversation img').length"), 0, 'model HTML must stay inert');
        assert.equal(await evaluate('window.injected === true'), false);
        await click('#change-request');
        await ask('Make that 7');
        await wait("!document.querySelector('#answer-actions').hidden");
        assert.equal(runs[2].sessionId, runs[0].sessionId, 'correction must retain current request');
        const oldId = runs[0].sessionId;
        await click('#new-question');
        await wait("!document.querySelector('#try-asking').hidden && document.querySelector('#welcome') !== null");
        assert.equal(await evaluate("document.querySelector('#input-hint').textContent"), 'Logged in as: TyrenTest');
        username = null;
        await evaluate("window.dispatchEvent(new Event('focus'))");
        await wait("document.querySelector('#account a').textContent === 'Login'");
        assert.equal(await evaluate("document.querySelector('#input-hint').textContent"), 'No sign-in required.');
        username = undefined; // Backoffice offline for the remaining anonymous queries.
        await evaluate("window.dispatchEvent(new Event('focus'))");
        assert.equal(await evaluate("document.querySelector('#conversation').textContent.includes('collection plan')"), false);
        await ask('New independent question');
        await wait("!document.querySelector('#answer-actions').hidden");
        assert.notEqual(runs[3].sessionId, oldId, 'new request must have fresh context');
        assert.ok(deletions.includes(oldId), 'old server session must be deleted');
        await click('#new-question');
        await ask('network-error');
        await wait("document.querySelector('#panel-status').classList.contains('is-error')");
        await checkStatus('Service temporarily unavailable.', 'rgb(180, 35, 24)');
        assert.equal(await evaluate("document.querySelectorAll('.processing-dots:not([hidden])').length"), 0, 'dots must stop on error');
        assert.equal(await evaluate("document.querySelector('#question').value"), 'network-error');
        assert.equal(await evaluate("document.querySelector('#send-question').disabled"), false);
        await click('#start-over');
        await ask('slow');
        await wait("!document.querySelector('#cancel-request').hidden");
        assert.equal(await evaluate("document.querySelector('#conversation').clientHeight"), welcomeHeight);
        assert.equal(await evaluate("document.querySelectorAll('.processing-dots:not([hidden]) span').length"), 3, 'three dots must appear beside the assistant while processing');
        assert.equal(await evaluate("getComputedStyle(document.querySelector('.processing-dots:not([hidden]) span')).animationName"), 'assistant-dots');
        await click('#cancel-request');
        assert.equal(await evaluate("document.querySelectorAll('.processing-dots:not([hidden])').length"), 0, 'dots must disappear after cancellation');
        await ask('After cancellation');
        await wait("!document.querySelector('#answer-actions').hidden");
        await pause(800);
        assert.equal(await evaluate("document.querySelector('#panel-status').textContent"), 'Answer ready.', 'late cancelled events must not overwrite next request');
        await click('#new-question');
        for (const [request, label, color] of [
            ['unsupported', 'Request not supported.', 'rgb(180, 83, 9)'],
            ['outage', 'Service temporarily unavailable.', 'rgb(180, 35, 24)'],
            ['invalid', 'Please check your request.', 'rgb(180, 83, 9)'],
        ]) {
            await ask(request);
            await checkStatus(label, color);
            assert.equal(await evaluate("document.querySelector('#request-summary').hidden"), request === 'invalid');
            assert.equal(await evaluate("document.querySelector('#question-form').hidden"), request !== 'invalid');
            if (request !== 'invalid') await click('#new-question');
        }
        // A correction should clear the warning and shrink to the final answer.
        await ask('short');
        await checkStatus('Answer ready.', 'rgb(22, 128, 60)');
        assert.ok(await evaluate("document.querySelector('#conversation').clientHeight") < welcomeHeight);
        for (const mobile of [false, true]) {
            await call('Emulation.setDeviceMetricsOverride', {
                width: mobile ? 390 : 1440, height: mobile ? 844 : 1100, deviceScaleFactor: 1, mobile,
            }, sessionId);
            await click('#change-request');
            await ask('long');
            await wait("!document.querySelector('#answer-actions').hidden");
            assert.equal(await evaluate("document.querySelectorAll('.table-scroll').length"), 2);
            assert.ok(await evaluate("document.querySelector('#conversation').clientHeight > innerHeight"));
            assert.ok(await evaluate("document.querySelector('#conversation').scrollHeight === document.querySelector('#conversation').clientHeight"));
            assert.ok(await evaluate("document.querySelector('#request-summary').getBoundingClientRect().top >= 0 && document.querySelector('#request-summary').getBoundingClientRect().bottom <= innerHeight"), 'the summary should be visible without scrolling back up');
            assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"));
            if (mobile) {
                assert.ok(await evaluate(`(() => {
                    const table = document.querySelectorAll('.table-scroll')[1];
                    table.scrollLeft = table.scrollWidth;
                    return table.scrollLeft > 0 && table.querySelector('th:last-child').getBoundingClientRect().right <= innerWidth;
                })()`), 'the shortfall column must be reachable by scrolling the table sideways');
            }
            await evaluate("window.scrollTo(0, document.documentElement.scrollHeight)");
        }
        await click('#new-question');
        assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'), true, 'homepage must not overflow on mobile');
        await ask('I need 6 laptops');
        await wait("document.querySelectorAll('.product-choice').length === 2 && !document.querySelector('#question').disabled");
        assert.equal(await evaluate('document.documentElement.scrollWidth <= innerWidth'), true, 'choices must fit mobile');
        if (process.env.PANEL_SCREENSHOT_DIR) {
            const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, sessionId);
            fs.writeFileSync(path.join(process.env.PANEL_SCREENSHOT_DIR, 'clarification-mobile.png'), Buffer.from(shot.data, 'base64'));
        }
        await ask('partial-only');
        await wait("document.querySelector('#panel-status').classList.contains('is-error')");
        assert.equal(await evaluate('window.draftShown'), false, 'EOF after a partial chunk must never display draft stock');
        assert.equal(await evaluate("document.querySelectorAll('.processing-dots:not([hidden])').length"), 0);
        assert.equal(await evaluate("document.querySelector('#question').value"), 'partial-only');
        assert.equal(await evaluate("document.querySelectorAll('.product-choice').length"), 0);
        assert.equal(await evaluate("document.querySelector('#request-summary').hidden"), true);
        assert.equal(await evaluate("document.activeElement.id"), 'question');

        await click('#start-over');
        await ask('I need 6 laptops');
        await wait("document.querySelectorAll('.product-choice').length === 2 && !document.querySelector('#question').disabled");
        await ask('legacy-reply');
        await wait("document.querySelector('#conversation').textContent.includes('Completed legacy answer')");
        assert.equal(await evaluate("document.querySelectorAll('.product-choice').length"), 0);
        assert.equal(await evaluate("document.querySelector('#request-summary').hidden"), true);
        assert.equal(await evaluate("document.querySelector('#answer-actions').hidden"), true);
        assert.equal(await evaluate("document.querySelector('#question-form').hidden || document.querySelector('#question').disabled || document.querySelector('#send-question').disabled"), false);
    } finally {
        for (const timer of timers) clearTimeout(timer);
        if (browser.exitCode === null && browser.signalCode === null) {
            const exited = once(browser, 'exit');
            browser.kill();
            await exited.catch(() => {});
        }
        server.closeAllConnections();
        await new Promise(resolve => server.close(resolve));
        fs.rmSync(profile, { recursive: true, force: true });
    }
});
