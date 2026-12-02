// Local CDP bridge for driving the user's already-running Chrome.
//
// Why this exists: Chrome's restricted remote debugging accepts only ONE
// debugging connection at a time, and every new connection pops an approval
// dialog in the browser. Keeping one bridge alive means one approval for the
// whole session.
//
// Start it:  node cdp-bridge.mjs
// Then talk to it over HTTP on 127.0.0.1:3457 (override with XCDP_PORT).
//
// Endpoints:
//   GET  /health                  -> {ok, connected}
//   GET  /targets                 -> page targets with browserContextId
//   GET  /new?url=&context=       -> create a tab (context = browserContextId)
//   GET  /close?target=           -> close a tab
//   GET  /navigate?target=&url=   -> navigate a tab
//   POST /eval?target=            -> Runtime.evaluate (body = expression)
//   POST /cdp?target=&fresh=1     -> raw passthrough; body = {method, params}
//
// `fresh=1` forces a new CDP session for that target. Always drive one tab
// through ONE session: Page.addScriptToEvaluateOnNewDocument is per session,
// so a tab whose script was injected through one session and driven through
// another silently loses the injected script.

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const PORT = Number(process.env.XCDP_PORT || 3457);
const sessions = new Map(); // targetId -> sessionId
const pending = new Map();
let ws = null;
let connecting = null; // in-flight connect promise, shared by all callers
let cmdId = 0;

function devtoolsEndpoint() {
  const base = process.env.LOCALAPPDATA || '';
  const candidates = [
    path.join(base, 'Google/Chrome/User Data/DevToolsActivePort'),
    path.join(base, 'Chromium/User Data/DevToolsActivePort'),
    path.join(base, 'Microsoft/Edge/User Data/DevToolsActivePort'),
  ];
  for (const file of candidates) {
    try {
      const [port, wsPath] = fs.readFileSync(file, 'utf8').trim().split('\n');
      return `ws://127.0.0.1:${port}${wsPath || '/devtools/browser'}`;
    } catch { /* try next */ }
  }
  return 'ws://127.0.0.1:9222/devtools/browser';
}

function sendCDP(method, params = {}, sessionId = null) {
  return new Promise((resolve, reject) => {
    if (!ws || ws.readyState !== 1) return reject(new Error('WebSocket not connected'));
    const id = ++cmdId;
    const msg = { id, method, params };
    if (sessionId) msg.sessionId = sessionId;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`CDP timeout: ${method}`));
    }, 60000);
    pending.set(id, { resolve, timer });
    ws.send(JSON.stringify(msg));
  });
}

async function connect() {
  if (ws && ws.readyState === 1) return;
  if (connecting) return connecting; // someone is already waiting for approval
  connecting = (async () => {
    const url = devtoolsEndpoint();
    console.log(`[xcdp] connecting ${url}`);
    const sock = new WebSocket(url);
    await new Promise((resolve, reject) => {
      // Chrome shows an approval dialog on every new connection. The user may
      // take a minute to click "Allow", so wait long - but never forever.
      const timer = setTimeout(() => reject(new Error('WS connect timeout')), 240000);
      sock.onopen = () => { clearTimeout(timer); resolve(); };
      sock.onerror = (e) => {
        clearTimeout(timer);
        try { sock.close(); } catch { /* ignore */ }
        reject(new Error('WS error: ' + (e.message || 'unknown')));
      };
    });
    sock.onmessage = (evt) => {
      const msg = JSON.parse(typeof evt.data === 'string' ? evt.data : evt.data.toString());
      if (msg.method === 'Target.attachedToTarget') {
        // Auto-attach events carry their own session id. Never let them replace
        // the session we explicitly attached: driving a page through one session
        // and scripting it through another loses injected scripts.
        if (!sessions.has(msg.params.targetInfo.targetId)) {
          sessions.set(msg.params.targetInfo.targetId, msg.params.sessionId);
        }
      }
      if (msg.id && pending.has(msg.id)) {
        const { resolve, timer } = pending.get(msg.id);
        clearTimeout(timer);
        pending.delete(msg.id);
        if (msg.error) resolve({ error: msg.error });
        else resolve(msg.result);
      }
    };
    sock.onclose = () => { if (ws === sock) { ws = null; sessions.clear(); } };
    ws = sock;
    console.log('[xcdp] connected');
  })();
  try {
    await connecting;
  } finally {
    connecting = null;
  }
}

