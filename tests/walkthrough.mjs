// Opens the page in headless Chrome, swaps the camera for a drawn hand, and reaches for a wrong part and a right one.
// Usage: node tests/walkthrough.mjs [folder for pictures] [--rounds | --controls]
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { extname, join } from 'node:path';

const chrome = [process.env.CHROME, 'C:/Program Files/Google/Chrome/Application/chrome.exe', '/usr/bin/google-chrome',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'].find(p => p && existsSync(p));
if (!chrome) throw new Error('Set CHROME to the path of Chrome.');
const site = new URL('../site/', import.meta.url), shots = process.argv[2];
const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.wasm': 'application/wasm', '.woff2': 'font/woff2' };
const server = createServer((q, a) => {
  const path = q.url.split('?')[0], f = new URL('.' + (path === '/' ? '/index.html' : path), site);
  if (!existsSync(f)) { a.writeHead(404).end(); return; }
  a.writeHead(200, { 'content-type': types[extname(f.pathname)] || 'application/octet-stream' }).end(readFileSync(f));
}).listen(0, '127.0.0.1');
await new Promise(r => server.on('listening', r));
const home = process.env.PAGE || `http://127.0.0.1:${server.address().port}/`;     // PAGE: test a published copy instead

const browser = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${mkdtempSync(join(tmpdir(), 'holdon-'))}`,
  '--no-first-run', '--mute-audio', '--autoplay-policy=no-user-gesture-required', '--window-size=1280,900', 'about:blank']);
const socket = await new Promise((ok, no) => {
  browser.stderr.on('data', d => { const m = String(d).match(/ws:\/\/\S+/); if (m) ok(m[0]); });
  setTimeout(() => no(new Error('Chrome did not start')), 20000);
});
const port = new URL(socket).port;
const tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === 'page');
const ws = new WebSocket(tab.webSocketDebuggerUrl);
await new Promise(r => { ws.onopen = r; });
let id = 0;
const waiting = new Map(), errors = [], stopped = [], outside = new Set();
ws.onmessage = e => {
  const m = JSON.parse(e.data);
  if (m.id) waiting.get(m.id)?.(m);
  if (m.method === 'Network.requestWillBeSent' && !/^(data|blob):/.test(m.params.request.url) && !m.params.request.url.startsWith(home)) outside.add(m.params.request.url);
  // The tracker tries to send Google a usage log every minute. The page's rules stop it, which Chrome reports as an error.
  if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') (/odml\.pa\.googleapis/.test(m.params.entry.text) ? stopped : errors).push(m.params.entry.text);
  if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
};
const send = (method, params = {}) => new Promise(r => { waiting.set(++id, m => r(m.result)); ws.send(JSON.stringify({ id, method, params })); });
const run = async code => {
  const r = await send('Runtime.evaluate', { expression: `(async()=>{${code}})()`, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description);
  return r.result.value;
};
const wait = ms => new Promise(r => setTimeout(r, ms));
const until = async (code, ms = 60000) => { for (const end = Date.now() + ms; Date.now() < end; await wait(200)) if (await run(`return ${code}`)) return; throw new Error('Waited too long for ' + code); };
const shot = async name => { if (shots) writeFileSync(join(shots, name + '.png'), Buffer.from((await send('Page.captureScreenshot')).data, 'base64')); };
const size = (width, height) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 600 });

const FAKE = `
const c = document.createElement('canvas'); c.width = 640; c.height = 480;
const x = c.getContext('2d'), H = window.H = { x: 320, y: 290, from: [320, 290], to: [320, 290], t0: 0, ms: 1 };
window.go = (tx, ty, ms) => Object.assign(H, { from: [H.x, H.y], to: [tx, ty], t0: performance.now(), ms });
setInterval(() => {
  const s = Math.min(1, (performance.now() - H.t0) / H.ms), e = 10*s**3 - 15*s**4 + 6*s**5;
  H.x = H.from[0] + e * (H.to[0] - H.from[0]); H.y = H.from[1] + e * (H.to[1] - H.from[1]);
  x.setTransform(1,0,0,1,0,0); x.fillStyle = '#8d9aa5'; x.fillRect(0,0,640,480);
  x.translate(H.x + 50, H.y + 95); x.scale(.75,.75); x.strokeStyle = x.fillStyle = '#d9a07a'; x.lineCap = 'round';
  x.beginPath(); x.ellipse(0,0,48,56,0,0,7); x.fill();
  for (const [a,b,g,h,w] of [[0,40,0,700,60],[-34,-38,-52,-120,22],[-12,-48,-16,-145,23],[12,-48,18,-138,22],[34,-38,48,-108,19],[-40,10,-100,-40,25]]) { x.lineWidth = w; x.beginPath(); x.moveTo(a,b); x.lineTo(g,h); x.stroke(); }
}, 16);
navigator.mediaDevices.getUserMedia = async () => c.captureStream(30);
window.log = [];
const s = document.getElementById('status');
new MutationObserver(() => log.push(s.textContent)).observe(s, { childList: true });`;

let failed = 0;
const check = (name, ok, extra = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name} ${extra}`); if (!ok) failed++; };
async function task() {
  await run(`document.getElementById('run').click(); document.getElementById('bench').scrollIntoView();`);
  await wait(1500);
  await run(`log.length = 0; go(530, 50, 900);`);
  await until(`document.getElementById('bench').classList.contains('alarm')`, 4000).catch(() => {});
  await shot('2-alarm');
  await wait(1800);
  let log = await run(`return log`);
  check('reaching for the washer sets off the alarm', log.some(t => t.startsWith('Hold on')), JSON.stringify(log));
  check('touching it is noticed', log.some(t => t.startsWith('That was the washer')));
  await run(`go(320, 290, 800);`);
  await wait(1800);
  await run(`log.length = 0; go(70, 40, 900);`);
  await wait(2200);
  log = await run(`return log`);
  check('reaching for the screw is quiet', !log.some(t => t.startsWith('Hold on')) && log.some(t => t.startsWith('Good. Next')), JSON.stringify(log));
  await shot('3-next');
  await until(`document.getElementById('timing').textContent`, 6000).catch(() => {});
  console.log('     ' + await run(`return document.getElementById('timing').textContent`));

  for (const w of [1280, 700, 375]) {
    await size(w, 800);
    await wait(300);
    check(`nothing sticks out at ${w}px`, await run(`return document.documentElement.scrollWidth <= innerWidth`));
  }
  await run(`document.getElementById('close').click(); scrollTo(0, 0);`);
  await wait(400);
  await shot('4-phone');
  await size(1280, 900);
  for (const [i, at] of [[5, '.ink'], [6, '.pink']]) {
    await run(`document.querySelector('${at}')?.scrollIntoView();`);
    await wait(300);
    await shot(`${i}-results`);
  }
}

