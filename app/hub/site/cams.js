// app/hub/site/cams.js — the printers' cameras, live ([[printer-camera-hub-stream]], ADR-0093's
// amendment #8), on the hub's cams page ([[printer-camera-live-view]]). Every camera bambu-cams lists
// has a button in the top bar, and each one that is on plays on a canvas of its own, one under another.
//
// ⭐ THE BROWSER DECODES (Daniel, 2026-10-24: "we can go with A"). probepi hands msa2 each camera as
// the printer sends it and bambu-cams hands every page the same records (hosts/msa2/bambu-cams/
// bambu_cams.py): the H2D's H.264 access units with their RTP clock, the A1's JPEGs, and a line of
// words whenever no picture comes. The H.264 goes to WebCodecs and each picture onto the canvas at the
// camera's own clock; nothing on the estate decodes or re-encodes it, and the page needs no media-src
// — fetch and a canvas are all it uses.
//
// ⭐ HALF A SECOND BEHIND THE CAMERA, AND NEVER MORE. A picture is drawn DELAY_MS after the freshest
// arrival its clock implies — the buffer Daniel watched in session #6 ("thats actually more fluent than
// the stream in bambulab itself"), which rides out the gaps of up to 400 ms measured from msa2. The
// freshest arrival is the smallest (arrival − camera time) seen, re-learnt every WINDOW_MS so a camera
// clock that runs slow against this one cannot drift the pictures late. A picture that comes too late
// is passed over, never waited for, so a stall freezes the picture and then it is live again; a page
// that joins gets a key frame and the units since in one burst, and only the newest of them is shown.
//
// A hidden page lets go — the hub's rule (README §demand) — and bambu-cams hangs up on probepi ten
// seconds after its last viewer, so a camera nobody looks at is not open.
"use strict";

// What a record starts with (bambu_cams.RECORD): its kind, its length, the camera's clock — bambu-cams'
// suite holds this and the three kinds below equal.
const HEAD = 9;
const DELAY_MS = 500;
// RTP's clock for video.
const TICKS_PER_MS = 90;
const WINDOW_MS = 10000;
// A jump of the camera's clock past this is a new session, or a lost stretch: the timing starts afresh.
const JUMP_MS = 5000;
// Units waiting in the decoder past this: the machine cannot keep up, so the rest wait for a key frame.
const DECODE_MAX = 30;
// Decoded pictures held past this are dropped from the front: nothing is hoarded.
const HELD_MAX = 90;
const RETRY_MS = [2000, 4000, 8000, 15000, 30000];

const sleep = (ms, signal) => new Promise(resolve => {
  const t = setTimeout(resolve, ms);
  if (signal) signal.addEventListener("abort", () => { clearTimeout(t); resolve(); }, { once: true });
});

const hex = b => b.toString(16).padStart(2, "0");

// An access unit's NAL units, Annex-B: whether it holds an IDR slice (type 5), and its SPS (type 7),
// which carries the codec string's three bytes. probepi sends every key frame with its SPS and PPS.
function nals(unit) {
  let key = false, sps = null;
  const starts = [];
  for (let i = 0; i + 3 < unit.length; i++) {
    if (unit[i] === 0 && unit[i + 1] === 0 && unit[i + 2] === 1) { starts.push(i + 3); i += 2; }
  }
  starts.forEach((s, n) => {
    const type = unit[s] & 0x1f;
    if (type === 5) key = true;
    if (type === 7) {
      let end = n + 1 < starts.length ? starts[n + 1] - 3 : unit.length;
      while (end > s && unit[end - 1] === 0) end--;   // the 4-byte start code's leading zero
      sps = unit.subarray(s, end);
    }
  });
  return { key, sps };
}

const same = (a, b) => a && b && a.length === b.length && a.every((x, i) => x === b[i]);

function join(a, b) {
  if (!a.length) return b;
  const out = new Uint8Array(a.length + b.length);
  out.set(a);
  out.set(b, a.length);
  return out;
}

class Cam {
  constructor(cam, root) {
    this.cam = cam;
    this.fig = document.createElement("figure");
    this.fig.className = "cam";
    this.fig.dataset.cam = cam.name;
    this.canvas = document.createElement("canvas");
    this.canvas.className = "camview";
    this.ctx = this.canvas.getContext("2d");
    const cap = document.createElement("figcaption");
    this.nameEl = document.createElement("span");
    this.nameEl.className = "camname";
    this.nameEl.textContent = cam.label || cam.name;
    this.stateEl = document.createElement("span");
    this.stateEl.className = "camstate";
    this.rateEl = document.createElement("span");
    this.rateEl.className = "camrate";
    cap.append(this.nameEl, this.stateEl, this.rateEl);
    this.fig.append(this.canvas, cap);
    root.append(this.fig);
    this.counts = { drawn: 0, decoded: 0, late: 0, skipped: 0, pictures: 0 };
    this.jpegs = 0;
    this.jpegAt = [];
    this.frames = [];
    this.paint = this.paint.bind(this);
    this.running = false;
    setInterval(() => this.tally(), 1000);
  }

