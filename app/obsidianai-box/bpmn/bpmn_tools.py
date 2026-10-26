#!/usr/bin/env python3
"""bpmn-layout and bpmn-check — the BPMN commands of the agent's box (ADR-0095 §8; the box's
README, "BPMN diagrams").

  bpmn-layout FILE                 lays out a diagram the room wrote, in place: its model checked
                                   (below), bpmn-auto-layout run on it, any warning a failure, the
                                   result linted, and only then the file replaced and its drawing
                                   marked as the layout's. A diagram whose drawing a person arranged
                                   is refused and left as it is.
  bpmn-check FILE [--against COPY] checks a diagram without laying it out; with --against, also that
                                   no shape or line of COPY — the file as it was before a change —
                                   has moved: shapes may be added, a pool or lane may grow to the
                                   right or down, a line whose ends changed may be drawn anew.

Exit: 0 fine; 1 the diagram has problems, each named; 2 a usage error or a file that cannot be read;
3 refused — a person arranged its drawing (bpmn-layout).

The mark (Daniel, 2026-10-26, D1 "a"): bpmn-layout writes a fingerprint of the drawing it made into the
root element, `oai:layout="sha256:…"` in a namespace of its own (BPMN admits attributes of other
namespaces there, and both bpmn.io tools keep them). A drawing is the room's while it is exactly what
the layout last wrote — the fingerprint ignores the order of its entries and their ids, nothing else —
and a person's move, resize, colour or label makes it theirs: the layout refuses it from then on. A
diagram with a drawing and no mark is a person's too. The mark guards the room's own mistakes; it is
not a lock, and git keeps every version (D2: "command only for now").

Checked before the layout, and by bpmn-check: every flow named at both its ends (the `incoming` and
`outgoing` children bpmnlint reads, which Obsidian's editor writes); with more than one process, each
in a pool; with lanes, every step but a boundary event in exactly one lane that has no lanes inside it
— the layout puts a step in no lane into the top one without a word ([[bpmn-auto-layout]]); and a
drawing that draws only what the model has. Then bpmnlint's recommended rules, `no-bpmndi` among them,
which names an element the layout left undrawn.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

# Filled in by the build (default.nix): the two tools by their store paths — they are on no PATH — and
# the linter's configuration.
BPMN_AUTO_LAYOUT = "@bpmnAutoLayout@"
BPMNLINT = "@bpmnlint@"
LINT_CONFIG = "@lintConfig@"

MODEL = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
MARK_NS = "urn:manamesh:obsidianai-bpmn-layout"
MARK = "{%s}layout" % MARK_NS
TIMEOUT = 120

FLOW_NODES = {
    "task", "userTask", "serviceTask", "sendTask", "receiveTask", "manualTask", "businessRuleTask",
    "scriptTask", "callActivity", "subProcess", "transaction", "adHocSubProcess", "startEvent",
    "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent",
    "exclusiveGateway", "inclusiveGateway", "parallelGateway", "complexGateway", "eventBasedGateway",
}
GROWS = {"participant", "lane"}   # a pool or a lane may grow when shapes are added into it


class Unreadable(Exception):
    """The file is no diagram: not there, not XML, or no BPMN definitions."""


def m(tag):
    return "{%s}%s" % (MODEL, tag)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise Unreadable("cannot read %s: %s" % (path, exc.strerror)) from None
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise Unreadable("%s is not well-formed XML: %s" % (path, exc)) from None
    if root.tag != m("definitions"):
        raise Unreadable("%s holds no BPMN 2.0 definitions (its root is %s)" % (path, root.tag))
    return data, root


# --- the drawing -----------------------------------------------------------------------------------

def _value(name, value):
    """A number as a number, so `80` and `80.0` are one value; anything else as it is written."""
    if name in ("x", "y", "width", "height"):
        try:
            return repr(round(float(value), 3))
        except ValueError:
            pass
    return value


def canonical(el):
    """One drawing element as plain data: its tag, its attributes but its id, its children in order —
    a line's waypoints keep theirs."""
    attrs = sorted((k, _value(local(k), v)) for k, v in el.attrib.items() if k != "id")
    return [local(el.tag), attrs, [canonical(c) for c in el]]


def drawn(root):
    """Every shape and line of every diagram, keyed by the model element it draws."""
    out = {}
    for plane in root.iter("{%s}BPMNPlane" % BPMNDI):
        for el in plane:
            if local(el.tag) in ("BPMNShape", "BPMNEdge"):
                out.setdefault(el.get("bpmnElement"), []).append(el)
    return out


