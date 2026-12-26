// Run by tests/test_browser.py. Reads a job on stdin and answers in JSON, using the page's own code.
import { readFileSync } from 'node:fs';
import { Reach, layoutScale, probabilities } from '../site/predict.js';
import { Watcher } from '../site/watch.js';

const job = JSON.parse(readFileSync(0, 'utf8'));
if (job.kind === 'numbers') {
  console.log(JSON.stringify(job.reaches.map(r => {
    const reach = new Reach(r.places);
    const rows = r.xy.map(([x, y], i) => reach.add(r.t[i], x, y));
    return { scale: layoutScale(r.places), rows, probs: rows.map(x => probabilities(job.model, x)) };
  })));
} else {
  const log = [];
  const w = new Watcher(job.model, job.boxes, {
    alarm: a => log.push({ what: 'alarm', ...a }), touch: e => log.push({ what: 'touch', ...e }), stopped: () => log.push({ what: 'stopped' }),
  });
  w.allowed = job.allowed;
  job.path.forEach(([t, x, y]) => w.add(t, x, y));
  console.log(JSON.stringify(log));
}