  say(text) {
    this.stateEl.textContent = text;
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.ctl = new AbortController();
    this.loop(this.ctl.signal);
    requestAnimationFrame(this.paint);
  }

  stop() {
    if (!this.running) return;
    this.running = false;
    this.ctl.abort();
    this.reset();
    this.say("paused while the page is hidden");
  }

  reset() {
    this.fig.classList.remove("live");
    if (this.decoder && this.decoder.state !== "closed") this.decoder.close();
    this.decoder = null;
    this.sps = null;
    this.drop();
    this.waitKey = true;
    this.last = null;
    this.ext = 0;
    this.fresh = true;
  }

  drop() {
    this.frames.forEach(f => f.close());
    this.frames = [];
  }

  async loop(signal) {
    let tries = 0;
    while (!signal.aborted) {
      this.reset();
      this.got = 0;
      let why;
      try {
        this.say("connecting");
        const res = await fetch(`/api/cams/${encodeURIComponent(this.cam.name)}`, { signal, cache: "no-store" });
        if (!res.ok) throw new Error((await res.text()).trim() || `the hub answered ${res.status}`);
        await this.read(res.body.getReader());
        why = "the camera's line ended";
      } catch (e) {
        if (signal.aborted) return;
        why = e.message || String(e);
      }
      if (this.got) tries = 0;
      const wait = RETRY_MS[Math.min(tries++, RETRY_MS.length - 1)];
      this.reset();
      this.say(`${why} — again in ${wait / 1000} s`);
      await sleep(wait, signal);
    }
  }