def fingerprint(root):
    """The whole drawing — every diagram, its plane and every entry of it — as one hash that the order
    of the entries and their ids do not change."""
    diagrams = []
    for diagram in root.findall("{%s}BPMNDiagram" % BPMNDI):
        parts = []
        for child in diagram:
            if local(child.tag) == "BPMNPlane":
                entries = sorted(json.dumps(canonical(el), sort_keys=True) for el in child)
                parts.append(json.dumps(["BPMNPlane", canonical(child)[1], entries], sort_keys=True))
            else:
                parts.append(json.dumps(canonical(child), sort_keys=True))
        diagrams.append(json.dumps([canonical(diagram)[1], sorted(parts)], sort_keys=True))
    blob = json.dumps(sorted(diagrams)).encode("utf-8")
    return "sha256:" + hashlib.sha256(blob).hexdigest()


def has_drawing(root):
    return any(drawn(root).values())


def whose(root):
    """`none` — no drawing yet; `room` — the drawing is the one bpmn-layout made; `person` — it is not."""
    if not has_drawing(root):
        return "none"
    return "room" if root.get(MARK) == fingerprint(root) else "person"


# --- the model's rules -------------------------------------------------------------------------------

def model_ids(root):
    """Every element of the model by its id — never one of the drawing's, whose ids are its own."""
    return {el.get("id"): el for el in root.iter() if el.get("id") and el.tag.startswith("{%s}" % MODEL)}


def label(el):
    name = (el.get("name") or "").strip()
    return '"%s" (%s)' % (name, el.get("id")) if name else el.get("id") or local(el.tag)


def model_problems(root):
    problems = []
    by_id = model_ids(root)

    for flow in root.iter(m("sequenceFlow")):
        for end, child in (("sourceRef", "outgoing"), ("targetRef", "incoming")):
            ref = flow.get(end)
            node = by_id.get(ref)
            if node is None:
                problems.append("flow %s: its %s %s is not in the model" % (flow.get("id"), end, ref))
            elif flow.get("id") not in [(c.text or "").strip() for c in node.findall(m(child))]:
                problems.append("%s does not list flow %s as <bpmn:%s> — every flow is named at both its ends"
                                % (label(node), flow.get("id"), child))
    for node in root.iter():
        for child, end in (("outgoing", "sourceRef"), ("incoming", "targetRef")):
            for c in node.findall(m(child)):
                ref = (c.text or "").strip()
                flow = by_id.get(ref)
                if flow is None or local(flow.tag) != "sequenceFlow":
                    problems.append("%s lists <bpmn:%s> %s, which is no sequence flow of the model"
                                    % (label(node), child, ref))
                elif flow.get(end) != node.get("id"):
                    problems.append("%s lists <bpmn:%s> %s, which does not %s there"
                                    % (label(node), child, ref, "start" if child == "outgoing" else "end"))

    processes = root.findall(m("process"))
    pooled = {p.get("processRef") for p in root.iter(m("participant")) if p.get("processRef")}
    if len(processes) > 1 or root.find(m("collaboration")) is not None:
        for proc in processes:
            if proc.get("id") not in pooled:
                problems.append("process %s sits in no pool — with more than one process, or any pool, each "
                                "process is a <bpmn:participant>'s processRef" % label(proc))

    for proc in processes:
        lanes = list(proc.iter(m("lane")))
        if not lanes:
            continue
        steps = {el.get("id"): el for el in proc if local(el.tag) in FLOW_NODES}
        leaves = [ln for ln in lanes if ln.find(m("childLaneSet")) is None
                  or not ln.find(m("childLaneSet")).findall(m("lane"))]
        count = {sid: [] for sid in steps}
        for lane in lanes:
            for ref in lane.findall(m("flowNodeRef")):
                sid = (ref.text or "").strip()
                if sid not in steps:
                    problems.append("lane %s names %s, which is no step of process %s"
                                    % (label(lane), sid, label(proc)))
                elif lane in leaves:
                    count[sid].append(lane)
        for sid, el in steps.items():
            if local(el.tag) == "boundaryEvent":
                continue   # drawn on the step it is attached to, whichever lane names it
            if not count[sid]:
                problems.append("step %s is in no lane of process %s — with lanes, every step is in exactly one"
                                % (label(el), label(proc)))
            elif len(count[sid]) > 1:
                problems.append("step %s is in %d lanes (%s) — every step is in exactly one"
                                % (label(el), len(count[sid]), ", ".join(label(ln) for ln in count[sid])))

    for ref in drawn(root):
        if ref not in by_id:
            problems.append("the drawing draws %s, which the model does not have" % ref)
    return problems


