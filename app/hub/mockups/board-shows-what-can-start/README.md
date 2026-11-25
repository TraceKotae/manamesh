# A mockup of the board's plan view

This folder is a mockup, not part of the hub: a page that shows what the board's plan view is meant
to look like — the count of open tasks in the band, a chart of the open tasks over time, and the plan
that says what can start now and what waits on what. Daniel and the agent drew it together in the
design session of board-shows-what-can-start
on 2026-11-24 and 25, so that the sessions that build the real thing start from what was decided
instead of drawing it again. It is deleted by the session that ships the last of it.

Daniel, 2026-11-25: *"Lets also commit the mockups as such, to be deleted once it ships. That way the
next session wont have to rebuild/redesign it, although it will own the design."* The build sessions
own the design: what the goal's Briefing records is what Daniel decided, and this page is one drawing
of it.

## Run it

```sh
python3 app/hub/mockups/board-shows-what-can-start/serve.py
```

It prints a URL on `127.0.0.1` with a port the operating system picks; open it in a browser on the same
machine. `?hist=30` (or 60, 90, 180) picks the chart's window; `?focus=<goal>` shows that goal's waits as a
finger on it would. [`plan-view-2026-11-25.png`](plan-view-2026-11-25.png) is the page rendered on
2026-11-25, the day Daniel settled the plan, from that day's board.

## What is real here, and what is not

- **Real:** the hub's own stylesheet, fonts and icon, served from [`../../site/`](../../site/), and the
  pod's content security policy, so what breaks on the wall breaks here; the data, read from this
  checkout's task files at every load through the collector's own parser
  ([`board_stats.py`](../../../../hosts/msa2/board-stats/board_stats.py)), so the page shows today's board.
- **Not real:** everything else. `data.py` computes in Python what the build decides where to compute —
  the collector's payload or the page — and `mock.js` and `mock.css` are drawings, not the page's code.
  The band's in-flight set and the board view behind the switch are not mocked.
- **Found while drawing it:** `app.css` is shared by every page and holds the press band's `#p-…` rules,
  so a new ID must be new to the whole site; and the board's and agenda's band takes its layout from the
  GPU row's `.grow` (hub-grow-class-collision).

The only code here that imports estate code is `data.py`, which reads `board_stats.py`'s parser; when
task-tool-fast replaces that parser, this folder should be
gone already.
