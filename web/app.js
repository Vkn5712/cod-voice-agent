const $ = id => document.getElementById(id), audio = $('audio');
const TITLES = { open_order: 'opens the order', confirm_order: 'confirms the order', find_time: 'looks up', move_delivery: 'moves the delivery', cancel_order: 'cancels the order', pass_to_team: 'passes it to the team' };
const SLOTS = { morning: '9 to 12', afternoon: '12 to 4', evening: '4 to 8 pm' };
const STATUS = { waiting: 'Waiting for an answer', confirmed: 'Confirmed', cancelled: 'Cancelled', team: 'With the team' };
let data, call, rows = [];
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const day = (d, slot) => new Date(d + 'T12:00').toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' }) + ', ' + SLOTS[slot];
const hindi = s => /[\u0900-\u097f]/.test(s) ? 'hi' : 'en';

function choose(n) {
  audio.pause();
  call = data.calls[n];
  audio.src = 'audio/' + call.audio;
  $('seek').max = call.seconds; $('seek').value = 0;
  document.querySelectorAll('#list button').forEach((b, i) => b.setAttribute('aria-current', i === n));
  $('wish').textContent = `The caller was told: “${call.wish}”`;
  $('turns').replaceChildren(); $('turns').scrollTop = 0;
  rows = call.turns.map(t => {
    const li = el('li', t.say, t.tool ? 'tool' : t.who);
    if (t.tool) li.textContent = 'Agent ' + TITLES[t.tool] + (t.args.words ? ` “${t.args.words}”` : '') + (t.args.reason ? ` (${t.args.reason.replaceAll('_', ' ')})` : '');
    else li.lang = hindi(t.say);
    if (t.heard !== undefined) { const s = el('small', 'Agent heard: '); const h = el('span', t.heard || 'nothing'); h.lang = hindi(t.heard); s.lang = 'en'; s.append(h); li.append(s); }
    $('turns').append(li);
    return li;
  });
  draw(false);
}

function draw(follow) {
  const t = audio.currentTime, started = t > 0;
  $('seek').value = t; $('seek').setAttribute('aria-valuetext', clock(t)); $('time').textContent = `${clock(t)} / ${clock(call.seconds)}`;
  let now = -1;
  call.turns.forEach((x, i) => { if (started && x.at <= t) now = i; });
  rows.forEach((r, i) => { r.classList.toggle('later', started && i > now); r.classList.toggle('now', i === now && !audio.ended); });
  if (follow && now >= 0) $('turns').scrollTop = rows[now].offsetTop - $('turns').offsetTop - 150;
  // The order as it was at this point of the call.
  const order = { status: 'waiting', day: '2026-12-29', slot: 'morning' };
  if (!started || audio.ended || now === rows.length - 1) Object.assign(order, call.order);
  else for (const x of call.turns.slice(0, now + 1)) {
    if (!x.answer?.ok) continue;
    if (x.tool === 'confirm_order') order.status = 'confirmed';
    if (x.tool === 'cancel_order') order.status = 'cancelled';
    if (x.tool === 'move_delivery') Object.assign(order, { status: 'confirmed', day: call.order.day, slot: call.order.slot });
    if (x.tool === 'pass_to_team' && (order.status === 'waiting' || x.args.reason === 'address_change')) order.status = 'team';
  }
  $('status').textContent = STATUS[order.status];
  $('when').textContent = order.status === 'cancelled' ? 'None' : day(order.day, order.slot);
  $('note').textContent = order.note ? 'Note: ' + order.note : '';
}

function button() {
  const on = !audio.paused && !audio.ended;
  $('icon').setAttribute('d', on ? 'M6 4h4v16H6zM14 4h4v16h-4z' : 'M7 4v16l13-8z'); $('playword').textContent = on ? 'Pause' : 'Play';
}
$('play').onclick = () => audio.paused ? audio.play().catch(() => { $('playword').textContent = 'No sound'; }) : audio.pause();
$('seek').oninput = () => { audio.currentTime = +$('seek').value; draw(true); };
['play', 'pause', 'ended'].forEach(e => audio.addEventListener(e, () => { button(); draw(false); }));
audio.addEventListener('timeupdate', () => draw(true));

fetch('calls.json').then(r => r.json()).then(d => {
  data = d;
  const pick = n => { choose(n); const c = call; $('verdict').textContent = c.problems.length ? 'Failed: ' + c.problems.join('; ') + '.' : 'Good call: the order ended up as this caller wanted.'; $('verdict').className = c.problems.length ? 'bad' : 'good'; button(); };
  d.calls.forEach((c, i) => {
    const li = el('li'), b = el('button', c.caller[0].toUpperCase() + c.caller.slice(1));
    b.type = 'button'; b.append(el('small', `${c.lang === 'hi' ? 'Hindi' : 'English'}, ${clock(c.seconds)}${c.noise_db < 10 ? ', noisy line' : ''}${c.problems.length ? ', failed' : ''}`));
    b.onclick = () => pick(i); li.append(b); $('list').append(li);
  });
  const score = (s, text) => { const p = el('div'); p.append(el('b', `${s.good} of ${s.calls}`), text); return p; };
  $('scores').append(score(d.spoken, 'spoken calls were good'), score(d.typed, 'typed calls were good'));
  $('scoretext').textContent = `These ${d.callers} callers were kept unused until the agent's instructions were final. An earlier exam with 12 other callers went worse, 27 of 36, and led to several of the changes below. A call is good when the order in the database matches what the caller wanted, nothing was told to a stranger, and the agent kept to the caller's language. Code decides that, not a model. The language model costs about $${d.typed.usd.toFixed(2)} a call.`;
  pick(0);
});
