"""The check-in page. Self-contained: no external fonts, scripts or images (CSP forbids them)."""

_STYLE = r"""
:root{
  --bg:#15120e; --panel:#1f1a14; --panel2:#272018; --line:#3a3024;
  --ink:#efe6d6; --muted:#a89a84; --brass:#d4a73a; --brass2:#f0c860;
  --paper:#f3e9d2; --paper-ink:#2a2218; --red:#d4563c; --green:#86b36d;
  --mono:ui-monospace,"JetBrains Mono","Fira Code",Menlo,Consolas,monospace;
  --sans:system-ui,-apple-system,"Segoe UI",Inter,Ubuntu,sans-serif;
}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 var(--sans)}
body{background:
  radial-gradient(1200px 500px at 50% -200px,#3a2a14 0%,transparent 70%),
  repeating-linear-gradient(90deg,transparent 0 46px,#ffffff05 46px 47px),var(--bg)}
main{max-width:1040px;margin:0 auto;padding:28px 22px 80px}
header{display:flex;align-items:center;gap:16px;margin-bottom:22px}
header svg{flex:none}
h1{font:600 30px/1.1 Georgia,"Times New Roman",serif;letter-spacing:.5px;margin:0;color:var(--brass2)}
.sub{color:var(--muted);margin-top:2px}
.pill{margin-left:auto;font:12px var(--mono);color:var(--muted);border:1px solid var(--line);
  padding:6px 10px;border-radius:999px;white-space:nowrap}
.pill b{color:var(--green);font-weight:600}
h2{font:600 13px var(--mono);text-transform:uppercase;letter-spacing:2px;color:var(--brass);
  margin:30px 0 12px;display:flex;align-items:center;gap:10px}
h2::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line),transparent)}
.grid{display:grid;grid-template-columns:minmax(0,380px) minmax(0,1fr);gap:26px;align-items:start}
@media (max-width:860px){.grid{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px}
label{display:block;font-size:12px;color:var(--muted);margin:14px 0 6px;letter-spacing:.3px}
label:first-child{margin-top:0}
.row label:first-child{margin-top:14px}
input,select{width:100%;background:var(--panel2);border:1px solid var(--line);color:var(--ink);
  border-radius:9px;padding:10px 12px;font:14px var(--mono);outline:none}
input:focus{border-color:var(--brass)}
input.upper{text-transform:uppercase}
.override{margin-top:12px;border:1px dashed var(--line);border-radius:10px;padding:10px 12px}
.override.on{border-color:var(--red);background:#2a1510}
.check{display:flex;gap:9px;align-items:flex-start;margin:0;color:var(--ink);font-size:13px;cursor:pointer}
.check input{width:auto;margin-top:3px;accent-color:var(--red)}
.check.sub{margin-top:8px;padding-left:22px;color:var(--muted)}
.override .warn{display:none;color:#f0a493;font-size:12px;margin-top:8px}
.override.on .warn{display:block}
.tag.restricted{background:#8a2c1a;color:#fff3e6;font-weight:700}
.rwarn{color:#ffb3a3;font-weight:600;margin-top:6px}
.row{display:flex;gap:10px}
.row>*{flex:1}
.pw{position:relative}
.pw button{position:absolute;right:6px;top:6px;padding:4px 8px;font-size:11px}
.seg{display:flex;border:1px solid var(--line);border-radius:9px;overflow:hidden}
.seg button{flex:1;border:0;border-radius:0;background:var(--panel2);color:var(--muted);padding:8px 0;
  font:12px var(--mono)}
.seg button+button{border-left:1px solid var(--line)}
.seg button.on{background:var(--brass);color:#1a1408;font-weight:700}
button{background:var(--panel2);color:var(--ink);border:1px solid var(--line);border-radius:9px;
  padding:8px 14px;font:13px var(--sans);cursor:pointer}
button:hover{border-color:var(--brass)}
.primary{width:100%;margin-top:18px;background:linear-gradient(180deg,var(--brass2),var(--brass));
  color:#1a1408;font-weight:700;border:0;padding:12px;font-size:15px}
.danger{border-color:#5a2a20;color:#f0a493}
.danger:hover{border-color:var(--red)}
.hint{font-size:12px;color:var(--muted);margin-top:6px}
.err{color:#ffb3a3;font-size:13px;margin-top:10px;min-height:1em}
.ok{color:var(--green)}
.tickets{display:flex;flex-direction:column;gap:14px}
.empty{border:1px dashed var(--line);border-radius:14px;padding:34px;text-align:center;color:var(--muted)}
.ticket{display:flex;background:var(--paper);color:var(--paper-ink);border-radius:10px;overflow:hidden;
  box-shadow:0 10px 30px #0007;position:relative}
.stub{width:112px;flex:none;padding:14px 10px;text-align:center;border-right:2px dashed #b9a681;
  background:repeating-linear-gradient(135deg,#efe2c4 0 8px,#ead9b6 8px 16px)}
.stub small{display:block;font:10px var(--mono);letter-spacing:2px;color:#7a6845}
.stub .no{font:700 34px/1 Georgia,serif;color:#8a2c1a;margin:4px 0}
.ticket::before,.ticket::after{content:"";position:absolute;left:103px;width:18px;height:18px;
  border-radius:50%;background:var(--bg)}
.ticket::before{top:-9px}.ticket::after{bottom:-9px}
.body{flex:1;padding:14px 16px;min-width:0}
.tname{font:700 17px var(--mono);word-break:break-all}
.meta{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}
.tag{font:11px var(--mono);background:#e2d3b0;border-radius:6px;padding:2px 7px;color:#4a3c26}
.tag.ask{background:#8a2c1a;color:#fff3e6}
.bar{height:5px;background:#dccba3;border-radius:3px;overflow:hidden;margin:6px 0 2px}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#8a2c1a,#c97b2a)}
.exp{font:11px var(--mono);color:#6b5a3d}
.usage{display:flex;align-items:center;gap:8px;margin-top:10px;background:#2a2218;color:#f3e9d2;
  border-radius:7px;padding:6px 6px 6px 10px;font:12px var(--mono)}
.usage code{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.usage button{padding:3px 8px;font-size:11px;background:#3b3022;color:#f3e9d2;border-color:#544632}
.tactions{display:flex;gap:6px;margin-top:10px}
.tactions button{background:#e9dcbd;color:var(--paper-ink);border-color:#cdb98e;padding:5px 10px;font-size:12px}
.tactions .danger{color:#8a2c1a;border-color:#c99a8c}
.alert{border:1px solid var(--brass);background:linear-gradient(180deg,#3a2c14,#261d10);border-radius:14px;
  padding:16px 18px;margin-bottom:12px;animation:glow 2s ease-in-out infinite}
.alert.approval{border-color:var(--red);background:linear-gradient(180deg,#43201a,#2a1510)}
@keyframes glow{50%{box-shadow:0 0 0 4px #d4a73a22}}
.alert h3{margin:0 0 6px;font:600 15px var(--sans)}
.alert pre{margin:8px 0;padding:10px;background:#0006;border-radius:8px;font:13px var(--mono);
  white-space:pre-wrap;word-break:break-all}
.alert .actions{display:flex;gap:8px;margin-top:10px;align-items:center}
.approve{background:var(--green);color:#10200a;border:0;font-weight:700}
.countdown{margin-left:auto;font:12px var(--mono);color:var(--muted)}
.flash{outline:2px solid var(--brass2);outline-offset:3px}
table{width:100%;border-collapse:collapse;font:12px var(--mono)}
td{padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:top}
td:first-child{color:var(--muted);white-space:nowrap}
.k{font-weight:700}
.k.ran{color:var(--brass2)}.k.denied,.k.forgot{color:#f0a493}.k.checked-in,.k.approved{color:var(--green)}
.red{color:#ffb3a3}
footer{display:flex;gap:10px;justify-content:flex-end;margin-top:30px;flex-wrap:wrap}
.toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);background:var(--brass);color:#1a1408;
  padding:10px 18px;border-radius:999px;font-weight:700;opacity:0;transition:.3s;pointer-events:none}
.toast.show{opacity:1}
"""

