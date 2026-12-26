let ctx;
export let muted = false;
export const setMuted = v => { muted = v; if (v) speechSynthesis?.cancel(); };

/** Browsers only allow sound after a click, so call this from one. */
export function unlock() {
  ctx ??= new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
  if (ctx.state === 'suspended') ctx.resume();
}

function tone(freq, length, type = 'square', loud = 0.25) {
  if (!ctx || muted || ctx.state !== 'running') return;
  const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime;
  o.type = type;
  o.frequency.value = freq;
  g.gain.setValueAtTime(loud, t);
  g.gain.exponentialRampToValueAtTime(0.001, t + length);
  o.connect(g).connect(ctx.destination);
  o.start(t);
  o.stop(t + length);
}
export const beep = () => tone(980, 0.35);
export const tick = () => tone(520, 0.12, 'sine', 0.2);

export function say(text) {
  if (muted || !window.speechSynthesis) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  // Prefer a voice that runs on this computer, so nothing is sent anywhere.
  const voices = speechSynthesis.getVoices().filter(v => v.lang.startsWith('en') && v.localService);
  if (!voices.length) return;
  u.voice = voices[0];
  u.rate = 1.15;
  speechSynthesis.speak(u);
}
/** Seconds the sound takes to leave the speaker, as reported by the browser. */
export const soundDelay = () => (ctx?.baseLatency || 0) + (ctx?.outputLatency || 0);
