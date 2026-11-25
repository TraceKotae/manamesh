"""The mockup's data: what the board's plan view would draw, read from this checkout's task files.

A MOCKUP for board-shows-what-can-start (docs/tasks/), deleted once the plan view ships — design
exploration, not estate code. It reads the task files through the hub collector's own parser
(hosts/msa2/board-stats/board_stats.py), so it sees them exactly as the wall does. Run it to print a
summary; serve.py imports build().
"""
import collections
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(REPO, "hosts", "msa2", "board-stats"))
import board_stats as bs  # noqa: E402

D = dt.date.fromisoformat


def kind(t):
    return t["type"] if t["type"] in ("goal", "watch") else "task"


def history(live, done, today):
    """Open tasks per day, and tasks finished as done per day — goals and watches are not tasks."""
    allt = list(live.values()) + list(done.values())
    start = min(D(t["opened"]) for t in allt)
    days, opn, fin = [], [], []
    d = start
    while d <= today:
        days.append(d.isoformat())
        opn.append(sum(1 for t in allt if kind(t) == "task" and D(t["opened"]) <= d
                       and (not t["closed"] or D(t["closed"]) > d)))
        fin.append(sum(1 for t in done.values() if kind(t) == "task" and t["status"] == "done"
                       and D(t["closed"]) == d))
        d += dt.timedelta(days=1)
    return {"days": days, "open": opn, "closed": fin}


def plan(live):
    """Every planned session as ORDER, never time: a session sits one column after the session
    before it in its goal and after anything it waits on (Daniel, 2026-11-25)."""
    def ancestors(s):
        p, n = live[s]["parent"], 0
        while p and p in live and n < 32:
            yield p
            p, n = live[p]["parent"], n + 1

    lanes, holder = {}, {}
    for g, t in live.items():
        if t["type"] != "goal":
            continue
        ss = [x for x in t["sessions"] if x["status"] in ("planned", "running")]
        if not ss:
            continue
        lanes[g] = [{"n": int(x["n"]), "title": x["title"], "status": x["status"],
                     "kind": x["keys"].get("kind", ""), "pre": x["keys"].get("precondition", ""),
                     "tasks": bs.links_in(x["keys"].get("tasks", "")),
                     "after": bs.links_in(x["keys"].get("after", ""))} for x in ss]
        for i, x in enumerate(lanes[g]):
            for tk in x["tasks"]:
                holder[tk] = (g, i)          # a task spanning sessions is done with its last one

    memo, edges = {}, set()

    def place(g, i, stack=frozenset()):
        if (g, i) in memo:
            return memo[(g, i)]
        if (g, i) in stack:                   # a cycle is lint's to refuse, never ours to hang on
            return {"start": 0, "hard": set(), "soft": set()}
        stack = stack | {(g, i)}
        x = lanes[g][i]
        r = {"start": 0, "hard": set(), "soft": set()}

        def after(hg, hi):
            p = place(hg, hi, stack)["start"]
            r["start"] = None if r["start"] is None or p is None else max(r["start"], p + 1)

        def waits_on(b, soft):
            if b not in live:                 # closed: satisfied
                return
            if live[b]["type"] == "goal" and b in lanes:
                last = len(lanes[b]) - 1
                after(b, last)
                edges.add((b, last, g, i, soft))
            elif b in holder and (holder[b][0] != g or holder[b][1] > i):
                hg, hi = holder[b]
                after(hg, hi)
                if hg != g:
                    edges.add((hg, hi, g, i, soft))
            elif b in holder:                 # an earlier session of this goal holds it
                return
            elif not soft:                    # waits on work no session holds: cannot be placed
                r["start"] = None
            (r["soft"] if soft else r["hard"]).add(b)

        if i:
            after(g, i - 1)
        if i == 0:
            for a in [g] + list(ancestors(g)):
                for b in live[a]["blocked_by"]:
                    waits_on(b, False)
                if live[a]["status"] == "blocked" and not any(b in live for b in live[a]["blocked_by"]):
                    r["hard"].add(f"{a} (status: blocked)")
        for tk in x["tasks"]:
            if tk in live:
                for b in live[tk]["blocked_by"]:
                    waits_on(b, False)
        for a in x["after"]:
            waits_on(a, True)
        memo[(g, i)] = r
        return r

    out = []
    for g, ss in lanes.items():
        sessions = []
        for i, x in enumerate(ss):
            r = place(g, i)
            if x["status"] == "running":
                state = "run"
            elif r["hard"]:
                state = "blocked"
            elif i == 0:
                state = "readyif" if (x["pre"] or r["soft"]) else "ready"
            else:
                state = "queued"
            sessions.append({**x, "start": r["start"],
                             "end": None if r["start"] is None else r["start"] + 1,
                             "state": state, "waits": sorted(r["hard"]), "after_": sorted(r["soft"])})
        out.append({"goal": g, "desc": live[g]["desc"], "area": live[g]["area"], "sessions": sessions,
                    "state": "blocked" if sessions[0]["state"] == "blocked" else sessions[0]["state"]})

    # what waits on each goal, through hard waits and each goal's own order
    succ = collections.defaultdict(set)
    for g, ss in lanes.items():
        for i in range(len(ss) - 1):
            succ[(g, i)].add((g, i + 1))
    for a, i, b, j, soft in edges:
        if not soft:
            succ[(a, i)].add((b, j))
    for L in out:
        seen, todo = set(), [(L["goal"], i) for i in range(len(lanes[L["goal"]]))]
        while todo:
            for n in succ[todo.pop()]:
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        L["unblocks"] = sorted({k[0] for k in seen if k[0] != L["goal"]})
        L["downstream"] = sum(1 for k in seen if k[0] != L["goal"])

    # the goals others wait on first, then by name; what waits goes to the bottom (Daniel, 2026-11-25)
    out.sort(key=lambda L: (L["state"] == "blocked", -len(L["unblocks"]), -L["downstream"], L["goal"]))
    idx = {L["goal"]: k for k, L in enumerate(out)}
    return {"lanes": out,
            "edges": [{"from": [idx[a], i], "to": [idx[b], j], "soft": soft}
                      for a, i, b, j, soft in sorted(edges)],
            "no_sessions": sorted(g for g, t in live.items() if t["type"] == "goal" and g not in lanes)}