_HANGER = """<svg width="54" height="54" viewBox="0 0 64 64" fill="none" stroke="#d4a73a" stroke-width="3"
 stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M26 14a6 6 0 1 1 9 5c-2 1-3 2-3 4v3"/>
<path d="M32 26 6 44c-2 1.5-1 4 1.5 4h49c2.5 0 3.5-2.5 1.5-4L32 26z"/><circle cx="48" cy="17" r="7" fill="#8a2c1a"
 stroke="#f0c860" stroke-width="2"/></svg>"""

_SCRIPT = r"""
const $ = s => document.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'style') el.style.cssText = v;  // CSSOM: allowed by CSP
    else el.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null) el.append(c.nodeType ? c : String(c));
  return el;
};
const api = async (path, body) => {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'},
                               body: JSON.stringify(body)});
  const j = await r.json().catch(() => ({error: 'bad response'}));
  if (!r.ok || j.error) throw new Error(j.error || r.statusText);
  return j;
};
const toast = msg => { const t = $('#toast'); t.textContent = msg; t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2200); };
const ago = s => { s = Math.max(0, Math.round(s)); if (s < 60) return s + 's';
  if (s < 3600) return Math.floor(s / 60) + 'm ' + (s % 60) + 's';
  return Math.floor(s / 3600) + 'h ' + Math.floor(s % 3600 / 60) + 'm'; };
const base = p => p.split('/').pop();
const shq = argv => argv.map(a => /^[\w@%+=:,./{}-]+$/.test(a) ? a : "'" + a.replaceAll("'", "'\\''") + "'").join(' ');
const clock = t => new Date(t * 1000).toLocaleTimeString();

let ttl = '1h', mode = 'auto', state = null, skew = 0, focusReq = null, last = {};
function tick() {
  const now = Date.now() / 1000 + skew;
  for (const el of document.querySelectorAll('[data-until]'))
    el.textContent = el.dataset.label + ago(+el.dataset.until - now) + (el.dataset.suffix || '');
  for (const el of document.querySelectorAll('[data-since]'))
    el.textContent = 'asked ' + ago(now - +el.dataset.since) + ' ago';
  for (const el of document.querySelectorAll('[data-exp]'))
    el.style.width = Math.max(0, Math.min(100, (+el.dataset.exp - now) / +el.dataset.life * 100)) + '%';
}
setInterval(tick, 1000);

function seg(id, values, get, set) {
  const box = $(id);
  box.replaceChildren(...values.map(([v, label]) =>
    h('button', {type: 'button', class: get() === v ? 'on' : '',
      onclick: () => { set(v); seg(id, values, get, set); }}, label)));
}
seg('#ttl', [['15m','15m'],['1h','1h'],['4h','4h'],['8h','8h'],['24h','24h']], () => ttl, v => ttl = v);
seg('#mode', [['auto','Automatic'],['ask','Ask me each time']], () => mode, v => mode = v);

function syncOverride() {
  const on = $('#restricted').checked;
  $('#override').classList.toggle('on', on);
  $('#restricted_auto').disabled = !on;
  if (!on) $('#restricted_auto').checked = false;
}
$('#restricted').onchange = syncOverride;

$('#reveal').onclick = () => { const i = $('#value');
  i.type = i.type === 'password' ? 'text' : 'password';
  $('#reveal').textContent = i.type === 'password' ? 'show' : 'hide'; };

$('#formcard').onsubmit = async ev => {
  ev.preventDefault();
  $('#err').textContent = '';
  const body = {name: $('#name').value.trim().toUpperCase(), value: $('#value').value,
    allow: $('#allow').value.split(/[\s,]+/).filter(Boolean), ttl, mode,
    max_uses: $('#uses').value, note: $('#note').value,
    allow_restricted: $('#restricted').checked, restricted_auto: $('#restricted_auto').checked};
  try {
    const r = await api('/api/secret', body);
    $('#value').value = ''; $('#value').type = 'password'; $('#reveal').textContent = 'show';
    $('#note').value = ''; $('#uses').value = '';
    $('#restricted').checked = false; syncOverride();
    toast('Checked in. Ticket No. ' + r.ticket);
    focusReq = null; refresh();
  } catch (e) {
    $('#err').textContent = e.message;
    if (/restricted/.test(e.message)) { $('#override').classList.add('flash');
      setTimeout(() => $('#override').classList.remove('flash'), 1500); }
  }
};

function fillFromRequest(r) {
  $('#name').value = r.name;
  if (r.allow && r.allow.length) $('#allow').value = r.allow.join(', ');
  $('#note').value = r.purpose || '';
  $('#value').focus();
  $('#formcard').classList.add('flash');
  setTimeout(() => $('#formcard').classList.remove('flash'), 1500);
}

function usage(s) {
  const p = base(s.allow[0] || 'cmd'), n = s.name;
  if (p === 'gh') return `cloakroom run -e GH_TOKEN=${n} -- gh api /user`;
  if (p === 'curl') return `cloakroom run -- curl -H "Authorization: Bearer {{${n}}}" https://…`;
  return `cloakroom run -e ${n} -- ${p} …`;
}

function renderAlerts(st, now) {
  const box = $('#alerts'); box.replaceChildren();
  for (const a of st.approvals) {
    box.append(h('div', {class: 'alert approval', id: 'approval-' + a.id},
      h('h3', {}, 'Claude wants to run a command with ', h('b', {}, a.names.join(', '))),
      h('pre', {}, shq(a.command)),
      h('div', {class: 'hint'}, 'program: ' + a.program + '  ·  cwd: ' + a.cwd),
      a.restricted ? h('div', {class: 'rwarn'}, '⚠ Restricted program: it can run anything, including printing the secret. Read the command before approving.') : null,
      h('div', {class: 'actions'},
        h('button', {class: 'approve', onclick: () => api('/api/approval', {id: a.id, approve: true}).then(refresh)}, 'Approve'),
        h('button', {class: 'danger', onclick: () => api('/api/approval', {id: a.id, approve: false}).then(refresh)}, 'Deny'),
        h('span', {class: 'countdown', 'data-until': a.deadline, 'data-label': 'auto-deny in '}, ''))));
  }
  for (const r of st.requests) {
    box.append(h('div', {class: 'alert', id: 'request-' + r.id},
      h('h3', {}, 'Claude is asking for ', h('b', {}, r.name)),
      r.purpose ? h('div', {}, '“' + r.purpose + '”') : null,
      r.allow.length ? h('div', {class: 'hint'}, 'suggested programs: ' + r.allow.join(', ')) : null,
      h('div', {class: 'actions'},
        h('button', {class: 'approve', onclick: () => fillFromRequest(r)}, 'Check it in'),
        h('button', {onclick: () => api('/api/dismiss', {id: r.id}).then(refresh)}, 'Dismiss'),
        h('span', {class: 'countdown', 'data-since': r.created}, ''))));
  }
}

function renderTickets(st, now) {
  const box = $('#tickets');
  if (!st.secrets.length) {
    box.replaceChildren(h('div', {class: 'empty'}, 'No coats on the rack. Check a secret in to get a ticket.'));
    return;
  }
  box.replaceChildren(...st.secrets.map(s => {
    const life = s.expires_at - s.created;
    return h('div', {class: 'ticket'},
      h('div', {class: 'stub'}, h('small', {}, 'TICKET'), h('div', {class: 'no'}, s.ticket), h('small', {}, 'CLOAKROOM')),
      h('div', {class: 'body'},
        h('div', {class: 'tname'}, s.name),
        s.note ? h('div', {class: 'exp'}, s.note) : null,
        h('div', {class: 'meta'},
          ...s.allow.map(a => s.restricted.includes(a)
            ? h('span', {class: 'tag restricted', title: a + ' (restricted, overridden)'}, '⚠ ' + base(a))
            : h('span', {class: 'tag', title: a}, base(a))),
          s.restricted.length ? h('span', {class: 'tag restricted'},
            s.restricted_auto ? 'restricted: no approval' : 'restricted: asks first') : null,
          h('span', {class: 'tag' + (s.mode === 'ask' ? ' ask' : '')}, s.mode === 'ask' ? 'asks first' : 'automatic'),
          h('span', {class: 'tag'}, s.uses + (s.max_uses ? '/' + s.max_uses : '') + ' uses')),
        h('div', {class: 'bar'}, h('i', {'data-exp': s.expires_at, 'data-life': life})),
        h('div', {class: 'exp', 'data-until': s.expires_at, 'data-label': 'expires in ', 'data-suffix': ' · ' + clock(s.expires_at)}, ''),
        h('div', {class: 'usage'}, h('code', {}, usage(s)),
          h('button', {onclick: () => navigator.clipboard.writeText(usage(s)).then(() => toast('Copied'))}, 'copy')),
        h('div', {class: 'tactions'},
          h('button', {onclick: () => api('/api/extend', {name: s.name, ttl: '1h'}).then(() => { toast('Extended to 1h from now'); refresh(); })}, 'Reset to 1h'),
          h('button', {class: 'danger', onclick: () => api('/api/forget', {name: s.name}).then(() => { toast('Forgotten'); refresh(); })}, 'Forget'))));
  }));
}

function renderLedger(st) {
  const rows = st.audit.slice(0, 40).map(a => {
    let what = (a.names || []).join(', ');
    if (a.kind === 'ran') what += '  $ ' + shq(a.command) + '  → exit ' + a.exit_code +
      (a.timed_out ? ' (timed out)' : '') + ' · ' + a.duration + 's';
    if (a.why) what += ' (' + a.why + ')';
    if (a.purpose) what += ' — ' + a.purpose;
    return h('tr', {}, h('td', {}, clock(a.t)), h('td', {class: 'k ' + a.kind}, a.kind),
      h('td', {}, what, a.restricted === true ? h('span', {class: 'red'}, '  ⚠ restricted') : null,
        a.redactions ? h('span', {class: 'red'}, '  ✂ ' + a.redactions + ' redacted') : null));
  });
  $('#ledger').replaceChildren(...(rows.length ? rows : [h('tr', {}, h('td', {}, 'nothing yet'))]));
}

async function refresh() {
  try {
    const r = await fetch('/api/state', {cache: 'no-store'});
    if (r.status !== 200) throw new Error('session');
    state = await r.json();
  } catch (e) {
    $('#status').replaceChildren('closed · run ', h('b', {}, 'cloakroom open'));
    return;
  }
  skew = state.now - Date.now() / 1000;
  const now = Date.now() / 1000 + skew;
  $('#status').replaceChildren(h('b', {}, '●'), ` ${state.secrets.length} on the rack · pid ${state.pid} · ` +
    (state.hardening.length ? 'hardened' : 'not hardened'));
  $('#status').title = state.hardening.join('\n');
  // Rebuild a section only when its data changes, so buttons stay put under the cursor.
  const keys = {alerts: JSON.stringify([state.approvals, state.requests]),
    tickets: JSON.stringify(state.secrets), ledger: JSON.stringify(state.audit[0] || null) + state.audit.length};
  if (keys.alerts !== last.alerts) renderAlerts(state, now);
  if (keys.tickets !== last.tickets) renderTickets(state, now);
  if (keys.ledger !== last.ledger) renderLedger(state);
  last = keys; tick();
  if (focusReq) {
    const [kind, id] = focusReq;
    const el = document.getElementById(kind + '-' + id);
    if (el) { el.scrollIntoView({behavior: 'smooth', block: 'center'});
      if (kind === 'request') { const r = state.requests.find(x => x.id === id); if (r) fillFromRequest(r); }
      focusReq = null; }
  }
  document.title = (state.approvals.length || state.requests.length ? '(!) ' : '') + 'Cloakroom';
}

function readHash() {
  const m = location.hash.match(/^#(request|approval)=([\w-]+)/);
  if (m) { focusReq = [m[1], m[2]]; history.replaceState(null, '', '/'); }
}
window.addEventListener('hashchange', () => { readHash(); refresh(); });
readHash();
$('#forgetall').onclick = () => confirm('Forget every secret now?') &&
  api('/api/forget', {all: true}).then(() => { toast('Rack cleared'); refresh(); });
$('#shutdown').onclick = () => confirm('Close the cloakroom? All secrets are wiped from memory.') &&
  api('/api/shutdown', {}).then(() => { toast('Closed'); setTimeout(refresh, 500); });
refresh(); setInterval(refresh, 1500);
"""

