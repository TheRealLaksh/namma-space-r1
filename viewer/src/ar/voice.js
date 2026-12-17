// Spoken directions with an on-screen caption of every line, so the guidance also works with the sound off. Uses the
// phone's own speech voice (no download, no account). Lines queue up; the caption follows the line being spoken.

/**
 * @param {object} o
 * @param {(text: string|null) => void} o.caption shows a line, or hides the caption with null
 * @param {() => number} [o.now] milliseconds clock
 */
export function createVoice({ caption, now = () => performance.now() }) {
  const synth = typeof speechSynthesis !== "undefined" ? speechSynthesis : null;
  let on = true, queue = [], current = null, until = 0, voice = null;
  const pickVoice = () => {
    const all = synth?.getVoices?.() ?? [];
    voice = all.find((v) => /en[-_](IN|GB)/i.test(v.lang) && /natural|enhanced|premium|siri/i.test(v.name))
      ?? all.find((v) => /en[-_]IN/i.test(v.lang)) ?? all.find((v) => /^en/i.test(v.lang)) ?? null;
  };
  pickVoice();
  synth?.addEventListener?.("voiceschanged", pickVoice);
  const hold = (text) => Math.max(2100, 340 * text.split(/\s+/).length); // as long as the line takes to say, then a beat
  const STALE = 2500; // a line that waited longer than this is out of date (the walker has moved on): dropped

  function start(text) {
    current = text; until = now() + hold(text);
    caption(text);
    if (!on || !synth) return;
    try {
      const u = new SpeechSynthesisUtterance(text);
      if (voice) u.voice = voice;
      u.rate = 1.02; u.pitch = 1;
      synth.speak(u);
    } catch { /* a phone without a voice still shows the caption */ }
  }
  function next() {
    if (current) return;
    while (queue.length && now() - queue[0].at > STALE) queue.shift();
    if (queue.length) start(queue.shift().text);
  }
  return {
    get on() { return on; },
    /** Turn speaking on or off; captions stay. */
    set(value) { on = value; if (!on) try { synth?.cancel(); } catch { /* nothing to stop */ } },
    /** iPhones speak only after a tap: call this from the tap that starts the guide. */
    unlock() { try { if (synth && on) { const u = new SpeechSynthesisUtterance(" "); u.volume = 0; synth.speak(u); } } catch { /* fine */ } },
    say(lines) { for (const l of lines) if (l && l !== current && !queue.some((q) => q.text === l)) queue.push({ text: l, at: now() }); next(); },
    /** Call every frame: moves to the next line, or hides the caption when nothing is left. */
    update() {
      if (!current || now() < until) return;
      current = null;
      next();
      if (!current) caption(null);
    },
    stop() { queue = []; current = null; caption(null); try { synth?.cancel(); } catch { /* nothing */ } },
  };
}

/** Speech-to-text for "say where to go", where the browser has it (Safari and Chrome do). Resolves to what was heard. */
export function listenOnce({ lang = "en-IN" } = {}) {
  const Rec = globalThis.SpeechRecognition ?? globalThis.webkitSpeechRecognition;
  if (!Rec) return null;
  return new Promise((resolve, reject) => {
    const rec = new Rec();
    rec.lang = lang; rec.interimResults = false; rec.maxAlternatives = 3;
    rec.onresult = (e) => resolve([...e.results[0]].map((a) => a.transcript));
    rec.onerror = (e) => reject(new Error(e.error === "not-allowed" ? "Microphone access was refused." : "Did not catch that. Try again."));
    rec.onend = () => resolve([]);
    rec.start();
  });
}
