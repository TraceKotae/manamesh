// app/hub/site/wall.js — the wall's part of every page (ADR-0058 mold: vanilla, no framework).
//
// Every page in site/ loads this before its own script, and only this file knows it is on the
// wall. Before 2026-11-13 the home page alone asked the wall's box for its screen, and agenda.js,
// board.js and cams.js each carried a copy of the rest — so the wall on any other page read as a
// page that had stopped: wallbee's `hosts_wallbee` red after 90 s, a page to Daniel's phone, and no
// button to darken the wall there ([[wall-page-silent-off-home]]). One file, loaded by all, is the
// fix for the class: check.py's static pass (the gate's checks.hub-rail-in-step) reds a page that
// does not load it first, and a reload list that does not name it.
//
// What it does, top to bottom:
//   the marker        `?wall=1` in the kiosk's URL (architecture/wallbee modules/kiosk.nix),
//                     kept in sessionStorage for the tab's life, so it survives the rail's links
//   the screen        every 3 s the page asks the wall's own box whether its screen is on; that
//                     asking is how the box hears that the page is alive (below)
//   the button        «screen off» at the rail's foot, and the black cover that takes the waking
//                     touch — built here, on the wall alone, on every page
//   the estate's off  «estate off» above it: a second tap and thirty seconds any touch cancels,
//                     then the wall's own box is asked to start the estate's shutdown
//   the gate          `hubWall.mayAsk()`: whether the page may ask the estate right now
//   the return home   on any page but home, an hour without a touch takes the wall home
//   the cursor        hidden until a real mouse moves
//
// The pages are classic scripts sharing ONE global scope, so this file adds one name, `hubWall`,
// and keeps everything else inside: a second top-level `const $` would stop the page's own script
// before its first line.
"use strict";