# --- what moved --------------------------------------------------------------------------------------

def _bounds(el):
    b = el.find("{http://www.omg.org/spec/DD/20100524/DC}Bounds")
    return None if b is None else {k: float(b.get(k, "nan")) for k in ("x", "y", "width", "height")}


def _grew_only(old, new):
    """A pool or lane that kept its place and every other part of itself, and only grew."""
    ob, nb = _bounds(old), _bounds(new)
    if ob is None or nb is None:
        return False
    if (ob["x"], ob["y"]) != (nb["x"], nb["y"]) or nb["width"] < ob["width"] or nb["height"] < ob["height"]:
        return False
    strip = lambda c: [part for part in c[2] if part[0] != "Bounds"]   # noqa: E731
    co, cn = canonical(old), canonical(new)
    return co[1] == cn[1] and strip(co) == strip(cn)


def moved(before, after):
    """What of BEFORE's drawing AFTER no longer draws as it was — the arranged diagram's rule."""
    problems = []
    old, new = drawn(before), drawn(after)
    model, old_model = model_ids(after), model_ids(before)
    for ref, els in old.items():
        el = model.get(ref)
        if el is None:
            continue   # taken out of the model; a drawing of it left behind is a problem of its own
        if local(el.tag) in ("sequenceFlow", "messageFlow", "association", "dataInputAssociation",
                             "dataOutputAssociation"):
            prev = old_model.get(ref)
            if prev is not None and (prev.get("sourceRef"), prev.get("targetRef")) != (
                    el.get("sourceRef"), el.get("targetRef")):
                continue   # its ends changed: the line may be drawn anew
        now = new.get(ref, [])
        if [json.dumps(canonical(e), sort_keys=True) for e in els] == [
                json.dumps(canonical(e), sort_keys=True) for e in now]:
            continue
        if local(el.tag) in GROWS and len(els) == 1 and len(now) == 1 and _grew_only(els[0], now[0]):
            continue
        if now:
            problems.append("%s is no longer drawn as it was — a shape or line already there stays where it is"
                            % label(el))
        else:
            problems.append("%s is no longer drawn — its shape or line was taken out" % label(el))
    return problems


# --- the two tools ---------------------------------------------------------------------------------

def lint(path):
    """bpmnlint's exit and its report, the file named by its own name; warnings pass, errors do not."""
    full = os.path.abspath(path)
    env = dict(os.environ, NO_COLOR="1", FORCE_COLOR="0")
    try:
        done = subprocess.run([BPMNLINT, "--config", LINT_CONFIG, full], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=TIMEOUT, env=env, check=False)
    except subprocess.TimeoutExpired:
        return 1, "bpmnlint did not finish within %d s" % TIMEOUT
    return done.returncode, done.stdout.decode("utf-8", "replace").replace(full, os.path.basename(path)).strip()