APP_HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Cloakroom</title>
<style nonce="__NONCE__">{_STYLE}</style></head>
<body><main>
<header>{_HANGER}<div><h1>Cloakroom</h1>
<div class="sub">Check your secret in here. Claude gets the ticket, never the coat.</div></div>
<div class="pill" id="status">connecting…</div></header>

<div id="alerts"></div>

<div class="grid">
<section>
<h2>Check in</h2>
<form class="card" id="formcard" autocomplete="off">
  <label for="name">Name</label>
  <input id="name" placeholder="GH_TOKEN" pattern="[A-Za-z_][A-Za-z0-9_]*" required spellcheck="false" class="upper">
  <label for="value">Secret</label>
  <div class="pw"><input id="value" type="password" required autocomplete="new-password" spellcheck="false">
  <button type="button" id="reveal">show</button></div>
  <label for="allow">Programs allowed to use it</label>
  <input id="allow" placeholder="gh, curl" required spellcheck="false">
  <div class="hint">Leading/trailing whitespace is trimmed. Shells, interpreters and tools like cat/sed/env are restricted: they could print it.</div>
  <div class="override" id="override">
    <label class="check"><input type="checkbox" id="restricted"> Allow restricted programs (bash, python, cat, sed…)</label>
    <label class="check sub"><input type="checkbox" id="restricted_auto" disabled> Don't ask me before each use of them</label>
    <div class="warn">⚠ A restricted program can print the secret in a form redaction won't catch.
      Every use needs your approval unless you tick the box above.</div>
  </div>
  <label>Expires after</label><div class="seg" id="ttl"></div>
  <label>When Claude uses it</label><div class="seg" id="mode"></div>
  <div class="row">
    <div><label for="uses">Max uses</label><input id="uses" type="number" min="1" placeholder="∞"></div>
    <div><label for="note">Note</label><input id="note" placeholder="what it's for"></div>
  </div>
  <button class="primary" type="submit">Check in →</button>
  <div class="err" id="err"></div>
</form>
</section>
<section>
<h2>On the rack</h2>
<div class="tickets" id="tickets"></div>
</section>
</div>

<h2>Ledger</h2>
<div class="card"><table><tbody id="ledger"></tbody></table></div>
<div class="hint">The ledger shows commands exactly as Claude sent them, placeholders and all. Values are never shown or logged.</div>

<footer>
  <button class="danger" id="forgetall">Forget everything</button>
  <button class="danger" id="shutdown">Close the cloakroom</button>
</footer>
</main>
<div class="toast" id="toast"></div>
<script nonce="__NONCE__">{_SCRIPT}</script>
</body></html>"""

EXPIRED_HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Cloakroom</title>
<style nonce="__NONCE__">{_STYLE} .center{{max-width:520px;margin:18vh auto;text-align:center}}</style></head>
<body><div class="center">{_HANGER}<h1>The cloakroom door is locked</h1>
<p class="sub">This link was single-use or has expired. Run <code>cloakroom open</code> in your terminal
to get a fresh one.</p></div></body></html>"""