def build(repo=REPO, today=None):
    td = os.path.join(repo, "docs", "tasks")
    live = bs.load_tasks(td, True)
    done = bs.load_tasks(os.path.join(td, "done"), False)
    today = today or dt.datetime.now(dt.timezone.utc).date()

    def own_block(s):
        return live[s]["status"] == "blocked" or any(b in live for b in live[s]["blocked_by"])

    def waits(s):
        p, n = s, 0
        while p and p in live and n < 32:
            if own_block(p):
                return True
            p, n = live[p]["parent"], n + 1
        return False

    tasks = [s for s in live if kind(live[s]) == "task"]
    waiting = sum(1 for s in tasks if waits(s))
    return {"today": today.isoformat(),
            "history": history(live, done, today),
            "plan": plan(live),
            "tallies": {"tasks": len(tasks), "ready": len(tasks) - waiting, "waiting": waiting,
                        "arcs": sum(1 for t in live.values() if t["type"] == "goal"),
                        "landed": len(done)}}


if __name__ == "__main__":
    m = build()
    h, p = m["history"], m["plan"]
    first = [L["sessions"][0]["state"] for L in p["lanes"]]
    print(f"history {h['days'][0]}..{h['days'][-1]}: open {h['open'][0]} -> {h['open'][-1]}")
    print(f"plan: {len(p['lanes'])} goals, {sum(len(L['sessions']) for L in p['lanes'])} sessions; "
          f"{first.count('ready')} can start now, {first.count('readyif')} once a precondition holds, "
          f"{first.count('blocked')} wait; no sessions: {len(p['no_sessions'])}")
    print("tallies:", m["tallies"])