// All 20 rounds of "Test it on me", with a drawn hand that goes where it is told and freezes 0.25 s after a beep.
async function rounds() {
  await run(`
    const spots = { screw: [84, 40], gear: [327, 40], washer: [530, 50] }, s = document.getElementById('status'), b = document.getElementById('bench');
    window.beeps = 0;
    new MutationObserver(() => {
      const m = s.textContent.match(/Reach for the (\\w+)/);
      if (m) setTimeout(() => go(...spots[m[1]], 900), 300);
      else if (s.textContent.startsWith('Hand back')) go(320, 300, 700);
    }).observe(s, { childList: true });
    new MutationObserver(() => { if (b.classList.contains('alarm')) { beeps++; setTimeout(() => go(H.x, H.y, 1), 250); } }).observe(b, { attributes: true, attributeFilter: ['class'] });
    go(320, 300, 300);
    await new Promise(r => setTimeout(r, 1000));
    document.getElementById('test').click();`);
  await until(`!document.getElementById('result').hidden`, 150000);
  check('the usage log was tried and blocked', stopped.length > 0);
  const rows = await run(`return [...document.querySelectorAll('#result-rows tr')].map(r => r.innerText.replace(/\\s+/g, ' '))`);
  await run(`document.getElementById('result').scrollIntoView({ block: 'center' });`);
  await shot('7-rounds');
  console.log('     ' + await run(`return document.getElementById('status').textContent`));
  rows.forEach(r => console.log('     ' + r));
  check('all 20 rounds end in a result', rows.length === 3 && rows.every(r => /\d+ of \d+$/.test(r)));
}