def layout(src, dst):
    try:
        done = subprocess.run([BPMN_AUTO_LAYOUT, src, "--output", dst], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return ["bpmn-auto-layout did not finish within %d s" % TIMEOUT]
    said = (done.stderr.decode("utf-8", "replace") + done.stdout.decode("utf-8", "replace")).strip()
    if done.returncode != 0:
        return ["bpmn-auto-layout failed (exit %d): %s" % (done.returncode, said[-600:])]
    if said:   # its warnings are JSON lines on stderr; a layout that warned is not taken
        return ["bpmn-auto-layout warned: " + line for line in said.splitlines()[:20]]
    return []


# --- the mark ----------------------------------------------------------------------------------------

ROOT_TAG = re.compile(r"<(?:[A-Za-z_][\w.-]*:)?definitions(?:\s+[^\s=/>]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*>")
ATTR = re.compile(r"\s+([^\s=/>]+)\s*=\s*(\"[^\"]*\"|'[^']*')")
PROLOG = re.compile(r"(?:\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>]*>)*", re.S)


def with_mark(data, value):
    """The file's bytes with the mark set on its root element — its namespace declared after the
    others and the attribute last, where the layout's serializer writes them, so a second layout of
    the room's own diagram gives the same bytes. Nothing else of the file changes."""
    text = data.decode("utf-8")
    tag = ROOT_TAG.match(text, PROLOG.match(text).end())
    if tag is None:
        raise Unreadable("the root element's start tag could not be found to mark")
    attrs = ATTR.findall(tag.group(0))
    prefix = next((k.split(":", 1)[1] for k, v in attrs if k.startswith("xmlns:") and v[1:-1] == MARK_NS), None)
    kept = [(k, v) for k, v in attrs if not (prefix and k == prefix + ":layout")]
    if prefix is None:
        prefix = "oai"
        last_ns = max((i for i, (k, _) in enumerate(kept) if k.startswith("xmlns")), default=-1)
        kept.insert(last_ns + 1, ("xmlns:oai", '"%s"' % MARK_NS))
    kept.append((prefix + ":layout", '"%s"' % value))
    name = re.match(r"<([^\s>]+)", tag.group(0)).group(1)
    start = "<%s%s>" % (name, "".join(" %s=%s" % (k, v) for k, v in kept))
    return (text[:tag.start()] + start + text[tag.end():]).encode("utf-8")


# --- the commands --------------------------------------------------------------------------------------

def say(lines):
    print("\n".join(lines))


def cmd_layout(path):
    data, root = read(path)
    owner = whose(root)
    if owner == "person":
        reason = ("it has no layout mark" if root.get(MARK) is None
                  else "it changed since bpmn-layout drew it")
        say(["bpmn-layout: %s not laid out — its drawing was arranged by hand (%s), and a diagram a person "
             "arranged is never laid out again. To change it: copy it first, change the model, give each new "
             "element a shape or line of your own and move none already there, then run "
             "`bpmn-check %s --against <the copy>`." % (path, reason, path)])
        return 3
    problems = model_problems(root)
    if problems:
        say(["bpmn-layout: %s not laid out — %d problem(s) in its model; the file is unchanged:" % (path, len(problems))]
            + ["  - " + p for p in problems])
        return 1
    with tempfile.TemporaryDirectory(prefix="bpmn-layout-") as tmp:
        out = os.path.join(tmp, os.path.basename(path))
        problems = layout(path, out)
        if problems:
            say(["bpmn-layout: %s not laid out; the file is unchanged:" % path] + ["  - " + p for p in problems])
            return 1
        rc, text = lint(out)
        if rc != 0:
            say(["bpmn-layout: %s not laid out — bpmnlint refused the layout; the file is unchanged:" % path, text])
            return 1
        laid, laid_root = read(out)
        marked = with_mark(laid, fingerprint(laid_root))
        if whose(ET.fromstring(marked)) != "room":
            raise Unreadable("the mark did not hold on the laid-out file")
        side = os.path.join(os.path.dirname(os.path.abspath(path)), ".%s.bpmn-layout" % os.path.basename(path))
        try:
            with open(side, "wb") as fh:
                fh.write(marked)
            os.replace(side, path)
        finally:
            if os.path.exists(side):
                os.unlink(side)
    shapes = sum(1 for els in drawn(laid_root).values() for el in els if local(el.tag) == "BPMNShape")
    lines = sum(1 for els in drawn(laid_root).values() for el in els if local(el.tag) == "BPMNEdge")
    say(["bpmn-layout: %s laid out — %d shapes and %d lines drawn, bpmnlint passed it." % (path, shapes, lines)]
        + ([text] if text else []))
    return 0


def cmd_check(path, against=None):
    data, root = read(path)
    problems = model_problems(root)
    if against is not None:
        _, before = read(against)
        problems += moved(before, root)
    rc, text = lint(path)
    owner = whose(root)
    note = {"none": "it has no drawing yet — bpmn-layout draws it",
            "room": "its drawing is the one bpmn-layout made",
            "person": "its drawing was arranged by hand — bpmn-layout refuses it"}[owner]
    if problems or rc != 0:
        say(["bpmn-check: %s has problems (%s):" % (path, note)] + ["  - " + p for p in problems]
            + ([text] if rc != 0 else []))
        return 1
    say(["bpmn-check: %s passed (%s)." % (path, note)] + ([text] if text else []))
    return 0


USAGE = ("usage: bpmn-layout FILE.bpmn\n"
         "       bpmn-check FILE.bpmn [--against COPY.bpmn]")


def main(argv):
    name = os.path.basename(argv[0])
    args = argv[1:]
    try:
        if name == "bpmn-layout" and len(args) == 1 and not args[0].startswith("-"):
            return cmd_layout(args[0])
        if name == "bpmn-check" and len(args) == 1 and not args[0].startswith("-"):
            return cmd_check(args[0])
        if name == "bpmn-check" and len(args) == 3 and args[1] == "--against":
            return cmd_check(args[0], args[2])
    except Unreadable as exc:
        print("%s: %s" % (name, exc), file=sys.stderr)
        return 2
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