const hubWall = (() => {
  // ---------------------------------------------------------------- the marker
  //
  // A desktop viewer never sets it and is never affected: no request to its own loopback, no
  // button, no return home. The kiosk starts on `/?wall=1`; a page that is handed the marker in
  // its own URL keeps it too.
  if (new URLSearchParams(location.search).get("wall") === "1") {
    try { sessionStorage.setItem("wall", "1"); } catch { /* private mode: just skip */ }
  }
  let wall = false;
  try { wall = sessionStorage.getItem("wall") === "1"; } catch { wall = false; }

  // ---------------------------------------------------------------- the screen
  //
  // The wall's box runs through the night, so the wall goes dark by the button and wakes at a
  // touch (ADR-0062's amendment of 2026-11-11). The switch is a small program on the wall's own
  // box — kiosk-screen, on its loopback, which the page's Content-Security-Policy admits by its
  // port (app/hub/container.nix) and which answers this page's origin alone (architecture/wallbee,
  // README «The wall»). Only the wall asks it: off the wall nothing below sends a request.
  //
  // ⭐⭐ THE ASKING IS THE PAGE'S HEARTBEAT. kiosk-screen keeps when a page last asked, and
  // wallbee's health publisher reds `hosts_wallbee` when a lit screen has not been asked for
  // 90 s (architecture/wallbee modules/health-publisher.nix, pageSilentS) — that is how a dead
  // browser on the wall is heard. So every page the wall can show must ask, and does, because
  // every page loads this file.
  //
  // ⭐ THE SCREEN'S POWER IS THE BOX'S TO SAY, never this page's to remember — the box wakes its
  // screen by itself at any input, whatever the page believes. `power` is its last answer:
  //   "on"   the button is offered.
  //   "off"  DARK: the cover is drawn and the page stops asking the estate (`mayAsk`) — a
  //          powered-down output does not set `document.hidden`, so nothing else would tell
  //          it. It goes on asking the box, which costs the estate nothing.
  //   null   no answer, an error, or a power the box could not read: the wall as it was before
  //          it had a button — lit as far as the page knows, asking, no button.
  //
  // `answered` holds the estate's polls back until the box has answered once, or failed to: a
  // page that loads while the wall is dark — a new build, the hour's return home, a browser that
  // started again — learns that before its first poll, not after it. Off the wall it is true from
  // the start.
  const SCREEN = "http://127.0.0.1:8734/v1/screen";
  const SCREEN_EVERY_MS = 3_000;
  let power = null;
  let answered = !wall;
  let button = null;
  let cover = null;
  const watchers = [];
  // The estate's off button (its section, below) hides and closes with the screen.
  let offButton = null;
  let offSheet = null;
  let offThere = false;
  let offState = "closed";        // closed | ask | count | sending | said
  let offTimer = null;

  // A page's own reaction to the wall, run when `mayAsk` may have turned: the box's first answer,
  // the screen going dark, the screen waking. One that throws does not stop the others.
  function tell() {
    for (const fn of watchers) {
      try { fn(); } catch (err) { console.error("hubWall:", err); }
    }
  }

  function setPower(p) {
    const wasDark = power === "off";
    power = p === "on" || p === "off" ? p : null;
    button?.classList.toggle("hidden", power !== "on");
    cover?.classList.toggle("hidden", power !== "off");
    // A dark wall's touches land on the cover, so a count under it could not be cancelled.
    if (power === "off" && (offState === "ask" || offState === "count")) closeOff();
    showOffButton();
    // Waking must not show a minute of stale panel while an interval runs down, and going dark
    // must let a camera go at once.
    if (wasDark !== (power === "off")) tell();
  }

  // One question or one switch, and the box's answer applied — its power as it read it back,
  // after a switch that failed too. No answer within the bound is no answer.
  async function askScreen(path = "", method = "GET") {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 2_500);
    try {
      const r = await fetch(SCREEN + path, { method, cache: "no-store", signal: ctl.signal });
      setPower((await r.json()).power);
    } catch {
      setPower(null);
    } finally {
      clearTimeout(timer);
      if (!answered) { answered = true; tell(); }
    }
  }

  // ---------------------------------------------------------------- the button and the cover
  //
  // Not in the rail: the rail is the same on every page and check.py compares the copies. Both
  // are built here on the wall alone and start hidden; the box's first answer shows the one that
  // fits. Their look is app.css's (`.wallscreen`, `.dark`): fixed to the viewport, so one place on
  // every page. The cover takes the touch that wakes the wall, so that touch presses nothing under
  // it, and asks for the screen in the same moment — the box's own wake (kiosk-screen-wake) needs
  // a quiet second before it, this does not.
  if (wall) {
    button = document.createElement("button");
    button.type = "button";
    button.className = "wallscreen hidden";
    button.id = "screen-off";
    button.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">'
      + '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/></svg><span>screen off</span>';
    cover = document.createElement("div");
    cover.className = "dark hidden";
    cover.id = "dark";
    const rail = document.querySelector("nav.rail");
    if (rail) rail.after(button, cover);
    else document.body.prepend(button, cover);
    button.addEventListener("click", () => askScreen("/off", "POST"));
    cover.addEventListener("pointerdown", () => askScreen("/on", "POST"));
    askScreen();
    setInterval(() => askScreen(), SCREEN_EVERY_MS);
  }

  // ---------------------------------------------------------------- the estate's off button
  //
  // The whole estate is shut down from the wall (ADR-0026's amendments of 2026-11-14,
  // [[fleet-off-button]]): forgebee runs the ordered shutdown, and the wall's own box starts it
  // — estate-off-button, a small program on its loopback beside kiosk-screen, which the page's
  // Content-Security-Policy admits by its port (app/hub/container.nix; architecture/wallbee,
  // README «The estate's off button»). This is its button, on the wall alone: off the wall
  // nothing below is built and nothing sends a request.
  //
  // ⭐ THREE THINGS STAND BETWEEN A TOUCH AND THE ESTATE GOING DARK (Daniel, 2026-11-14): the
  // button, a second tap on the question it opens, and thirty seconds that ANY touch cancels.
  // Only when the count runs out does the page ask the box, once. Every other way out starts
  // nothing: a question nobody answers closes by itself, a touch during the count closes it,
  // and a page that reloads has forgotten it.
  //
  // The box says whether it can be asked: the button is offered while estate-off-button
  // answers and the wall is not dark, and is gone while a question is open. What the box
  // answers to the start is shown in its own words, set as text, never as markup.
  const OFF = "http://127.0.0.1:8735/v1/off";
  const OFF_EVERY_MS = 60_000;    // is the program there
  const OFF_ASK_MS = 30_000;      // an unanswered question closes
  const OFF_COUNT_S = 30;         // the count any touch cancels
  const OFF_ANSWER_MS = 120_000;  // the start: one login to forgebee, then Gatus's stop

  function showOffButton() {
    offButton?.classList.toggle("hidden", !(offThere && power !== "off" && offState === "closed"));
  }

  // Is the program there? Its answer is its last attempt; that it answered is what is read.
  async function askOff() {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 2_500);
    try {
      const r = await fetch(OFF, { cache: "no-store", signal: ctl.signal });
      offThere = r.ok && typeof (await r.json()).state === "string";
    } catch {
      offThere = false;
    } finally {
      clearTimeout(timer);
      showOffButton();
    }
  }

  // The sheet in one of its states. `words` is {title, text, count, go, cancel}: what is not
  // given is hidden. Timers never outlive the state that set them.
  function setOff(state, words = {}) {
    clearTimeout(offTimer);
    clearInterval(offTimer);
    offTimer = null;
    offState = state;
    if (!offSheet) return;
    offSheet.classList.toggle("hidden", state === "closed");
    offSheet.dataset.state = state;
    for (const [key, id] of [["title", "off-title"], ["text", "off-text"], ["count", "off-count"],
                             ["go", "off-go"], ["cancel", "off-cancel"]]) {
      const el = offSheet.querySelector("#" + id);
      el.textContent = words[key] ?? "";
      el.classList.toggle("hidden", words[key] == null);
    }
    showOffButton();
  }

  function closeOff() { setOff("closed"); }

  function questionOff() {
    setOff("ask", {
      title: "Shut the whole estate down?",
      text: "Every box is powered off in order: msa2 first, this wall with the rest, forgebee "
        + "last. Nothing starts again by itself — each box is switched on by hand.",
      go: "shut everything down",
      cancel: "cancel",
    });
    offTimer = setTimeout(closeOff, OFF_ASK_MS);
  }

  function countOff() {
    let left = OFF_COUNT_S;
    const words = () => ({
      title: "The estate shuts down in",
      count: String(left),
      text: "Touch anywhere to cancel.",
    });
    setOff("count", words());
    offTimer = setInterval(() => {
      left -= 1;
      if (left > 0) {
        offSheet.querySelector("#off-count").textContent = String(left);
      } else {
        sendOff();
      }
    }, 1_000);
  }

  // The one request that starts the shutdown. No answer within the bound is said as that: the
  // start may or may not have reached forgebee, and the page does not guess which.
  async function sendOff() {
    setOff("sending", { title: "Asking forgebee…", text: "The wall's box is starting the estate's shutdown." });
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), OFF_ANSWER_MS);
    const byHand = "sudo systemctl start estate-off, on forgebee.";
    let words = { title: "The wall's box did not answer", cancel: "close",
                  text: `Whether the shutdown started is not known here. If the estate stays up: ${byHand}` };
    try {
      const r = await fetch(OFF, { method: "POST", cache: "no-store", signal: ctl.signal });
      const j = await r.json();
      const said = typeof j.said === "string" && j.said ? j.said
        : r.status === 409 ? "An earlier press is still being answered"
        : `The wall's box refused the request (${r.status})`;
      words = r.ok && j.state === "started"
        ? { title: "The estate is shutting down", cancel: "close",
            text: `${said}. This wall goes dark with the rest.` }
        : { title: "Nothing was started", cancel: "close", text: `${said}. By hand: ${byHand}` };
    } catch {
      /* no answer, or one that was not the box's: the words above stand */
    } finally {
      clearTimeout(timer);
    }
    setOff("said", words);
  }

  if (wall) {
    offButton = document.createElement("button");
    offButton.type = "button";
    offButton.className = "wallscreen walloff hidden";
    offButton.id = "estate-off";
    offButton.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">'
      + '<path d="M12 3v9"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/></svg><span>estate off</span>';
    offSheet = document.createElement("div");
    offSheet.className = "offsheet hidden";
    offSheet.id = "off-sheet";
    offSheet.setAttribute("role", "dialog");
    offSheet.setAttribute("aria-modal", "true");
    offSheet.setAttribute("aria-labelledby", "off-title");
    offSheet.innerHTML = '<div class="offcard"><h2 id="off-title"></h2>'
      + '<div class="offcount hidden" id="off-count"></div><p id="off-text"></p>'
      + '<div class="offrow"><button type="button" class="hidden" id="off-cancel"></button>'
      + '<button type="button" class="hidden" id="off-go"></button></div></div>';
    button.after(offButton, offSheet);
    offButton.addEventListener("click", questionOff);
    offSheet.querySelector("#off-go").addEventListener("click", () => {
      if (offState === "ask") countOff();
    });
    offSheet.querySelector("#off-cancel").addEventListener("click", () => {
      if (offState === "ask" || offState === "said") closeOff();
    });
    // ANY touch cancels the count. The tap that started it has already gone down by then — the
    // count begins at its click — so this hears only a later one.
    offSheet.addEventListener("pointerdown", (e) => {
      if (offState === "count") closeOff();
      else if (offState === "ask" && e.target === offSheet) closeOff();  // beside the question
    });
    askOff();
    setInterval(askOff, OFF_EVERY_MS);
  }

  // ---------------------------------------------------------------- the return home
  //
  // The kiosk's resting page is the home screen (Daniel: the estate dashboard is what the wall is
  // FOR). Any other page is something someone walked up and opened, so after an hour without a
  // touch the wall goes home by itself rather than sitting on a stale page all evening — on the
  // cams page, rather than streaming a camera nobody watches. Home itself has no timer: it IS the
  // resting page. On the wall alone: a desktop tab that yanks itself home after an hour is
  // obnoxious. A touch inside a framed page (games, status) is the frame's, not this page's, so
  // there the hour counts from the last touch on the hub's own chrome.
  const IDLE_HOME_MS = 60 * 60 * 1000;
  const atHome = location.pathname === "/" || location.pathname.endsWith("/index.html");
  if (wall && !atHome) {
    let idleTimer = null;
    const resetIdle = () => {
      clearTimeout(idleTimer);
      idleTimer = setTimeout(() => { location.href = "/?wall=1"; }, IDLE_HOME_MS);
    };
    for (const ev of ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"]) {
      addEventListener(ev, resetIdle, { passive: true });
    }
    resetIdle();
  }

  // ---------------------------------------------------------------- the cursor
  //
  // A kiosk has no mouse, and a pointer parked on the page would sit there until a touch. Hide it
  // until a real mouse moves; `pointerType` is the whole trick — touch must NOT reveal it, or the
  // first tap would bring it back for good. (wallbee also draws no pointer at all: its session's
  // pointer theme is one transparent pixel, architecture/wallbee modules/kiosk/scripts.nix.)
  document.documentElement.classList.add("nocursor");
  addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse") document.documentElement.classList.remove("nocursor");
  }, { passive: true });

  return {
    // Is this browser the wall?
    isWall: () => wall,
    // ⭐ May the page ask the estate now? Its polls are not just reads — they are the DEMAND
    // SIGNAL that keeps msa2's collectors running (app/hub/README.md, §demand) — so not while
    // the tab is hidden, not before the wall's box has answered once, and not while the wall's
    // screen is dark. Every page's polls, and the cams page's streams, ask this one question.
    mayAsk: () => !document.hidden && answered && power !== "off",
    // Run `fn` whenever `mayAsk` may have turned because of the wall. The page's own
    // visibilitychange listener covers `document.hidden`.
    onChange: (fn) => { watchers.push(fn); },
  };
})();
