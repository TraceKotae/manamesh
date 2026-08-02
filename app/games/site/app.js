// app/games — the dashboard's whole runtime (ADR-0058 mold: vanilla, no framework, no
// build step). One poller patches the DOM in place: GET /api/servers every 6 s.
//
// Data contract — games-control (hosts/msa2/games-control/games_control.py) through the
// same-origin nginx proxy, which injects the bearer token server-side:
//   GET  /api/servers               -> [{name, status: running|starting|stopping|stopped,
//                                        players "0"|"?", players_count (-1 = probe down),
//                                        player_names[], uptime_minutes, last_played_at,
//                                        resources: null | {cpu_cores, cpu_capacity_cores,
//                                          cpu_pct, cpu_capped, mem_bytes, mem_limit_bytes,
//                                          mem_pct, mem_capped, age_s}}]
//   POST /api/servers/<name>/<verb> -> 202 {ok} | 409 {error} (one Foundry license)
//                                      | 429 {error "retry in ~Ns"} (per-server cooldown)
// The daemon is the authority (allowlist, exclusivity, cooldown); everything here is UX:
// live polling, optimistic starting/stopping flips, a local cooldown mirror so clicks that
// would 429 are never sent, and a pre-block on the known license conflict.
//
// Rendering follows the house rules (app/hub/README.md §design): a ring is a fraction of
// capacity and A FULL RING IS ALWAYS BAD — so the only rings here are a pod's cpu and
// memory against its own cgroup ceiling. Player counts are numerals, because a busy server
// is not an alarm.
(() => {
  "use strict";

  const POLL_MS = 6000;       // fresh enough to watch a start; ~10 daemon hits/min per tab
  const COOLDOWN_MS = 60_000; // mirror of the daemon's per-server action cooldown
  const VERSION_MS = 300_000; // ETag check — a merged PR must reach the wall untouched
  const SAMPLE_STALE_S = 45;  // resources older than this stop driving the rings

  // Inline SVG glyphs (CSP `script-src 'self'` — no external assets anywhere, and the Plex
  // subsets carry no pictographs, so a font glyph would draw tofu on the wall).
  const ICONS = {
    gear: '<circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.98 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 8.98a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01A1.7 1.7 0 0 0 10 3.09V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.56 1.02H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1.03z"/>',
    cube: '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="M3.3 7l8.7 5 8.7-5"/><path d="M12 22V12"/>',
    d20: '<path d="M12 2l8.5 5v10L12 22l-8.5-5V7z"/><path d="M12 2v6.5M3.5 7L12 8.5 20.5 7M12 22l-5.5-9h11z"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  };

  // Per-server presentation. Everything else (status, players, uptime, resources, even
  // which servers exist) comes from the daemon — an unlisted server still renders as a
  // generic card, so adding a game to the nix allowlist stays the whole change.
  const META = {
    factorio: {
      title: "Factorio", tag: "Space Age", icon: "gear",
      connect: { value: "factorio.manamesh.org",
                 hint: "Direct connect from the game client (Space Age DLC required)" },
    },
    minecraft: {
      title: "Minecraft", tag: "NeoForge modpack", icon: "cube",
      connect: { value: "minecraft.manamesh.org",
                 hint: "Multiplayer → Direct connect (default port)" },
    },
    // BOTH worlds carry the same address, because they are the same address: ADR-0052
    // put them on one vhost with one mesh identity, and whichever world is running
    // answers there. `link: true` turns the row into a clickable link while it is up —
    // Foundry is a browser app, unlike the two game clients above.
    "foundryvtt-avernus": {
      title: "Foundry VTT", tag: "Avernus world", icon: "d20",
      exclusiveWith: "foundryvtt-pirates",
      connect: { value: "foundryvtt.manamesh.org", link: true,
                 hint: "One address for whichever world is running (ADR-0052 single vhost)" },
    },
    "foundryvtt-pirates": {
      title: "Foundry VTT", tag: "Pirates world", icon: "d20",
      exclusiveWith: "foundryvtt-avernus",
      connect: { value: "foundryvtt.manamesh.org", link: true,
                 hint: "One address for whichever world is running (ADR-0052 single vhost)" },
    },
  };
  const ORDER = ["factorio", "minecraft", "foundryvtt-avernus", "foundryvtt-pirates"];

  const $ = (id) => document.getElementById(id);
  const grid = $("grid");
  const dialsets = $("dialsets");
  const band = document.querySelector(".band");

  const rows = new Map();      // name -> latest daemon row
  const cards = new Map();     // name -> card element refs
  const sets = new Map();      // name -> band dialset refs (running servers only)
  const cooldowns = new Map(); // name -> epoch-ms until which actions are locked
  const inflight = new Set();  // names with a POST in the air
  let lastSync = 0;
  let failStreak = 0;
  let loaded = false;
  let pollTimer = 0;

  // ---- helpers -------------------------------------------------------------
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  const svg = (glyph) =>
    `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[glyph] || ICONS.cube}</svg>`;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

  function toast(msg, kind) {
    const t = el("div", "toast " + (kind || ""), msg);
    $("toasts").appendChild(t);
    setTimeout(() => t.remove(), 5500);
  }

  const prettyName = (n) => n.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  function label(name) {
    const meta = META[name];
    if (!meta) return prettyName(name);
    // The two Foundry worlds share a title, so on the band and in toasts they need the
    // world to tell them apart; elsewhere the title alone is what people call the game.
    return meta.exclusiveWith ? `${meta.title} · ${meta.tag}` : meta.title;
  }

  // Same idea, one level shorter: inside a sentence the full "Foundry VTT · Pirates world"
  // brings its own separator and collides with the sentence's own.
  function shortLabel(name) {
    const meta = META[name];
    if (!meta) return prettyName(name);
    return meta.exclusiveWith ? meta.tag : meta.title;
  }

  function humanUptime(min) {
    if (min < 1) return "under a minute";
    if (min < 60) return min + " min";
    return Math.floor(min / 60) + " h " + (min % 60) + " min";
  }

  // Relative on purpose, and only relative: an absolute time would need a timezone, and
  // the kiosk's browser runs UTC while the human standing in front of it is in Berlin.
  function ago(epochS) {
    const s = Math.max(0, Date.now() / 1000 - epochS);
    if (s < 90) return "just now";
    if (s < 5400) return Math.round(s / 60) + " min ago";
    if (s < 172800) return Math.round(s / 3600) + " h ago";
    if (s < 691200) return Math.round(s / 86400) + " days ago";
    return "over a week ago";
  }

  const gb = (b) => (b / 2 ** 30).toFixed(b >= 99.5 * 2 ** 30 ? 0 : 1);
  const fmtBytes = (b) => (b >= 2 ** 30 ? `${gb(b)} GB` : `${(b / 2 ** 20).toFixed(0)} MB`);
  const fmtCores = (c) => (c >= 10 ? c.toFixed(0) : c.toFixed(1));

  function copyText(value) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value)
        .then(() => toast(value + " copied to clipboard"), () => toast(value));
    } else {
      toast(value); // clipboard API unavailable — at least surface the address
    }
  }

  // ---- the dial ------------------------------------------------------------
  // Built as markup ONCE and then driven through the CSSOM. Deliberately no inline
  // `style="…"` anywhere: the pod's CSP is `style-src 'self'` with no 'unsafe-inline',
  // which DROPS parsed style attributes — element.style writes are not covered by it and
  // are fine. (The hub shipped a page broken in exactly this way, #769.)
  function buildDial(name) {
    const fig = el("figure", "dial blank");
    fig.innerHTML = `
      <div class="face">
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle class="scale" cx="50" cy="50" r="46" pathLength="100"></circle>
          <circle class="track" cx="50" cy="50" r="38" pathLength="100"></circle>
          <circle class="arc"   cx="50" cy="50" r="38" pathLength="100"></circle>
        </svg>
        <div class="read"><span class="val">–</span><span class="suf"></span></div>
      </div>
      <figcaption><span class="dname">${esc(name)}</span><span class="dabs"></span></figcaption>`;
    return fig;
  }

  // pct drives the ring (null = no reading yet: the ring stays engraved and empty rather
  // than drawing a confident zero); val/suf are the reading, abs the caption underneath.
  function setDial(fig, { pct, val, suf = "", abs = "", warn = 70, crit = 90 }) {
    const known = pct != null && Number.isFinite(pct);
    fig.classList.toggle("blank", !known);
    fig.classList.toggle("warn", known && pct >= warn && pct < crit);
    fig.classList.toggle("crit", known && pct >= crit && pct < 100);
    fig.classList.toggle("over", known && pct >= 100);
    fig.querySelector(".arc").style.strokeDashoffset =
      100 - Math.max(0, Math.min(100, known ? pct : 0));
    fig.querySelector(".val").textContent = val;
    fig.querySelector(".suf").textContent = suf;
    fig.querySelector(".dabs").textContent = abs;
  }

  // ---- the band: one dialset per RUNNING server ----------------------------
  function buildSet(name) {
    const root = el("section", "dialset");
    const head = el("h2", "setname");
    const age = el("span", "age");
    head.append(document.createTextNode(label(name)), age);
    const dials = el("div", "dials");
    const cpu = buildDial("cpu");
    const mem = buildDial("memory");
    dials.append(cpu, mem);
    root.append(head, dials);
    const refs = { root, cpu, mem, age };
    sets.set(name, refs);
    return refs;
  }

  function orderedNames() {
    return [...ORDER.filter((n) => rows.has(n)),
            ...[...rows.keys()].filter((n) => !ORDER.includes(n)).sort()];
  }

  function renderBand() {
    const live = orderedNames().filter((n) => rows.get(n).status === "running");

    // Dialsets of servers that are no longer up leave entirely — the band is the LOAD
    // read, and a stopped server has no load to show, only two empty rings if it stayed.
    for (const [name, refs] of sets) {
      if (!live.includes(name)) { refs.root.remove(); sets.delete(name); }
    }

    for (const name of live) {
      const refs = sets.get(name) || buildSet(name);
      if (!refs.root.isConnected) dialsets.appendChild(refs.root);
      const r = rows.get(name).resources;

      // No sample yet (a server that started seconds ago), or the sampler stopped
      // answering: say which, and empty the rings rather than freeze the last numbers.
      if (!r || (r.age_s ?? 0) > SAMPLE_STALE_S) {
        setDial(refs.cpu, { pct: null, val: "–" });
        setDial(refs.mem, { pct: null, val: "–" });
        refs.age.textContent = r ? "sample stale" : "measuring…";
        refs.age.classList.toggle("bad", Boolean(r));
        continue;
      }
      refs.age.textContent = "";
      refs.age.classList.remove("bad");

      // `capped` distinguishes a ceiling the compose file DECLARED from the box standing
      // in for one. Both are real ceilings; only the first makes a small ring meaningful,
      // so an uncapped dial says the word instead of implying a budget it never had.
      setDial(refs.cpu, {
        pct: r.cpu_pct,
        val: r.cpu_pct != null ? r.cpu_pct.toFixed(0) : "–",
        suf: r.cpu_pct != null ? "%" : "",
        abs: r.cpu_cores == null ? ""
          : r.cpu_capped ? `${fmtCores(r.cpu_cores)} / ${fmtCores(r.cpu_capacity_cores)} cores`
            : `${fmtCores(r.cpu_cores)} cores · uncapped`,
      });
      setDial(refs.mem, {
        pct: r.mem_pct,
        val: r.mem_pct != null ? r.mem_pct.toFixed(0) : "–",
        suf: r.mem_pct != null ? "%" : "",
        abs: r.mem_bytes == null ? ""
          : r.mem_capped ? `${fmtBytes(r.mem_bytes)} / ${fmtBytes(r.mem_limit_bytes)}`
            : `${fmtBytes(r.mem_bytes)} · uncapped`,
      });
    }
  }

  // ---- the verdict: the one line that reads from across the room -----------
  function renderVerdict() {
    const all = [...rows.values()];
    const up = all.filter((r) => r.status === "running");
    const busy = all.filter((r) => r.status === "starting" || r.status === "stopping");

    // PEOPLE, not sessions. One person on two servers is one person, and this line names
    // them — "5 playing · TraceKotae, Robin, TraceKotae, …" is how the naive sum reads.
    // Foundry reports a count with no names, so its players are added as anonymous heads
    // (and the same arithmetic covers any server whose name list came back short).
    const named = new Set(up.flatMap((r) => r.player_names || []));
    const anonymous = up.filter((r) => r.players_count >= 0).reduce(
      (n, r) => n + Math.max(0, r.players_count - (r.player_names || []).length), 0);
    const players = named.size + anonymous;
    const names = [...named];
    const warming = up.some((r) => r.players_count < 0);
    const head = $("verdict");
    const sub = $("verdict-sub");

    if (!up.length && !busy.length) {
      head.textContent = all.length ? "all quiet" : "no servers offered";
      head.className = "vnow quiet";
      // A stopped platform still has something to say. Blank only for a server that has
      // genuinely never run — an honest gap rather than an invented date.
      const last = all.filter((r) => r.last_played_at)
        .sort((a, b) => b.last_played_at - a.last_played_at)[0];
      sub.innerHTML = `${all.length} servers ready` + (last
        ? ` · <b>${esc(shortLabel(last.name))}</b> last played ${esc(ago(last.last_played_at))}`
        : "");
      return;
    }

    head.className = "vnow";
    head.textContent = up.length ? `${up.length} running`
      : busy.length === 1 ? `${busy[0].status}…` : "changing…";

    if (players > 0) {
      sub.innerHTML = `<b>${players}</b> playing` +
        (names.length ? ` · ${esc(names.join(", "))}` : "");
    } else if (warming) {
      sub.textContent = "warming up";
    } else if (up.length) {
      sub.textContent = "nobody online";
    } else {
      sub.innerHTML = "&nbsp;";
    }
  }

  // ---- card construction (once per server; polls only patch) ---------------
  function buildCard(name) {
    const meta = META[name] || {};
    const root = el("article", "card");
    root.dataset.name = name;

    const head = el("div", "cardhead");
    const icon = el("div", "gicon");
    icon.innerHTML = svg(meta.icon);
    const titles = el("div", "cardtitle");
    titles.appendChild(el("h3", "", meta.title || prettyName(name)));
    if (meta.tag) titles.appendChild(el("span", "gtag", meta.tag));
    const state = el("span", "state");
    const pulse = el("span", "pulse");
    const stateText = el("span", "", "…");
    state.append(pulse, stateText);
    head.append(icon, titles, state);

    // Engraved key / value pairs. `facts` is a two-column grid, so each row is a pair of
    // siblings and hiding a row means hiding both.
    const facts = el("div", "facts");
    function factRow(key) {
      const k = el("span", "fkey", key);
      const v = el("span", "fval");
      facts.append(k, v);
      return { k, v };
    }

    // Row 1 is the headline fact and it swaps meaning with the state: players while the
    // server is up, when it was last played while it is down.
    const primary = factRow("players");
    const primaryText = document.createTextNode("");
    const names = el("span", "names");
    names.hidden = true;
    primary.v.append(primaryText, names);

    const uptime = factRow("uptime");

    // The address is always shown — knowing where a server WILL be is half the reason
    // to press Start. Only the clickable form is state-dependent: a dead link on a wall
    // panel is worse than plain text, so the <a> and the <code> are both built and one
    // of them is hidden (swapping element types on every patch would be worse).
    let connectLink = null;
    if (meta.connect) {
      const { v } = factRow("connect");
      const wrap = el("span", "connect");
      const code = el("code", "", meta.connect.value);
      code.title = meta.connect.hint || "";
      if (meta.connect.link) {
        connectLink = el("a", "", meta.connect.value);
        connectLink.href = "https://" + meta.connect.value;
        connectLink.target = "_blank";
        connectLink.rel = "noopener";
        connectLink.title = meta.connect.hint || "";
        connectLink.hidden = true;
        wrap.appendChild(connectLink);
      }
      const btn = el("button", "copy");
      btn.type = "button";
      btn.title = "Copy address";
      btn.setAttribute("aria-label", "Copy " + meta.connect.value);
      btn.innerHTML = svg("copy");
      btn.addEventListener("click", () => copyText(meta.connect.value));
      wrap.append(code, btn);
      v.appendChild(wrap);
      connectLink = connectLink && { link: connectLink, code };
    }

    const action = el("div", "action");
    const btn = el("button", "btn");
    btn.type = "button";
    btn.addEventListener("click", () => {
      const row = rows.get(name);
      if (row) act(name, row.status === "running" ? "stop" : "start");
    });
    const note = el("div", "note");
    note.hidden = true;
    action.append(note, btn); // note first: see the .action rule in app.css

    root.append(head, facts, action);
    const refs = { root, state, pulse, stateText, primary, primaryText, names, uptime,
                   connect: connectLink, btn, note };
    cards.set(name, refs);
    return refs;
  }

  // ---- patching ------------------------------------------------------------
  const STATE_TEXT = { running: "running", starting: "starting…", stopping: "stopping…",
                       stopped: "stopped" };

  function patch(name) {
    const row = rows.get(name);
    const c = cards.get(name) || buildCard(name);
    const meta = META[name] || {};
    const status = row.status;
    const busy = status === "starting" || status === "stopping" || inflight.has(name);

    c.stateText.textContent = STATE_TEXT[status] || status;
    c.state.className = "state" + (status === "running" ? " on" : busy ? " busy" : "");
    // The pulse IS the activity signal — it exists only while something is happening.
    c.pulse.hidden = status === "stopped" && !busy;

    if (status === "running") {
      c.primary.k.textContent = "players";
      if (row.players_count < 0) {
        c.primaryText.textContent = "warming up…";
        c.primary.v.className = "fval";
        c.names.hidden = true;
      } else {
        c.primaryText.textContent = row.players_count
          ? `${row.players_count} online` : "nobody online";
        c.primary.v.className = "fval" + (row.players_count ? " lead" : "");
        const list = row.player_names || [];
        c.names.hidden = list.length === 0;
        c.names.textContent = list.join(", ");
      }
      c.uptime.k.hidden = false;
      c.uptime.v.hidden = false;
      c.uptime.v.textContent = humanUptime(row.uptime_minutes);
    } else {
      // A stopped server has no players and no uptime; rather than a column of em-dashes
      // it carries the one fact it still knows.
      c.primary.k.textContent = "last played";
      c.primary.v.className = "fval";
      c.primaryText.textContent = row.last_played_at ? ago(row.last_played_at) : "—";
      c.names.hidden = true;
      c.uptime.k.hidden = true;
      c.uptime.v.hidden = true;
    }

    // Address always visible; only the clickable form follows the state.
    if (c.connect) {
      c.connect.link.hidden = status !== "running";
      c.connect.code.hidden = status === "running";
    }

    // Button state machine: transitional > cooldown > license pre-block > plain start/stop.
    const cdLeft = Math.max(0, (cooldowns.get(name) || 0) - Date.now());
    const sibling = meta.exclusiveWith && rows.get(meta.exclusiveWith);
    const licenseBlock = status === "stopped" && sibling &&
      (sibling.status === "running" || sibling.status === "starting");

    c.note.hidden = true;
    if (busy) {
      c.btn.textContent = status === "stopping" ? "stopping…" : "starting…";
      c.btn.disabled = true;
    } else if (cdLeft > 0) {
      c.btn.textContent =
        `${status === "running" ? "stop" : "start"} · ${Math.ceil(cdLeft / 1000)} s`;
      c.btn.disabled = true;
      c.note.textContent = "just actioned — the daemon holds a 60 s per-server cooldown";
      c.note.hidden = false;
    } else if (licenseBlock) {
      c.btn.textContent = "start";
      c.btn.disabled = true;
      c.note.textContent = "one Foundry license — stop the " +
        ((META[meta.exclusiveWith] || {}).tag || meta.exclusiveWith) + " first";
      c.note.hidden = false;
    } else {
      c.btn.textContent = status === "running" ? "stop" : "start";
      c.btn.disabled = failStreak >= 2;
    }
  }

  // Kept OUT of render(), which returns early until the first successful poll: a page
  // opened while games-control is already down never reaches that point, and used to sit
  // on "connecting…" forever with no banner and no explanation.
  function renderReachability() {
    const down = failStreak >= 2;
    $("offline").classList.toggle("hidden", !down);
    grid.classList.toggle("stale", down);
    band.classList.toggle("stale", down);
    if (down && !loaded) {
      $("verdict").textContent = "no answer";
      $("verdict").className = "vnow quiet";
      $("verdict-sub").textContent = "games-control is not responding";
    }
  }

  function render() {
    renderReachability();
    if (!loaded) return;
    for (const name of orderedNames()) {
      const c = cards.get(name) || buildCard(name);
      if (!c.root.isConnected) grid.appendChild(c.root);
      patch(name);
    }
    renderBand();
    renderVerdict();
  }

  // ---- data ----------------------------------------------------------------
  async function refresh() {
    try {
      const r = await fetch("/api/servers", { cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      rows.clear();
      for (const row of data) rows.set(row.name, row);
      lastSync = Date.now();
      failStreak = 0;
      if (!loaded) loaded = true;
    } catch {
      failStreak++;
    }
    render();
    tickSync();
  }

  async function act(name, verb) {
    if (inflight.has(name) || (cooldowns.get(name) || 0) > Date.now()) return;
    inflight.add(name);
    patch(name);
    try {
      const r = await fetch("/api/servers/" + name + "/" + verb, { method: "POST" });
      const body = await r.json().catch(() => ({}));
      if (r.status === 202) {
        cooldowns.set(name, Date.now() + COOLDOWN_MS);
        const row = rows.get(name);
        if (row) row.status = verb === "start" ? "starting" : "stopping"; // next poll confirms
        toast(verb === "start" ? `Starting ${label(name)}…`
                               : `Stopping ${label(name)} — it saves first`);
        setTimeout(refresh, 900);
      } else if (r.status === 429) {
        const m = /~(\d+)\s*s/.exec(body.error || "");
        cooldowns.set(name, Date.now() + (m ? +m[1] * 1000 : 15_000));
        toast(`${label(name)} was actioned moments ago — hold on a few seconds`, "warn");
      } else if (r.status === 409) {
        toast(body.error || "Refused: the one Foundry license allows one running world.", "err");
      } else {
        toast(body.error || `${verb} failed (HTTP ${r.status})`, "err");
      }
    } catch {
      failStreak = Math.max(failStreak, 1);
      toast("games-control did not answer — try again in a moment", "err");
    }
    inflight.delete(name);
    render();
  }

  // ---- sync age + the per-second countdown ticker ---------------------------
  // This age IS the page's proof of life on an always-on wall: a frozen tab shows a number
  // that keeps climbing, and past two failed polls everything it feeds greys out.
  function tickSync() {
    const age = $("sync");
    if (!lastSync) {
      age.textContent = failStreak ? "unreachable" : "connecting…";
      age.classList.toggle("bad", failStreak >= 2);
      return;
    }
    const s = Math.round((Date.now() - lastSync) / 1000);
    age.textContent = failStreak >= 2 ? `last data ${s}s ago` : `${s}s`;
    age.classList.toggle("bad", failStreak >= 2);
  }

  setInterval(() => {
    tickSync();
    // Re-render only the cards with a live countdown (cheap; avoids full-grid churn).
    for (const [name, until] of cooldowns) {
      if (until > Date.now() - 1500 && rows.has(name)) patch(name);
    }
  }, 1000);

  // ---- poll loop (paused while the tab is hidden) --------------------------
  function schedule() {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(async () => {
      if (!document.hidden) await refresh();
      schedule();
    }, POLL_MS);
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) { refresh(); schedule(); }
  });

  // ---- self-reload ---------------------------------------------------------
  // The wall renders this page in an iframe that nobody ever reloads: the hub reloads
  // itself when ITS index.html changes, which a games-only PR does not touch. Without its
  // own ETag watch this document would sit at whatever it was when the kiosk last booted.
  // `expires -1` on the pod makes this one tiny 304 nearly every time.
  let pageTag = null;
  async function pollVersion() {
    try {
      const r = await fetch("/", { method: "HEAD", cache: "no-store" });
      const tag = r.headers.get("etag");
      if (pageTag && tag && tag !== pageTag) location.reload();
      pageTag = tag ?? pageTag;
    } catch { /* the offline banner already covers this */ }
  }

  // ---- the parked cursor ---------------------------------------------------
  // The wall has no mouse, so labwc draws a pointer at session start and nothing moves it
  // away. The hub hides it for its own document — this is a SEPARATE document inside the
  // iframe, so it has to hide it for itself. `pointerType` is the whole trick: a touch must
  // NOT reveal it, or the first tap on the wall restores it permanently.
  document.documentElement.classList.add("nocursor");
  addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse") document.documentElement.classList.remove("nocursor");
  }, { passive: true });

  refresh();
  schedule();
  pollVersion();
  setInterval(pollVersion, VERSION_MS);
})();
