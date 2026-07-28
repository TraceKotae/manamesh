// app/games/site — dashboard logic (ADR-0058). Zero dependencies, no build step.
//
// Data contract = games-control (hosts/msa2/games-control/games_control.py) via the
// same-origin nginx proxy, which injects the bearer token server-side:
//   GET  /api/servers                 -> [{name, status: running|starting|stopping|stopped,
//                                         players: "0"|"?", players_count (-1 = probe down),
//                                         player_names: [], uptime_minutes}]
//   POST /api/servers/<name>/<verb>   -> 202 {ok} | 409 {error} (one Foundry license)
//                                        | 429 {error "retry in ~Ns"} (per-server cooldown)
// The daemon is the authority (allowlist, exclusivity, cooldown); everything client-side
// is UX: live 6 s polling, optimistic starting/stopping flips, a local cooldown mirror so
// clicks that would 429 are never sent, and a pre-block on the known license conflict.
(() => {
  "use strict";

  const POLL_MS = 6000; // fresh enough to watch a start; ~10 daemon hits/min per open tab
  const COOLDOWN_MS = 60_000; // mirror of the daemon's per-server action cooldown

  // Inline SVG glyphs (CSP `script-src 'self'` — no external assets anywhere).
  const ICONS = {
    gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1.03 1.56V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 8.98 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.56-1.03H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 8.98a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34h.01A1.7 1.7 0 0 0 10 3.09V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1.03 1.56 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87v.01a1.7 1.7 0 0 0 1.56 1.02H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1.03z"/></svg>',
    cube: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="M3.3 7l8.7 5 8.7-5"/><path d="M12 22V12"/></svg>',
    d20: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2l8.5 5v10L12 22l-8.5-5V7z"/><path d="M12 2v6.5M3.5 7L12 8.5 20.5 7M12 22l-5.5-9h11z"/></svg>',
    copy: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  };

  // Per-server presentation. Everything else (status, players, uptime, even which servers
  // exist) comes from the daemon — an unlisted server still renders as a generic card.
  const META = {
    factorio: {
      title: "Factorio",
      tag: "Space Age",
      icon: "gear",
      acc: "var(--acc-factorio)",
      connect: { value: "factorio.manamesh.org", hint: "Direct connect from the game client (Space Age DLC required)" },
    },
    minecraft: {
      title: "Minecraft",
      tag: "NeoForge modpack",
      icon: "cube",
      acc: "var(--acc-minecraft)",
      connect: { value: "minecraft.manamesh.org", hint: "Multiplayer → Direct connect (default port)" },
      links: [{ label: "World map", href: "https://map.manamesh.org" }],
    },
    "foundryvtt-avernus": {
      title: "Foundry VTT",
      tag: "Avernus world",
      icon: "d20",
      acc: "var(--acc-foundry)",
      exclusiveWith: "foundryvtt-pirates",
      links: [{ label: "Open Foundry", href: "https://foundryvtt.manamesh.org", whenRunning: true }],
    },
    "foundryvtt-pirates": {
      title: "Foundry VTT",
      tag: "Pirates world",
      icon: "d20",
      acc: "var(--acc-foundry)",
      exclusiveWith: "foundryvtt-avernus",
      links: [{ label: "Open Foundry", href: "https://foundryvtt.manamesh.org", whenRunning: true }],
    },
  };
  const ORDER = ["factorio", "minecraft", "foundryvtt-avernus", "foundryvtt-pirates"];

  const $ = (id) => document.getElementById(id);
  const grid = $("grid");
  const banner = $("banner");
  const syncBox = $("sync");
  const syncText = $("sync-text");

  const rows = new Map(); // name -> latest daemon row
  const cards = new Map(); // name -> {root, pill, pillText, players, names, uptime, btn, note, links}
  const cooldowns = new Map(); // name -> epoch-ms until which actions are locked
  const inflight = new Set(); // names with a POST in the air
  let lastSync = 0;
  let failStreak = 0;
  let loaded = false;
  let pollTimer = 0;

  // ---- tiny DOM helpers ----------------------------------------------------
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function toast(msg, kind) {
    const t = el("div", "toast " + (kind || ""), msg);
    $("toasts").appendChild(t);
    setTimeout(() => t.remove(), 5500);
  }

  function prettyName(name) {
    return name.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function humanUptime(min) {
    if (min < 1) return "under a minute";
    if (min < 60) return min + " min";
    return Math.floor(min / 60) + " h " + (min % 60) + " min";
  }

  function copyText(value, label) {
    const done = () => toast(label + " copied to clipboard", "ok");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(done, () => toast(value, ""));
    } else {
      toast(value, ""); // clipboard API unavailable — at least surface the address
    }
  }

  // ---- card construction (once per server; polls only patch) ---------------
  function buildCard(name) {
    const meta = META[name] || {};
    const root = el("article", "card");
    root.dataset.name = name;
    if (meta.acc) root.style.setProperty("--acc", meta.acc);

    const head = el("div", "card-head");
    const icon = el("div", "icon");
    icon.innerHTML = ICONS[meta.icon] || ICONS.cube;
    const titles = el("div", "card-title");
    titles.appendChild(el("h2", "", meta.title || prettyName(name)));
    if (meta.tag) titles.appendChild(el("span", "tag", meta.tag));
    const pill = el("span", "pill stopped");
    const pillDot = el("span", "dot");
    const pillText = el("span", "", "…");
    pill.append(pillDot, pillText);
    head.append(icon, titles, pill);
    root.appendChild(head);

    const facts = el("dl", "facts");
    facts.appendChild(el("dt", "", "Players"));
    const players = el("dd");
    const names = el("div", "names");
    names.hidden = true;
    players.append(document.createTextNode(""), names);
    facts.appendChild(players);
    facts.appendChild(el("dt", "", "Uptime"));
    const uptime = el("dd", "", "—");
    facts.appendChild(uptime);

    if (meta.connect) {
      facts.appendChild(el("dt", "", "Connect"));
      const dd = el("dd");
      const row = el("span", "connect");
      const code = el("code", "", meta.connect.value);
      code.title = meta.connect.hint || "";
      const copyBtn = el("button", "copy");
      copyBtn.type = "button";
      copyBtn.title = "Copy address";
      copyBtn.setAttribute("aria-label", "Copy " + meta.connect.value);
      copyBtn.innerHTML = ICONS.copy;
      copyBtn.addEventListener("click", () => copyText(meta.connect.value, meta.connect.value));
      row.append(code, copyBtn);
      dd.appendChild(row);
      facts.appendChild(dd);
    }
    root.appendChild(facts);

    const links = [];
    for (const link of meta.links || []) {
      const a = el("a", "ext", link.label);
      a.href = link.href;
      a.target = "_blank";
      a.rel = "noopener";
      if (link.whenRunning) {
        a.hidden = true;
        links.push(a);
      }
      root.appendChild(a);
    }

    const action = el("div", "action");
    const btn = el("button", "btn start");
    btn.type = "button";
    btn.addEventListener("click", () => {
      const row = rows.get(name);
      if (row) act(name, row.status === "running" ? "stop" : "start");
    });
    action.appendChild(btn);
    const note = el("div", "note");
    note.hidden = true;
    action.appendChild(note);
    root.appendChild(action);

    const refs = { root, pill, pillText, players: players.firstChild, names, uptime, btn, note, links, title: meta.title || prettyName(name), tag: meta.tag || "" };
    cards.set(name, refs);
    return refs;
  }

  function label(name) {
    const r = cards.get(name);
    return r ? (r.tag ? r.title + " (" + r.tag + ")" : r.title) : name;
  }

  // ---- patching ------------------------------------------------------------
  const PILL = {
    running: ["pill running", "running"],
    starting: ["pill busy", "starting…"],
    stopping: ["pill busy", "stopping…"],
    stopped: ["pill stopped", "stopped"],
  };

  function patch(name) {
    const row = rows.get(name);
    const c = cards.get(name) || buildCard(name);
    const meta = META[name] || {};
    const status = row.status;
    const [pillCls, pillTxt] = PILL[status] || ["pill stopped", status];
    c.pill.className = pillCls;
    c.pillText.textContent = pillTxt;

    if (status === "running") {
      if (row.players_count < 0) {
        c.players.textContent = "warming up…";
        c.names.hidden = true;
      } else {
        c.players.textContent = row.players_count + " online";
        const nameList = row.player_names || [];
        c.names.hidden = nameList.length === 0;
        c.names.replaceChildren(...nameList.map((n) => el("span", "", n)));
      }
      c.uptime.textContent = humanUptime(row.uptime_minutes);
    } else {
      c.players.textContent = "—";
      c.names.hidden = true;
      c.uptime.textContent = "—";
    }

    for (const a of c.links) a.hidden = status !== "running";

    // Button state machine: transitional > cooldown > license pre-block > plain start/stop.
    const busy = status === "starting" || status === "stopping" || inflight.has(name);
    const cdLeft = Math.max(0, (cooldowns.get(name) || 0) - Date.now());
    const sibling = meta.exclusiveWith && rows.get(meta.exclusiveWith);
    const licenseBlock =
      status === "stopped" && sibling && (sibling.status === "running" || sibling.status === "starting");

    c.btn.replaceChildren();
    c.note.hidden = true;
    if (busy) {
      c.btn.className = "btn " + (status === "stopping" ? "stop" : "start");
      c.btn.append(el("span", "spin"), document.createTextNode(status === "stopping" ? "Stopping…" : "Starting…"));
      c.btn.disabled = true;
    } else if (cdLeft > 0) {
      const verb = status === "running" ? "Stop" : "Start";
      c.btn.className = "btn " + verb.toLowerCase();
      c.btn.textContent = verb + " · " + Math.ceil(cdLeft / 1000) + " s";
      c.btn.disabled = true;
      c.note.textContent = "just actioned — the daemon enforces a 60 s per-server cooldown";
      c.note.hidden = false;
    } else if (licenseBlock) {
      c.btn.className = "btn start";
      c.btn.textContent = "Start";
      c.btn.disabled = true;
      c.note.textContent = "one Foundry license — stop the " + ((META[meta.exclusiveWith] || {}).tag || meta.exclusiveWith) + " first";
      c.note.hidden = false;
    } else if (status === "running") {
      c.btn.className = "btn stop";
      c.btn.textContent = "Stop";
      c.btn.disabled = failStreak >= 2;
    } else {
      c.btn.className = "btn start";
      c.btn.textContent = "Start";
      c.btn.disabled = failStreak >= 2;
    }
  }

  function render() {
    if (!loaded) return;
    const known = [...ORDER.filter((n) => rows.has(n)), ...[...rows.keys()].filter((n) => !ORDER.includes(n)).sort()];
    for (const name of known) {
      const c = cards.get(name) || buildCard(name);
      if (!c.root.isConnected) grid.appendChild(c.root);
      patch(name);
    }
    banner.hidden = failStreak < 2;
    grid.classList.toggle("stale", failStreak >= 2);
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
      if (!loaded) {
        loaded = true;
        grid.replaceChildren();
      }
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
        if (row) row.status = verb === "start" ? "starting" : "stopping"; // optimistic; next poll confirms
        toast(verb === "start" ? "Starting " + label(name) + "…" : "Stopping " + label(name) + " — it saves first", "ok");
        setTimeout(refresh, 900);
      } else if (r.status === 429) {
        const m = /~(\d+)\s*s/.exec(body.error || "");
        cooldowns.set(name, Date.now() + (m ? +m[1] * 1000 : 15_000));
        toast(label(name) + " was actioned moments ago — hold on a few seconds", "warn");
      } else if (r.status === 409) {
        toast(body.error || "Refused: the one Foundry license allows one running world.", "err");
      } else {
        toast(body.error || verb + " failed (HTTP " + r.status + ")", "err");
      }
    } catch {
      failStreak = Math.max(failStreak, 1);
      toast("games-control did not answer — try again in a moment", "err");
    }
    inflight.delete(name);
    render();
  }

  // ---- sync indicator + countdown ticker -----------------------------------
  function tickSync() {
    if (!lastSync) {
      syncText.textContent = failStreak ? "unreachable" : "connecting…";
      syncBox.className = "sync" + (failStreak >= 2 ? " bad" : "");
      return;
    }
    const s = Math.round((Date.now() - lastSync) / 1000);
    syncText.textContent = failStreak >= 2 ? "last data " + s + " s ago" : "updated " + (s <= 1 ? "just now" : s + " s ago");
    syncBox.className = "sync " + (failStreak >= 2 ? "bad" : "ok");
  }

  setInterval(() => {
    tickSync();
    // Re-render only cards with a live countdown (cheap; avoids full-grid churn).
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
    if (!document.hidden) {
      refresh();
      schedule();
    }
  });

  // Skeleton placeholders until the first successful fetch.
  for (let i = 0; i < 4; i++) grid.appendChild(el("div", "skel"));
  refresh();
  schedule();
})();
