// Runs whole movements through the page's live code. Called by holdon/live.py, which explains the setup.
import { readFileSync } from 'node:fs';
import { Watcher } from '../site/watch.js';

const { model, reaches, half, home } = JSON.parse(readFileSync(0, 'utf8'));
const out = reaches.map(r => {
  const boxes = r.places.map(([x, y]) => ({ x: x - half, y: y - half, w: 2 * half, h: 2 * half }));
  const got = { out: null, touched: false, back: false };
  let t = 0, back = false;
  const w = new Watcher(model, boxes, {
    alarm: a => { if (back) got.back = true; else got.out ??= a.t; },
    touch: e => { if (!back && e.box === r.goal) got.touched = true; },
  });
  const go = p => { w.add(t, ...p); t += 1 / 30; };
  const stay = (p, n) => { for (let i = 0; i < n; i++) go(p); };
  w.allowed = r.allowed;
  stay(r.xy[0], 15);
  const touch = t + r.touch / 30;
  r.xy.forEach(go);
  stay(r.xy.at(-1), 15);
  back = true;
  w.allowed = r.next;
  if (w.home) w.home = home ? [w.home[0] + r.shift[0], w.home[1] + r.shift[1]] : null;
  [...r.xy].reverse().forEach(go);
  stay(r.xy[0], 10);
  return { ...got, lead: got.out === null ? null : touch - got.out };
});
console.log(JSON.stringify(out));
