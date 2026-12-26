// The webcam part: draw boxes, then get warned.
import { Watcher, inside } from './watch.js';
import { beep, say, soundDelay, tick, unlock } from './sound.js';

const $ = id => document.getElementById(id);
const HAND_LINES = [[0, 5], [5, 9], [9, 13], [13, 17], [17, 0], [0, 1], [1, 2], [2, 3], [3, 4],
  [5, 6], [6, 7], [7, 8], [9, 10], [10, 11], [11, 12], [13, 14], [14, 15], [15, 16], [17, 18], [18, 19], [19, 20]];
const COLOURS = { ink: '#2b0a3d', yellow: '#ffe14a', white: '#fff', pink: '#ff4f8b' };
const KEEP = 'hold-on-boxes';

export function setupLive(model) {
  const video = $('video'), canvas = $('overlay'), g = canvas.getContext('2d');
  const S = { boxes: [], picked: -1, drag: null, mode: 'draw', step: 0, chance: null, hand: null, tracker: null, watcher: null, took: [], test: null };
  const usable = b => b && [b.x, b.y, b.w, b.h].every(v => v >= 0 && v <= 1) && b.w > 0 && b.h > 0 && typeof b.name === 'string';
  try { S.boxes = JSON.parse(localStorage.getItem(KEEP)).filter(usable).slice(0, 9); } catch { /* nothing saved, or storage is off */ }

  const status = text => { $('status').textContent = text; };
  const save = () => { try { localStorage.setItem(KEEP, JSON.stringify(S.boxes)); } catch { /* storage is off */ } };
  // Boxes are kept as shares of the picture, so they survive a change of size.
  const px = b => ({ x: b.x * canvas.width, y: b.y * canvas.height, w: b.w * canvas.width, h: b.h * canvas.height });

  async function loadTracker() {
    if (S.tracker) return;
    status('Loading the hand tracker, about 22 MB the first time.');
    const { FilesetResolver, HandLandmarker } = await import('./vendor/vision_bundle.mjs');
    const files = await FilesetResolver.forVisionTasks('./vendor/wasm');
    const make = delegate => HandLandmarker.createFromOptions(files, {
      baseOptions: { modelAssetPath: './vendor/hand_landmarker.task', delegate }, runningMode: 'VIDEO', numHands: 1,
      // The usual 0.5 loses a hand that moves fast, which is exactly when it matters here.
      minHandDetectionConfidence: 0.3, minHandPresenceConfidence: 0.15, minTrackingConfidence: 0.15,
    });
    S.tracker = await make('GPU').catch(() => make('CPU'));
    status('Warming up. This takes a few seconds.');
    await new Promise(r => setTimeout(r, 50));
    // The first look is very slow, so spend it on a drawing instead of on your first reach.
    const c = document.createElement('canvas');
    c.width = 640; c.height = 480;
    const x = c.getContext('2d');
    x.fillStyle = '#8d9aa5'; x.fillRect(0, 0, 640, 480);
    x.translate(320, 260); x.strokeStyle = x.fillStyle = '#d9a07a'; x.lineCap = 'round';
    x.beginPath(); x.ellipse(0, 0, 48, 56, 0, 0, 7); x.fill();
    for (const [a, b, e, f, w] of [[0, 40, 0, 300, 60], [-34, -38, -52, -120, 22], [-12, -48, -16, -145, 23], [12, -48, 18, -138, 22], [34, -38, 48, -108, 19], [-40, 10, -100, -40, 25]]) {
      x.lineWidth = w; x.beginPath(); x.moveTo(a, b); x.lineTo(e, f); x.stroke();
    }
    for (let i = 0; i < 4; i++) S.tracker.detectForVideo(c, performance.now());
  }

  async function open() {
    unlock();
    $('open').disabled = true;
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new DOMException('', 'NotSupportedError');
      status('Asking for the camera.');
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false, video: { width: { ideal: 640 }, height: { ideal: 480 }, frameRate: { ideal: 30 }, facingMode: { ideal: 'environment' } },
      });
      video.srcObject = stream;
      await video.play();
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      $('bench').hidden = false;
      $('close').hidden = false;
      await loadTracker();
      $('bench').classList.add('ready');
      list();
      ready();
      loop();
    } catch (e) {
      close();
      status({
        NotAllowedError: 'The camera is blocked. Allow it for this page in your browser, then try again.',
        NotFoundError: 'No camera found. Plug one in, or open this page on a phone.',
        NotReadableError: 'Another app is using the camera. Close it, then try again.',
        NotSupportedError: 'This browser can’t open a camera here. Try a current version of Chrome, Edge, Firefox or Safari.',
      }[e.name] || 'The hand tracker didn’t start. Reload the page and try again.');
      console.error(e);
    }
  }

  function close() {
    setMode('draw');
    video.srcObject?.getTracks().forEach(t => t.stop());
    video.srcObject = null;
    $('bench').hidden = true;
    $('close').hidden = true;
    $('open').disabled = false;
    status('The camera is off.');
  }

  function ready() {
    const n = S.boxes.length;
    $('run').disabled = $('test').disabled = n < 3;
    if (S.mode === 'draw') status(n < 3 ? `Drag a box around each part on the table. ${3 - n} more to go.` : 'Ready. Put the parts in order, then start.');
  }

  function list() {
    $('parts').replaceChildren(...S.boxes.map((b, i) => {
      const li = document.createElement('li'), name = document.createElement('input');
      name.value = b.name; name.maxLength = 24; name.id = `part-${i}`;
      name.setAttribute('aria-label', `Name of part ${i + 1}`);
      name.oninput = () => { b.name = name.value.trim() || `part ${i + 1}`; save(); };
      const button = (text, label, act, off) => {
        const x = document.createElement('button');
        x.type = 'button'; x.textContent = text; x.disabled = off;
        x.setAttribute('aria-label', label); x.onclick = act;
        return x;
      };
      li.append(name,
        button('Earlier', `Move ${b.name} earlier`, () => { S.boxes.splice(i - 1, 0, ...S.boxes.splice(i, 1)); changed(); }, i === 0),
        button('Remove', `Remove ${b.name}`, () => { S.boxes.splice(i, 1); S.picked = -1; changed(); }));
      return li;
    }));
  }
  const changed = () => { save(); list(); ready(); };

  function setMode(mode) {
    S.mode = mode;
    S.pause = false;
    S.test = null;
    $('parts').inert = mode !== 'draw';     // changing the parts halfway would mix up the order
    S.chance = null;
    $('overlay').classList.toggle('drawing', mode === 'draw');
    $('run').textContent = mode === 'run' ? 'Stop' : 'Start the task';
    $('test').textContent = mode === 'test' ? 'Stop the test' : 'Test it on me';
    $('edit').disabled = mode !== 'draw';
    $('bench').classList.remove('alarm');
    if (mode === 'draw') { S.watcher = null; return; }
    S.watcher = new Watcher(model, S.boxes.map(px), {
      guess: p => { S.chance = p; },
      alarm: a => {
        beep();
        a.wall = performance.now();
        $('bench').classList.add('alarm');
        setTimeout(() => $('bench').classList.remove('alarm'), 700);
        if (mode === 'run') {
          const want = S.boxes[S.watcher.allowed].name;
          say(`Hold on. That's the ${S.boxes[a.box].name}. You want the ${want}.`);
          status(`Hold on. That looks like the ${S.boxes[a.box].name}. You want the ${want}.`);
        }
      },
      touch: e => (mode === 'test' ? S.test.end(e.box, e.spare) : touched(e)),
      stopped: () => (mode === 'test' ? S.test.end(-1, null) : status(`Good stop. You want the ${S.boxes[S.watcher.allowed].name}.`)),
    });
  }

  function touched({ box, right, spare }) {
    if (!right) {
      const late = spare === null ? 'No warning before that one.' : `The warning came ${spare.toFixed(2)} s before you touched it.`;
      status(`That was the ${S.boxes[box].name}. ${late} You want the ${S.boxes[S.watcher.allowed].name}.`);
      return;
    }
    tick();
    S.step += 1;
    if (S.step === S.boxes.length) {
      setMode('draw');
      status('Done. Every part in the right order.');
      return;
    }
    S.watcher.allowed = S.step;
    status(`Good. Next, the ${S.boxes[S.step].name}.`);
  }

  function runTask() {
    unlock();
    if (S.mode === 'run') { setMode('draw'); ready(); return; }
    setMode('run');
    S.step = 0;
    status(`Start with the ${S.boxes[0].name}.`);
  }

  // 20 rounds. In 6 of them the page asks for one part while expecting another, so your reach counts as a mistake.
  // That shows whether the beep really stops a hand, which recordings can't.
  function runTest() {
    unlock();
    if (S.mode === 'test') { setMode('draw'); ready(); return; }
    setMode('test');
    const n = S.boxes.length, rounds = Array.from({ length: 20 }, (_, i) => i < 6);
    for (let i = rounds.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [rounds[i], rounds[j]] = [rounds[j], rounds[i]]; }
    const done = [];
    let now, timer, last = -1;
    const next = () => {
      if (S.test !== me) return;       // stopped, or started again
      if (done.length === rounds.length) return finish();
      let ask;
      do ask = Math.floor(Math.random() * n); while (ask === last);
      last = ask;
      const trick = rounds[done.length];
      const allowed = trick ? (ask + 1 + Math.floor(Math.random() * (n - 1))) % n : ask;
      now = { ask, allowed, trick };
      S.watcher.allowed = allowed;
      S.watcher.reset();
      S.pause = false;
      status(`${done.length + 1} of ${rounds.length}. Reach for the ${S.boxes[ask].name}. If it beeps, stop.`);
      say(S.boxes[ask].name);
      timer = setTimeout(() => { if (S.test === me) me.end(-2, null); }, 6000);
    };
    const me = S.test = {
      end(box, spare) {
        if (!now) return;
        clearTimeout(timer);
        done.push({ ...now, box, spare, alarmed: spare !== null || box === -1 });
        now = null;
        S.pause = true;      // the way back is not a reach
        if (box >= 0) tick();
        status('Hand back to where you started.');
        setTimeout(next, 1800);
      },
    };
    const finish = () => {
      const seen = done.filter(r => r.box !== -2), honest = seen.filter(r => !r.trick), tricks = seen.filter(r => r.trick);
      const rows = [
        ['Beeped at a correct reach', honest.filter(r => r.alarmed).length, honest.length],
        ['Beeped before you touched a wrong part', tricks.filter(r => r.alarmed).length, tricks.length],
        ['You stopped before touching it', tricks.filter(r => r.box === -1).length, tricks.length],
      ];
      $('result').hidden = false;
      $('result-rows').replaceChildren(...rows.map(([label, a, b]) => {
        const tr = document.createElement('tr'), th = document.createElement('th'), td = document.createElement('td');
        th.scope = 'row'; th.textContent = label; td.textContent = `${a} of ${b}`;
        tr.append(th, td);
        return tr;
      }));
      const report = { made: new Date().toISOString(), boxes: S.boxes, camera: timing(), rounds: done };
      $('save').onclick = () => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([JSON.stringify(report, null, 1)], { type: 'application/json' }));
        a.download = 'hold-on-test.json';
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
      };
      setMode('draw');
      status(`Test finished. ${20 - seen.length ? `Rounds with no reach, not counted: ${20 - seen.length}.` : 'The results are below.'}`);
    };
    next();
  }

  const middle = a => [...a].sort((x, y) => x - y)[a.length >> 1];
  const timing = () => ({
    look_ms: Math.round(middle(S.took.map(x => x.ms)) || 0),
    pictures_per_second: S.took.length > 1 ? Math.round(1000 * (S.took.length - 1) / (S.took.at(-1).at - S.took[0].at)) : 0,
    hand_seen_percent: S.took.length ? Math.round(100 * S.took.filter(x => x.seen).length / S.took.length) : 0,
    sound_ms: Math.round(1000 * soundDelay()),
  });

  let seenTime = -1;
  function loop() {
    if (!video.srcObject) return;
    if (video.currentTime !== seenTime && video.readyState >= 2) {
      seenTime = video.currentTime;
      const now = performance.now(), found = S.tracker.detectForVideo(video, now).landmarks[0];
      S.took.push({ at: now, ms: performance.now() - now, seen: !!found });
      if (S.took.length > 60) S.took.shift();
      S.hand = found || null;
      if (found && S.watcher && !S.pause) {
        // Follow the point between thumb and first finger: that is what picks things up.
        const x = (found[4].x + found[8].x) / 2 * canvas.width, y = (found[4].y + found[8].y) / 2 * canvas.height;
        S.watcher.add(now / 1000, x, y);
      }
      paint();
      if (S.took.length === 60 && now - (S.told || 0) > 2000) {
        S.told = now;
        const t = timing();
        $('timing').textContent = `${t.pictures_per_second} pictures a second, ${t.look_ms} ms to look for your hand in each. Hand found in ${t.hand_seen_percent}% of the last 60.`;
      }
    }
    requestAnimationFrame(loop);     // pauses by itself while the page is hidden
  }

  function paint() {
    g.clearRect(0, 0, canvas.width, canvas.height);
    const target = S.watcher?.allowed;
    S.boxes.forEach((b, i) => {
      const { x, y, w, h } = px(b), next = S.mode === 'run' && i === target;
      if (S.chance?.[i]) { g.fillStyle = 'rgba(255,79,139,.75)'; g.fillRect(x, y + h * (1 - S.chance[i]), w, h * S.chance[i]); }
      g.lineWidth = next || i === S.picked ? 7 : 4;
      g.strokeStyle = next ? COLOURS.white : COLOURS.yellow;
      g.strokeRect(x, y, w, h);
      g.font = '700 18px "Sofia Sans", sans-serif';
      const label = `${i + 1} ${b.name}`, lw = g.measureText(label).width + 14, ly = y > 28 ? y - 28 : y;
      g.fillStyle = next ? COLOURS.white : COLOURS.yellow;
      g.fillRect(x - 2, ly, lw, 28);
      g.fillStyle = COLOURS.ink;
      g.fillText(label, x + 5, ly + 20);
    });
    if (S.drag) {
      const d = S.drag;
      g.setLineDash([8, 6]); g.strokeStyle = COLOURS.white; g.lineWidth = 3;
      g.strokeRect(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.abs(d.x1 - d.x0), Math.abs(d.y1 - d.y0));
      g.setLineDash([]);
    }
    if (S.hand) {
      const at = i => [S.hand[i].x * canvas.width, S.hand[i].y * canvas.height];
      g.strokeStyle = COLOURS.white; g.lineWidth = 3; g.beginPath();
      for (const [a, b] of HAND_LINES) { g.moveTo(...at(a)); g.lineTo(...at(b)); }
      g.stroke();
    }
  }

  const where = e => {
    const r = canvas.getBoundingClientRect();
    return [(e.clientX - r.left) * canvas.width / r.width, (e.clientY - r.top) * canvas.height / r.height];
  };
  const addBox = (x, y, w, h) => {
    if (S.boxes.length >= 9) { status('Nine parts is the most it can take.'); return; }
    S.boxes.push({ x: x / canvas.width, y: y / canvas.height, w: w / canvas.width, h: h / canvas.height, name: `part ${S.boxes.length + 1}` });
    S.picked = S.boxes.length - 1;
    changed();
  };
  canvas.addEventListener('pointerdown', e => {
    if (S.mode !== 'draw') return;
    const [x, y] = where(e);
    S.picked = S.boxes.findIndex(b => inside(px(b), x, y));
    if (S.picked < 0) { S.drag = { x0: x, y0: y, x1: x, y1: y }; canvas.setPointerCapture(e.pointerId); }
  });
  canvas.addEventListener('pointermove', e => { if (S.drag) [S.drag.x1, S.drag.y1] = where(e); });
  canvas.addEventListener('pointerup', () => {
    const d = S.drag;
    S.drag = null;
    if (d && Math.abs(d.x1 - d.x0) > 20 && Math.abs(d.y1 - d.y0) > 20)
      addBox(Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.abs(d.x1 - d.x0), Math.abs(d.y1 - d.y0));
  });
  canvas.addEventListener('pointercancel', () => { S.drag = null; });
  canvas.addEventListener('keydown', e => {
    const move = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key], b = S.boxes[S.picked];
    if (S.mode !== 'draw' || !move || !b) return;
    e.preventDefault();
    const [a, c] = e.shiftKey ? ['w', 'h'] : ['x', 'y'];
    b[a] = Math.min(1 - (e.shiftKey ? b.x : b.w), Math.max(e.shiftKey ? .04 : 0, b[a] + move[0] * .015));
    b[c] = Math.min(1 - (e.shiftKey ? b.y : b.h), Math.max(e.shiftKey ? .04 : 0, b[c] + move[1] * .015));
    save();
  });
  // Turning a phone changes the shape of the picture, so the boxes have to be checked again.
  video.addEventListener('resize', () => {
    if (!video.srcObject || !video.videoWidth || (canvas.width === video.videoWidth && canvas.height === video.videoHeight)) return;
    setMode('draw');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    ready();
    if (S.boxes.length) status('The picture changed shape. Check that the boxes still sit on the parts.');
  });
  $('edit').onclick = () => {
    const i = S.boxes.length, w = canvas.width * .16, h = canvas.height * .18;
    addBox(canvas.width * (.06 + (i % 5) * .18), canvas.height * (i < 5 ? .12 : .6), w, h);
    canvas.focus();
  };
  $('open').onclick = open;
  $('close').onclick = close;
  $('run').onclick = runTask;
  $('test').onclick = runTest;
  addEventListener('pagehide', () => video.srcObject?.getTracks().forEach(t => t.stop()));
}
