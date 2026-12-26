// Which place is the hand going to? The same sums as holdon/features.py and holdon/models.py.
// tests/test_browser.py checks that both give the same numbers.

const WINDOW = 0.1;
const STILL = 0.15;

export function layoutScale(targets) {
  const gaps = [];
  for (let i = 0; i < targets.length; i++)
    for (let j = i + 1; j < targets.length; j++)
      gaps.push(Math.hypot(targets[i][0] - targets[j][0], targets[i][1] - targets[j][1]));
  gaps.sort((a, b) => a - b);
  const m = gaps.length >> 1;
  return gaps.length % 2 ? gaps[m] : (gaps[m - 1] + gaps[m]) / 2;
}

const clip = (x, lo, hi) => Math.min(hi, Math.max(lo, x));

function versusOthers(x, best) {
  return x.map((v, k) => v - best(...x.filter((_, j) => j !== k)));
}

/** Follows one reach, a frame at a time. Positions are in any unit; time is in seconds. */
export class Reach {
  constructor(targets, scale = layoutScale(targets)) {
    this.scale = scale;
    this.q = targets.map(([x, y]) => [x / scale, y / scale]);
    this.t = [];
    this.p = [];
    this.peak = 0;
  }

  add(t, x, y) {
    this.t.push(t);
    this.p.push([x / this.scale, y / this.scale]);
    return this.features();
  }

  velocity() {
    const { t, p } = this, i = p.length - 1;
    if (i === 0) return [0, 0];
    let j = i - 1;
    while (j > 0 && t[i] - t[j - 1] <= WINDOW + 1e-6) j--;
    const dt = t[i] - t[j];
    return [(p[i][0] - p[j][0]) / dt, (p[i][1] - p[j][1]) / dt];
  }

  features() {
    const { q, p, t } = this, i = p.length - 1, now = p[i], from = p[0];
    const v = this.velocity(), speed = Math.hypot(...v);
    this.speed = speed;
    this.peak = Math.max(this.peak, speed);
    const moving = speed > STILL;
    const step = [now[0] - from[0], now[1] - from[1]], moved = Math.hypot(...step);
    const dist = [], heading = [], path = [], miss = [], first = [];
    for (const [x, y] of q) {
      const gx = x - now[0], gy = y - now[1], d = Math.hypot(gx, gy);
      const f = Math.hypot(x - from[0], y - from[1]);
      const along = moving ? (gx * v[0] + gy * v[1]) / speed : 0;
      dist.push(d);
      first.push(f);
      heading.push(along / Math.max(d, 1e-6));
      miss.push(along > 0 ? Math.sqrt(Math.max(d * d - along * along, 0)) : d);
      path.push(moved > 0.02
        ? ((x - from[0]) * step[0] + (y - from[1]) * step[1]) / (moved * Math.max(f, 1e-6)) : 0);
    }
    const near = Math.min(...dist);
    const h = versusOthers(heading, Math.max), w = versusOthers(path, Math.max), m = versusOthers(miss, Math.min);
    return q.map((_, k) => [
      dist[k], heading[k], path[k],
      clip(1 - dist[k] / Math.max(first[k], 1e-6), -2, 1),
      miss[k], heading[k] * speed, first[k],
      dist[k] - near, h[k], w[k], m[k],
      speed, this.peak > 0 ? speed / this.peak : 0, moved, t[i] - t[0],
    ].map(x => clip(x, -10, 10)));
  }
}

export function probabilities(model, rows) {
  const scores = rows.map(row => {
    let x = model.columns.map((c, i) => (row[c] - model.mean[i]) / model.std[i]);
    model.layers.forEach(({ w, b }, n) => {
      x = w.map((line, i) => line.reduce((s, a, j) => s + a * x[j], b[i]));
      if (n < model.layers.length - 1) x = x.map(z => Math.max(z, 0));
    });
    return x[0];
  });
  const top = Math.max(...scores), e = scores.map(s => Math.exp(s - top));
  const sum = e.reduce((a, b) => a + b);
  return e.map(x => x / sum);
}

/** How sure we are that the hand is going to one particular wrong place. */
export function risk(p, allowed) {
  let worst = -1;
  p.forEach((x, k) => { if (k !== allowed && (worst < 0 || x > p[worst])) worst = k; });
  return { value: p[worst], place: worst };
}