  async read(reader) {
    let buf = new Uint8Array(0);
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      buf = join(buf, value);
      let off = 0;
      while (buf.length - off >= HEAD) {
        const v = new DataView(buf.buffer, buf.byteOffset + off, HEAD);
        const len = v.getUint32(1);
        if (buf.length - off - HEAD < len) break;
        this.record(String.fromCharCode(v.getUint8(0)), v.getUint32(5), buf.subarray(off + HEAD, off + HEAD + len));
        off += HEAD + len;
      }
      if (off) buf = buf.slice(off);
    }
  }

  record(kind, clock, data) {
    switch (kind) {
      case "H": this.unit(clock, data); break;
      case "J": this.jpeg(data); break;
      case "S":
        // Words instead of a picture: the picture holds where it is, and the session after them is
        // timed afresh.
        this.drop();
        this.fresh = true;
        this.fig.classList.remove("live");
        this.say(new TextDecoder().decode(data));
        break;
    }
  }

  unit(clock, data) {
    if (typeof VideoDecoder === "undefined") {
      this.say("this browser cannot decode the camera's video (no WebCodecs)");
      return;
    }
    const nal = nals(data);
    if (nal.key) {
      if (nal.sps && (!this.decoder || !same(nal.sps, this.sps))) this.configure(nal.sps);
      if (this.decoder) this.waitKey = false;
    }
    if (this.waitKey || !this.decoder || this.decoder.state !== "configured") {
      this.counts.skipped++;
      return;
    }
    if (!nal.key && this.decoder.decodeQueueSize > DECODE_MAX) {
      this.waitKey = true;
      this.counts.skipped++;
      return;
    }
    const ms = this.time(clock);
    this.decoder.decode(new EncodedVideoChunk({ type: nal.key ? "key" : "delta", timestamp: Math.round(ms * 1000), data }));
    this.got++;
  }

  configure(sps) {
    if (this.decoder && this.decoder.state !== "closed") this.decoder.close();
    const codec = `avc1.${hex(sps[1])}${hex(sps[2])}${hex(sps[3])}`;
    const decoder = new VideoDecoder({
      // In decode order, which is the order to show them in: the camera sends no B-frames.
      output: frame => {
        if (decoder !== this.decoder) { frame.close(); return; }
        this.frames.push(frame);
        this.counts.decoded++;
      },
      error: e => {
        if (decoder !== this.decoder) return;
        this.decoder = null;
        this.sps = null;
        this.waitKey = true;
        this.say(`the decoder failed (${e.message}) — waiting for a key frame`);
      },
    });
    // No description: the units come in Annex-B, their SPS and PPS inline.
    decoder.configure({ codec, optimizeForLatency: true });
    this.decoder = decoder;
    this.sps = sps.slice();
  }

  // The camera's clock, unwrapped and in ms, and the base that times its pictures. The RTP clock
  // wraps every 13 h, so a step is read as a signed 32-bit difference.
  time(ticks) {
    const now = performance.now();
    if (this.last !== null && !this.fresh) {
      const d = (ticks - this.last) | 0;
      if (Math.abs(d) <= JUMP_MS * TICKS_PER_MS) this.ext += d;
      else this.fresh = true;
    }
    if (this.fresh) {
      // A new session or a jump: keep the timeline moving on by a frame, and learn the base afresh.
      this.ext += this.last === null ? 0 : 3000;
      this.base = null;
      this.windowLow = null;
      this.windowAt = now;
      this.fresh = false;
    }
    this.last = ticks;
    const ms = this.ext / TICKS_PER_MS;
    const lag = now - ms;
    if (this.base === null || lag < this.base) this.base = lag;
    if (this.windowLow === null || lag < this.windowLow) this.windowLow = lag;
    if (now - this.windowAt > WINDOW_MS) {
      this.base = this.windowLow;
      this.windowLow = null;
      this.windowAt = now;
    }
    return ms;
  }

  paint() {
    if (!this.running) return;
    if (this.frames.length && this.base !== null) {
      const now = performance.now();
      let pick = -1;
      for (let i = 0; i < this.frames.length; i++) {
        if (this.frames[i].timestamp / 1000 + this.base + DELAY_MS <= now) pick = i;
        else break;
      }
      if (pick >= 0) {
        for (let i = 0; i < pick; i++) { this.frames[i].close(); this.counts.late++; }
        const f = this.frames[pick];
        this.draw(f, f.displayWidth, f.displayHeight);
        f.close();
        this.frames.splice(0, pick + 1);
        this.counts.drawn++;
      }
    }
    while (this.frames.length > HELD_MAX) { this.frames.shift().close(); this.counts.late++; }
    requestAnimationFrame(this.paint);
  }

  async jpeg(data) {
    const n = ++this.jpegs;
    let bitmap;
    try {
      bitmap = await createImageBitmap(new Blob([data], { type: "image/jpeg" }));
    } catch (e) {
      this.counts.skipped++;
      return;
    }
    // A newer picture came while this one decoded, or the page let go.
    if (n !== this.jpegs || !this.running) { bitmap.close(); return; }
    this.draw(bitmap, bitmap.width, bitmap.height);
    bitmap.close();
    this.got++;
    this.counts.pictures++;
    this.counts.drawn++;
    this.jpegAt = this.jpegAt.concat(performance.now()).slice(-6);
  }

  draw(img, w, h) {
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
      // The picture's own proportion, which app.css sizes the canvas by: as large as fits.
      this.canvas.style.setProperty("--ar", (w / h).toFixed(4));
    }
    this.ctx.drawImage(img, 0, 0, w, h);
    if (!this.fig.classList.contains("live")) {
      this.fig.classList.add("live");
      this.say("live");
    }
  }

  // Once a second: the rate on the caption, and the counts on the figure for a check to read.
  tally() {
    const c = this.counts;
    const drawn = c.drawn - (this.lastDrawn || 0);
    this.lastDrawn = c.drawn;
    const t = this.jpegAt;
    if (!this.fig.classList.contains("live")) this.rateEl.textContent = "";
    else if (this.cam.kind === "jpeg") {
      this.rateEl.textContent = t.length > 1 ? `a picture every ${((t[t.length - 1] - t[0]) / (t.length - 1) / 1000).toFixed(1)} s` : "";
    } else this.rateEl.textContent = `${drawn} fps`;
    Object.entries(c).forEach(([k, v]) => { this.fig.dataset[k] = v; });
  }
}

// ---------------------------------------------------------------- which cameras are on
//
// ⭐ ONLY ON DEMAND (Daniel, 2026-10-23: "only on demand (e.g when clicking the screenshot"). A camera
// streams only while its button is on and the page is shown. This browser remembers which were left
// on, and every camera is off when it remembers none; a print's still on the home page opens the page
// with its camera on (`?cam=<name>`, several allowed) and the others as remembered (Daniel, 2026-10-24:
// "2. ok"). The wall's browser keeps its profile in RAM (architecture/wallpi modules/kiosk.nix), so the
// wall forgets at every boot.
//
// ⭐ THE MOVING PICTURE ON TOP (Daniel, after session #9's page: "reverse the sorting with the h2 on top
// (because its better quality)", and "1. agree" to the rule): video above pictures, otherwise by name —
// a camera that joins later falls into place, and no list of cameras is kept anywhere.
const VIDEO = new Set(["h264"]);
const KEY = "cams.on";
// A camera's name as bambu-cams passes it on (bambu_cams.NAME).
const NAME = /^[a-z0-9]{1,16}$/;
const params = new URLSearchParams(location.search);