/** Send a command to a tab, re-attaching once if the cached session died. */
async function sendToTarget(targetId, method, params, fresh) {
  const sid = targetId ? await ensureSession(targetId, fresh) : null;
  let out = await sendCDP(method, params, sid);
  const err = out && out.error ? JSON.stringify(out.error) : '';
  if (targetId && /session with given id|session not found|not attached/i.test(err)) {
    sessions.delete(targetId);
    const again = await ensureSession(targetId, true);
    out = await sendCDP(method, params, again);
  }
  return out;
}

async function ensureSession(targetId, fresh = false) {
  if (fresh && sessions.has(targetId)) {
    const old = sessions.get(targetId);
    sessions.delete(targetId);
    try { await sendCDP('Target.detachFromTarget', { sessionId: old }); } catch { /* gone */ }
  }
  if (sessions.has(targetId)) return sessions.get(targetId);
  const res = await sendCDP('Target.attachToTarget', { targetId, flatten: true });
  if (!res || res.error) throw new Error('attach failed: ' + JSON.stringify(res && res.error));
  sessions.set(targetId, res.sessionId);
  return res.sessionId;
}

function readBody(req) {
  return new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; });
    req.on('end', () => resolve(data));
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  const q = Object.fromEntries(url.searchParams);
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  try {
    if (url.pathname === '/health') {
      // Kick off the connection so callers can poll for `connected` instead
      // of issuing a command that would hang until Chrome approves it.
      if (!(ws && ws.readyState === 1) && !connecting) connect().catch(() => {});
      res.end(JSON.stringify({ ok: true, connected: !!(ws && ws.readyState === 1),
                               connecting: !!connecting }));
      return;
    }
    await connect();

    if (url.pathname === '/targets') {
      const out = await sendCDP('Target.getTargets');
      res.end(JSON.stringify((out.targetInfos || []).filter((t) => t.type === 'page'), null, 2));
    } else if (url.pathname === '/new') {
      const params = { url: q.url || 'about:blank', background: true };
      if (q.context) params.browserContextId = q.context;
      const out = await sendCDP('Target.createTarget', params);
      res.end(JSON.stringify(out));
    } else if (url.pathname === '/close') {
      const out = await sendCDP('Target.closeTarget', { targetId: q.target });
      sessions.delete(q.target);
      res.end(JSON.stringify(out));
    } else if (url.pathname === '/navigate') {
      const out = await sendToTarget(q.target, 'Page.navigate', { url: q.url }, q.fresh === '1');
      res.end(JSON.stringify(out));
    } else if (url.pathname === '/eval') {
      const expr = (await readBody(req)) || q.expr || 'document.title';
      const out = await sendToTarget(q.target, 'Runtime.evaluate', {
        expression: expr, returnByValue: true, awaitPromise: true, userGesture: true,
      }, q.fresh === '1');
      if (out && out.exceptionDetails) {
        res.statusCode = 400;
        res.end(JSON.stringify({ error: out.exceptionDetails.text, details: out.exceptionDetails }));
      } else {
        res.end(JSON.stringify({ value: out && out.result ? out.result.value : null }));
      }
    } else if (url.pathname === '/cdp') {
      const body = JSON.parse((await readBody(req)) || '{}');
      const out = await sendToTarget(q.target, body.method, body.params || {}, q.fresh === '1');
      res.end(JSON.stringify(out));
    } else if (url.pathname === '/detach') {
      const sid = sessions.get(q.target);
      sessions.delete(q.target);
      if (sid) await sendCDP('Target.detachFromTarget', { sessionId: sid });
      res.end(JSON.stringify({ ok: true }));
    } else {
      res.statusCode = 404;
      res.end(JSON.stringify({ error: 'unknown endpoint' }));
    }
  } catch (err) {
    res.statusCode = 500;
    res.end(JSON.stringify({ error: String(err && err.message ? err.message : err) }));
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[xcdp] listening on http://127.0.0.1:${PORT}`);
  // Connect right away: Chrome asks the user to approve the connection, and
  // doing it at startup gives them the prompt before a command needs it.
  connect().catch((e) => console.log('[xcdp] connect failed: ' + e.message));
});