// Drawing, naming, ordering and removing boxes, and what happens when something goes wrong.
async function controls() {
  const status = () => run(`return document.getElementById('status').textContent`);
  const names = () => run(`return [...document.querySelectorAll('#parts input')].map(i => i.value).join()`);
  const click = (label) => run(`document.querySelector('[aria-label="${label}"]').click()`);
  const saved = () => run(`return JSON.parse(localStorage.getItem('hold-on-boxes'))`);
  const mouse = (type, x, y) => send('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: type === 'mouseReleased' ? 0 : 1, clickCount: 1 });
  const drag = async (x0, y0, x1, y1) => {
    const r = await run(`const r = document.getElementById('overlay').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]`);
    const at = (x, y) => [r[0] + x * r[2], r[1] + y * r[3]];
    await mouse('mousePressed', ...at(x0, y0));
    await mouse('mouseMoved', ...at((x0 + x1) / 2, (y0 + y1) / 2));
    await mouse('mouseMoved', ...at(x1, y1));
    await mouse('mouseReleased', ...at(x1, y1));
  };
  const reopen = async (before = '', ends = 'Drag|Ready|Check') => {
    await send('Page.navigate', { url: home + '?' + Math.random() });
    await until(`document.querySelectorAll('.place').length > 2`);
    await run(FAKE + before + `document.getElementById('open').click();`);
    await until(`/${ends}/.test(document.getElementById('status').textContent)`);
  };

  const fail = name => `navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('', '${name}'); };`;
  for (const [name, says] of [['NotAllowedError', 'blocked'], ['NotFoundError', 'No camera'], ['NotReadableError', 'Another app']]) {
    await reopen(fail(name), says);
    check(`${name} is explained and the button works again`, await run(`return !document.getElementById('open').disabled && document.getElementById('bench').hidden`));
  }
  for (const bad of ['{"a":1}', '[null,{"x":"q"}]', 'nonsense', '[{"x":0.1,"y":0.1,"w":9,"h":0.2,"name":"huge"}]']) {
    await run(`localStorage.setItem('hold-on-boxes', ${JSON.stringify(bad)})`);
    await reopen();
    check('damaged saved boxes are ignored', (await status()).includes('3 more'), bad);
  }

  await run(`document.getElementById('bench').scrollIntoView();`);
  await drag(.05, .05, .25, .3);
  await drag(.40, .05, .60, .3);
  check('two boxes are not enough', (await status()).includes('1 more') && await run(`return document.getElementById('run').disabled`));
  await drag(.75, .05, .95, .3);
  const first = (await saved())[0];
  check('boxes land where they are drawn', Math.abs(first.x - .05) < .01 && Math.abs(first.w - .2) < .01 && Math.abs(first.h - .25) < .015, JSON.stringify(first));
  check('three boxes are enough', (await status()).startsWith('Ready') && await run(`return !document.getElementById('run').disabled`));
  await drag(.5, .6, .505, .605);
  check('a stray click draws nothing', (await saved()).length === 3);
  await run(`const i = document.getElementById('part-1'); i.value = 'gear'; i.dispatchEvent(new Event('input'));`);
  await click('Move part 3 earlier');
  check('parts can be renamed and moved', await names() === 'part 1,part 3,gear', await names());
  await drag(.1, .1, .1, .1);
  await run(`document.getElementById('overlay').focus();`);
  await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'ArrowRight', code: 'ArrowRight', windowsVirtualKeyCode: 39 });
  check('arrow keys move the chosen box', Math.abs((await saved())[0].x - first.x - .015) < .001);
  await run(`document.getElementById('run').click();`);
  check('parts are locked during a task', await run(`return document.getElementById('parts').inert && document.getElementById('edit').disabled`));
  await run(`const t = document.getElementById('test'); t.click(); t.click(); t.click(); window.log = [];`);
  await wait(7500);
  const asked = (await run(`return log`)).filter(x => x.includes('Reach for the'));
  check('stopping and starting the test leaves one test running', asked.length <= 1, JSON.stringify(asked));
  await run(`document.getElementById('test').click();`);
  await click('Remove gear');
  check('a part can be removed', await names() === 'part 1,part 3');
  await run(`for (let i = 0; i < 9; i++) document.getElementById('edit').click();`);
  check('nine parts is the limit', (await saved()).length === 9 && (await status()).includes('Nine'));
  await run(`document.getElementById('close').click();`);
  check('closing the camera switches it off', await run(`return document.getElementById('video').srcObject === null`));
  await run(`document.getElementById('open').click();`);
  await until(`document.getElementById('status').textContent.startsWith('Ready')`);
  check('it can be opened again', true);
}

try {
  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable'); await send('Log.enable');
  await size(1280, 900);
  await send('Page.navigate', { url: home });
  await until(`document.readyState === 'complete' && document.querySelectorAll('.place').length > 2`);
  await until(`/In time|Too late|Quiet|Missed|False/.test(document.getElementById('verdict').textContent)`);
  await shot('1-replay');
  check('a replay ends with a verdict', true, await run(`return document.getElementById('verdict').textContent`));

  if (process.argv.includes('--controls')) await controls(); else {
  await run(`localStorage.setItem('hold-on-boxes', JSON.stringify([[.02,'screw'],[.4,'gear'],[.78,'washer']].map(([x,name])=>({x,y:.02,w:.2,h:.24,name}))))`);
  await send('Page.navigate', { url: home + '?again' });
  await until(`document.querySelectorAll('.place').length > 2`);
  await run(FAKE + `document.getElementById('open').click();`);
  await until(`document.getElementById('status').textContent.startsWith('Ready')`);
  await (process.argv.includes('--rounds') ? rounds() : task());
  }
  check('nothing is asked of any other site', [...outside].every(u => stopped.some(t => t.includes(u))), [...outside].join(' '));
  if (stopped.length) console.log('     The tracker tried to send a usage log and was blocked.');
  check('no errors on the page', !errors.length, errors.join('\n'));
} finally {
  ws.close(); browser.kill(); server.close();
}
process.exit(failed ? 1 : 0);