const video = c => (VIDEO.has(c.kind) ? 0 : 1);
const order = (a, b) => video(a) - video(b) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);

function remembered() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter(n => typeof n === "string" && NAME.test(n)) : [];
  } catch {
    return [];
  }
}

function remember(on) {
  try { localStorage.setItem(KEY, JSON.stringify([...on])); } catch { /* private mode: this visit only */ }
}

async function boot() {
  const root = document.getElementById("cams");
  const bar = document.getElementById("cams-bar");
  const note = document.getElementById("cams-note");
  let cameras;
  for (let tries = 0; ; tries++) {
    try {
      const res = await fetch("/api/cams", { cache: "no-store" });
      if (!res.ok) throw new Error((await res.text()).trim() || `the hub answered ${res.status}`);
      cameras = (await res.json()).cameras;
      break;
    } catch (e) {
      const wait = RETRY_MS[Math.min(tries, RETRY_MS.length - 1)];
      note.textContent = `${e.message || e} — again in ${wait / 1000} s`;
      await sleep(wait);
    }
  }
  cameras = cameras.slice().sort(order);
  const known = new Set(cameras.map(c => c.name));
  const on = new Set(remembered().filter(n => known.has(n)));
  params.getAll("cam").filter(n => known.has(n)).forEach(n => on.add(n));
  remember(on);
  // The way in from a still has done its work: a reload shows what the bar says, not the link.
  if (params.has("cam")) history.replaceState(null, "", location.pathname);
  const cams = cameras.map(c => {
    const cam = new Cam(c, root);
    cam.button = document.createElement("button");
    cam.button.type = "button";
    cam.button.className = "viewchip";
    cam.button.dataset.cam = c.name;
    cam.button.textContent = c.label || c.name;
    bar.append(cam.button);
    return cam;
  });
  // What the bar says is what plays: a camera that is off is never asked for, and a hidden page lets
  // every camera go — the hub's rule (README §demand).
  const follow = () => {
    for (const cam of cams) {
      const lit = on.has(cam.cam.name);
      cam.button.classList.toggle("current", lit);
      cam.button.setAttribute("aria-pressed", String(lit));
      cam.fig.hidden = !lit;
      if (lit && !document.hidden) cam.start();
      else cam.stop();
    }
    note.textContent = !cams.length ? "no cameras" : on.size ? "" : "every camera is off — turn one on above";
    note.hidden = !note.textContent;
  };
  bar.addEventListener("click", e => {
    const b = e.target.closest("button[data-cam]");
    if (!b) return;
    if (on.has(b.dataset.cam)) on.delete(b.dataset.cam);
    else on.add(b.dataset.cam);
    remember(on);
    follow();
  });
  document.addEventListener("visibilitychange", follow);
  follow();
}

// ---------------------------------------------------------------- the wall comes home
//
// The kiosk's resting page is the home screen, as for the agenda and the board, and here an idle page
// costs more than a stale view: a camera left on would stream all evening — the H2D decoded on the
// wall's Pi, its print's still waiting, a seat watching it nudged at every hand-over. So an hour without
// a touch takes the wall home, which lets the cameras go. Gated on the wall alone: wallpi's kiosk URL
// carries `?wall=1`, stashed in sessionStorage so it survives navigation between hub pages.
const IDLE_HOME_MS = 60 * 60 * 1000;
if (params.get("wall") === "1") {
  try { sessionStorage.setItem("wall", "1"); } catch { /* private mode: just skip */ }
}
let isWall = false;
try { isWall = sessionStorage.getItem("wall") === "1"; } catch { isWall = false; }

if (isWall) {
  let idleTimer = null;
  const goHome = () => { location.href = "/?wall=1"; };
  const resetIdle = () => {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(goHome, IDLE_HOME_MS);
  };
  for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) {
    addEventListener(ev, resetIdle, { passive: true });
  }
  resetIdle();
}

// ---------------------------------------------------------------- the parked cursor
// Same trick as app.js: labwc parks a pointer at session start and nothing moves it. `pointerType`
// is the whole thing — touch must NOT reveal it, or the first tap would bring it back for good.
document.documentElement.classList.add("nocursor");
addEventListener("pointermove", e => {
  if (e.pointerType === "mouse") document.documentElement.classList.remove("nocursor");
}, { passive: true });

boot();
