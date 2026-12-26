// Turns a live stream of hand positions into reaches, touches and warnings.
import { Reach, layoutScale, probabilities, risk } from './predict.js';

const REST = 0.35;        // layout units a second; slower than this, the hand is resting
const REST_TIME = 0.2;    // seconds of rest that end a reach
const TOUCH_TIME = 0.12;  // seconds of slow movement inside a box that count as touching it
const HOME = 0.25;        // layout units; closer than this to where it set off, the hand is home
const LOST = 0.4;         // seconds without a hand before we start again

export const inside = (b, x, y) => x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h;
const centre = b => [b.x + b.w / 2, b.y + b.h / 2];

export class Watcher {
  /** boxes: [{x, y, w, h}], in the same units as the positions. on: {alarm, touch, guess} */
  constructor(model, boxes, on = {}) {
    Object.assign(this, { model, boxes, on });
    this.scale = layoutScale(boxes.map(centre));
    this.allowed = 0;
    this.touching = -1;
    this.home = null;       // where the hand set off from; going back there is never a mistake
    this.reset();
  }

  reset() {
    this.reach = null;
    this.trail = [];
    this.alarmed = null;
    this.slowSince = null;
    this.restSince = null;
  }

  start(t, x, y) {
    // The box the hand is leaving is not somewhere it can be going.
    const here = this.boxes.findIndex(b => inside(b, x, y));
    this.places = this.boxes.map((_, i) => i).filter(i => i !== here);
    // Unless we lost the hand on the way and it turned up there: then it has just arrived.
    this.arrived = this.was !== undefined && this.was !== here ? here : -1;
    const targets = this.places.map(i => centre(this.boxes[i]));
    // Going home counts as one more place, unless the hand is there already.
    if (this.home && Math.hypot(x - this.home[0], y - this.home[1]) > HOME * this.scale) targets.push(this.home);
    this.reach = new Reach(targets, this.scale);
    this.from = [x, y];
    this.alarmed = null;
    this.reach.add(t, x, y);
  }

  add(t, x, y) {
    if (this.last && (t <= this.last || t - this.last > LOST)) this.reset();
    this.last = t;
    const over = this.boxes.findIndex(b => inside(b, x, y));
    if (over !== this.touching) this.touching = -1;

    if (!this.reach) {
      this.start(t, x, y);
      this.was = over;
      return;
    }
    this.was = over;
    const p = probabilities(this.model, this.reach.add(t, x, y));
    const speed = this.reach.speed;

    // Passing over a box is not touching it: the hand has to slow down there.
    const slow = speed < Math.max(REST, 0.35 * this.reach.peak);
    this.slowSince = over >= 0 && slow ? this.slowSince ?? t : null;
    if (over >= 0 && over !== this.touching && this.slowSince !== null && t - this.slowSince >= TOUCH_TIME
        && (this.places.includes(over) || this.arrived === over)) {
      this.touching = over;
      if (this.boxes.every(b => !inside(b, ...this.from))) this.home = this.from;
      const alarm = this.alarmed;
      this.on.touch?.({ box: over, right: over === this.allowed, t, spare: alarm && this.slowSince - alarm.t });
      this.reset();
      return;
    }

    if (speed < REST) {
      this.restSince ??= t;
      if (t - this.restSince >= REST_TIME) {
        if (this.alarmed && this.touching < 0) this.on.stopped?.({ t, ...this.alarmed });
        this.reset();
        this.start(t, x, y);
        this.restSince = t;
        this.on.guess?.(null);
        return;
      }
    } else this.restSince = null;

    const chance = this.boxes.map((_, i) => p[this.places.indexOf(i)] ?? 0);
    this.on.guess?.(chance);
    const local = this.places.indexOf(this.allowed);
    const r = risk(p.slice(0, this.places.length), local);
    if (!this.alarmed && r.value >= this.model.level && speed > REST) {
      this.alarmed = { t, box: this.places[r.place], chance: r.value };
      this.on.alarm?.(this.alarmed);
    }
  }
}
