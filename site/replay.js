// Plays back real recorded reaches and shows when the alarm would have gone off.
import { Reach, probabilities, risk } from './predict.js';
import { beep, unlock } from './sound.js';

const NS = 'http://www.w3.org/2000/svg';
const NEED = 0.35;
const el = (tag, attrs = {}, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.append(e);
  return e;
};
const $ = id => document.getElementById(id);

/** Work out the whole reach up front: a guess for every frame. */
function solve(model, r) {
  const reach = new Reach(r.places);
  return r.xy.map(([x, y], i) => probabilities(model, reach.add(i / 30, x, y)));
}

export function startReplay(model, replays) {
  const svg = $('mat'), state = { n: 0, right: 0, frame: 0, timer: 0, slow: true };
  let dots, trail, hand, fit, guesses, alarmAt;

  function layout(r) {
    const all = [...r.places, ...r.xy], xs = all.map(p => p[0]), ys = all.map(p => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const k = Math.min(820 / (x1 - x0), 400 / (y1 - y0));
    const dx = 500 - k * (x0 + x1) / 2, dy = 280 - k * (y0 + y1) / 2;
    fit = ([x, y]) => [x * k + dx, y * k + dy];
  }

  function draw() {
    const r = replays[state.n];
    layout(r);
    guesses = solve(model, r);
    svg.replaceChildren();
    trail = el('polyline', { class: 'trail' }, svg);
    dots = r.places.map((p, i) => {
      const [x, y] = fit(p);
      const g = el('g', { class: 'place', transform: `translate(${x} ${y})`, tabindex: 0, role: 'button' }, svg);
      el('circle', { r: 34, class: 'pad' }, g);
      const fill = el('circle', { r: 0, class: 'chance' }, g);
      el('text', { y: 9 }, g).textContent = i + 1;
      const choose = () => { state.right = i; play(); };
      g.addEventListener('click', choose);
      g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(); } });
      return { g, fill };
    });
    hand = el('circle', { r: 15, class: 'hand' }, svg);
  }

  function mark() {
    dots.forEach(({ g }, i) => {
      g.classList.toggle('right', i === state.right);
      g.setAttribute('aria-label', `Part ${i + 1}${i === state.right ? ', the right one' : ''}`);
    });
    const k = guesses.findIndex(p => risk(p, state.right).value >= model.level);
    alarmAt = k < 0 ? Infinity : k;
  }

  function show(f) {
    const r = replays[state.n];
    state.frame = f;
    trail.setAttribute('points', r.xy.slice(0, f + 1).map(p => fit(p).join()).join(' '));
    const [x, y] = fit(r.xy[f]);
    hand.setAttribute('cx', x);
    hand.setAttribute('cy', y);
    guesses[f].forEach((p, i) => dots[i].fill.setAttribute('r', 34 * Math.sqrt(p)));
    $('stage').classList.toggle('alarm', f >= alarmAt);
  }

  function verdict() {
    const r = replays[state.n], end = r.xy.length - 1, spare = (end - alarmAt) / 30;
    const wrong = r.goal !== state.right, out = $('verdict');
    const goal = `The hand went to part ${r.goal + 1}. The right one was part ${state.right + 1}.`;
    if (!wrong) out.textContent = alarmAt < Infinity
      ? 'False alarm. The hand was going to the right part and it beeped anyway.'
      : `Quiet, as it should be. The hand went to part ${r.goal + 1}, the right one.`;
    else if (alarmAt === Infinity) out.textContent = `Missed. ${goal} There was no warning.`;
    else if (spare >= NEED - 1e-9) out.textContent = `In time. ${goal} It beeped ${spare.toFixed(2)} seconds before the touch.`;
    else out.textContent = `Too late to stop most people. ${goal} It beeped ${spare.toFixed(2)} seconds before the touch.`;
  }

  function play() {
    clearTimeout(state.timer);
    mark();
    const last = replays[state.n].xy.length - 1;
    $('verdict').textContent = `Reaching. Part ${state.right + 1} is the right one.`;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { show(last); verdict(); return; }
    const step = f => {
      show(f);
      if (f === alarmAt) beep();
      if (f < last) state.timer = setTimeout(step, state.slow ? 110 : 33, f + 1);
      else verdict();
    };
    step(0);
  }

  function next(by) {
    state.n = (state.n + by + replays.length) % replays.length;
    draw();
    // Most of the time, make the reach a mistake: pick some other part as the right one.
    const r = replays[state.n];
    state.right = state.n % 4 === 3 ? r.goal : (r.goal + 1 + state.n % (r.places.length - 1)) % r.places.length;
    $('count').textContent = `Reach ${state.n + 1} of ${replays.length}`;
    play();
  }

  $('again').onclick = () => { unlock(); play(); };
  $('next').onclick = () => { unlock(); next(1); };
  $('slow').onchange = e => { state.slow = e.target.checked; play(); };
  next(0);
}
