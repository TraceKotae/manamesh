"""checks.obsidianai-bpmn: the box's BPMN commands as built, on the tools the press moves.

BPMN_TOOLS names the built ./bpmn_tools.py — its two tools and the lint configuration filled in by
their store paths — and BPMN_BIN the folder holding `bpmn-layout` and `bpmn-check`. Every branch of the
commands is fired here once: the real tools for what they do, stand-ins for a layout that crashes,
warns or leaves a shape undrawn, which the real one does not do to a model the rules let through.
"""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import xml.etree.ElementTree as ET

TOOLS = os.environ["BPMN_TOOLS"]
BIN = os.environ["BPMN_BIN"]

spec = importlib.util.spec_from_file_location("bpmn_tools", TOOLS)
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)

HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" id="D" '
        'targetNamespace="urn:example">\n')

FLAT = HEAD + textwrap.dedent("""\
  <bpmn:process id="P" isExecutable="false">
    <bpmn:startEvent id="Start" name="Need arises"><bpmn:outgoing>F1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:task id="Do" name="Do the thing"><bpmn:incoming>F1</bpmn:incoming><bpmn:outgoing>F2</bpmn:outgoing></bpmn:task>
    <bpmn:endEvent id="End" name="Done"><bpmn:incoming>F2</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Do" />
    <bpmn:sequenceFlow id="F2" sourceRef="Do" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>
""")

# A pool with two lanes, the shape of a process-book diagram.
POOL = HEAD + textwrap.dedent("""\
  <bpmn:collaboration id="C"><bpmn:participant id="Firm" name="Firm" processRef="P" /></bpmn:collaboration>
  <bpmn:process id="P" isExecutable="false">
    <bpmn:laneSet id="LS">
      <bpmn:lane id="HR" name="HR"><bpmn:flowNodeRef>Start</bpmn:flowNodeRef><bpmn:flowNodeRef>Check</bpmn:flowNodeRef></bpmn:lane>
      <bpmn:lane id="Boss" name="Boss"><bpmn:flowNodeRef>Approve</bpmn:flowNodeRef><bpmn:flowNodeRef>End</bpmn:flowNodeRef></bpmn:lane>
    </bpmn:laneSet>
    <bpmn:startEvent id="Start" name="Application in"><bpmn:outgoing>F1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:task id="Check" name="Check it"><bpmn:incoming>F1</bpmn:incoming><bpmn:outgoing>F2</bpmn:outgoing></bpmn:task>
    <bpmn:task id="Approve" name="Approve it"><bpmn:incoming>F2</bpmn:incoming><bpmn:outgoing>F3</bpmn:outgoing></bpmn:task>
    <bpmn:endEvent id="End" name="Hired"><bpmn:incoming>F3</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Check" />
    <bpmn:sequenceFlow id="F2" sourceRef="Check" targetRef="Approve" />
    <bpmn:sequenceFlow id="F3" sourceRef="Approve" targetRef="End" />
  </bpmn:process>
</bpmn:definitions>
""")

# Lanes inside a lane, a step named by its lane and the one around it (as Obsidian's editor writes it),
# and a boundary event, which is drawn on its step whichever lane names it.
NESTED = HEAD + textwrap.dedent("""\
  <bpmn:collaboration id="C"><bpmn:participant id="Firm" name="Firm" processRef="P" /></bpmn:collaboration>
  <bpmn:process id="P" isExecutable="false">
    <bpmn:laneSet id="LS">
      <bpmn:lane id="HR" name="HR"><bpmn:flowNodeRef>Start</bpmn:flowNodeRef><bpmn:flowNodeRef>Check</bpmn:flowNodeRef></bpmn:lane>
      <bpmn:lane id="Mgmt" name="Management">
        <bpmn:flowNodeRef>Approve</bpmn:flowNodeRef><bpmn:flowNodeRef>End</bpmn:flowNodeRef><bpmn:flowNodeRef>Gone</bpmn:flowNodeRef>
        <bpmn:childLaneSet id="CLS">
          <bpmn:lane id="Boss" name="Boss"><bpmn:flowNodeRef>Approve</bpmn:flowNodeRef></bpmn:lane>
          <bpmn:lane id="Office" name="Office"><bpmn:flowNodeRef>End</bpmn:flowNodeRef><bpmn:flowNodeRef>Gone</bpmn:flowNodeRef></bpmn:lane>
        </bpmn:childLaneSet>
      </bpmn:lane>
    </bpmn:laneSet>
    <bpmn:startEvent id="Start" name="Application in"><bpmn:outgoing>F1</bpmn:outgoing></bpmn:startEvent>
    <bpmn:task id="Check" name="Check it"><bpmn:incoming>F1</bpmn:incoming><bpmn:outgoing>F2</bpmn:outgoing></bpmn:task>
    <bpmn:task id="Approve" name="Approve it"><bpmn:incoming>F2</bpmn:incoming><bpmn:outgoing>F3</bpmn:outgoing></bpmn:task>
    <bpmn:boundaryEvent id="Late" name="Too late" attachedToRef="Approve">
      <bpmn:outgoing>F4</bpmn:outgoing><bpmn:timerEventDefinition id="TD" />
    </bpmn:boundaryEvent>
    <bpmn:endEvent id="End" name="Hired"><bpmn:incoming>F3</bpmn:incoming></bpmn:endEvent>
    <bpmn:endEvent id="Gone" name="Gone"><bpmn:incoming>F4</bpmn:incoming></bpmn:endEvent>
    <bpmn:sequenceFlow id="F1" sourceRef="Start" targetRef="Check" />
    <bpmn:sequenceFlow id="F2" sourceRef="Check" targetRef="Approve" />
    <bpmn:sequenceFlow id="F3" sourceRef="Approve" targetRef="End" />
    <bpmn:sequenceFlow id="F4" sourceRef="Late" targetRef="Gone" />
  </bpmn:process>
</bpmn:definitions>
""")

NS = {"bpmn": bt.MODEL, "bpmndi": bt.BPMNDI, "dc": "http://www.omg.org/spec/DD/20100524/DC",
      "di": "http://www.omg.org/spec/DD/20100524/DI", "oai": bt.MARK_NS}
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)


def run(cmd, *args, cwd):
    done = subprocess.run([os.path.join(BIN, cmd), *args], cwd=cwd, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=False)
    return done.returncode, done.stdout.decode()


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def read(self, name):
        with open(os.path.join(self.dir, name), "rb") as fh:
            return fh.read()

    def laid(self, name, text):
        self.write(name, text)
        rc, out = run("bpmn-layout", name, cwd=self.dir)
        self.assertEqual(rc, 0, out)
        return ET.fromstring(self.read(name))

    def no_leftovers(self):
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith(".bpmn-layout")], [])


class Layout(Case):
    def test_draws_every_element_and_marks_it_the_rooms(self):
        root = self.laid("flat.bpmn", FLAT)
        drawn = bt.drawn(root)
        self.assertEqual(sorted(drawn), ["Do", "End", "F1", "F2", "Start"])
        self.assertEqual(root.get(bt.MARK), bt.fingerprint(root))
        self.assertEqual(bt.whose(root), "room")
        rc, out = run("bpmn-check", "flat.bpmn", cwd=self.dir)
        self.assertEqual(rc, 0, out)
        self.assertIn("the one bpmn-layout made", out)
        self.no_leftovers()

    def test_a_second_layout_gives_the_same_bytes(self):
        self.laid("flat.bpmn", FLAT)
        first = self.read("flat.bpmn")
        rc, out = run("bpmn-layout", "flat.bpmn", cwd=self.dir)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.read("flat.bpmn"), first)

    def test_a_pool_with_lanes_lays_out_and_passes(self):
        root = self.laid("pool.bpmn", POOL)
        self.assertIn("Firm", bt.drawn(root))
        self.assertIn("Boss", bt.drawn(root))

    def test_nested_lanes_and_a_boundary_event_pass(self):
        root = self.laid("nested.bpmn", NESTED)
        self.assertIn("Late", bt.drawn(root))
        self.assertIn("Office", bt.drawn(root))


class ArrangedByHand(Case):
    def refused_untouched(self, name, text):
        self.write(name, text)
        before = self.read(name)
        rc, out = run("bpmn-layout", name, cwd=self.dir)
        self.assertEqual(rc, 3, out)
        self.assertIn("arranged by hand", out)
        self.assertEqual(self.read(name), before)
        self.no_leftovers()
        return out

    def test_a_moved_shape_makes_it_a_persons(self):
        root = self.laid("flat.bpmn", FLAT)
        shape = next(el for el in bt.drawn(root)["Do"])
        bounds = shape.find("dc:Bounds", NS)
        bounds.set("x", str(float(bounds.get("x")) + 40))
        out = self.refused_untouched("flat.bpmn", ET.tostring(root, encoding="unicode"))
        self.assertIn("changed since bpmn-layout drew it", out)

    def test_a_drawing_without_the_mark_is_a_persons(self):
        root = self.laid("flat.bpmn", FLAT)
        del root.attrib[bt.MARK]
        out = self.refused_untouched("flat.bpmn", ET.tostring(root, encoding="unicode"))
        self.assertIn("no layout mark", out)

    def test_a_colour_makes_it_a_persons(self):
        root = self.laid("flat.bpmn", FLAT)
        next(el for el in bt.drawn(root)["Do"]).set("{http://bpmn.io/schema/bpmn/biocolor/1.0}fill", "#ffcc00")
        self.refused_untouched("flat.bpmn", ET.tostring(root, encoding="unicode"))

    def test_entries_saved_in_another_order_stay_the_rooms(self):
        root = self.laid("pool.bpmn", POOL)
        plane = root.find(".//bpmndi:BPMNPlane", NS)
        entries = list(plane)
        for el in entries:
            plane.remove(el)
            el.set("id", el.get("id") + "_saved")   # a tool that renames the drawing's ids moves nothing
        for el in reversed(entries):
            plane.append(el)
        self.write("pool.bpmn", ET.tostring(root, encoding="unicode"))
        self.assertEqual(bt.whose(ET.fromstring(self.read("pool.bpmn"))), "room")
        rc, out = run("bpmn-layout", "pool.bpmn", cwd=self.dir)
        self.assertEqual(rc, 0, out)


class ModelRules(Case):
    def refused(self, text, *words):
        self.write("x.bpmn", text)
        before = self.read("x.bpmn")
        rc, out = run("bpmn-layout", "x.bpmn", cwd=self.dir)
        self.assertEqual(rc, 1, out)
        for word in words:
            self.assertIn(word, out)
        self.assertEqual(self.read("x.bpmn"), before)
        rc, out = run("bpmn-check", "x.bpmn", cwd=self.dir)
        self.assertEqual(rc, 1, out)
        return out

    def test_a_step_in_no_lane(self):
        self.refused(POOL.replace("<bpmn:flowNodeRef>Check</bpmn:flowNodeRef>", ""),
                     'step "Check it" (Check) is in no lane')

    def test_a_step_in_two_lanes(self):
        self.refused(POOL.replace('<bpmn:flowNodeRef>End</bpmn:flowNodeRef>',
                                  '<bpmn:flowNodeRef>End</bpmn:flowNodeRef><bpmn:flowNodeRef>Check</bpmn:flowNodeRef>'),
                     "is in 2 lanes")

    def test_a_lane_naming_no_step(self):
        self.refused(POOL.replace("<bpmn:flowNodeRef>End</bpmn:flowNodeRef>",
                                  "<bpmn:flowNodeRef>End</bpmn:flowNodeRef><bpmn:flowNodeRef>Nope</bpmn:flowNodeRef>"),
                     "names Nope, which is no step")

    def test_a_process_in_no_pool(self):
        other = ('<bpmn:process id="Q" isExecutable="false"><bpmn:startEvent id="QS" name="q">'
                 '<bpmn:outgoing>QF</bpmn:outgoing></bpmn:startEvent><bpmn:endEvent id="QE" name="qe">'
                 '<bpmn:incoming>QF</bpmn:incoming></bpmn:endEvent><bpmn:sequenceFlow id="QF" sourceRef="QS" '
                 'targetRef="QE" /></bpmn:process>\n</bpmn:definitions>')
        self.refused(FLAT.replace("</bpmn:definitions>", other), "process P sits in no pool",
                     "process Q sits in no pool")

    def test_a_flow_not_named_at_its_ends(self):
        self.refused(FLAT.replace("<bpmn:incoming>F2</bpmn:incoming>", ""),
                     'does not list flow F2 as <bpmn:incoming>')

    def test_a_flow_to_a_step_not_there(self):
        self.refused(FLAT.replace('targetRef="End"', 'targetRef="Nowhere"'), "targetRef Nowhere is not in the model")

    def test_a_flow_aimed_at_one_of_the_drawing_s_ids(self):
        root = self.laid("flat.bpmn", FLAT)
        root.find("bpmn:process/bpmn:sequenceFlow[@id='F2']", NS).set("targetRef", bt.drawn(root)["End"][0].get("id"))
        self.refused(ET.tostring(root, encoding="unicode"), "its targetRef BPMNShape_End is not in the model")

    def test_a_drawing_of_what_the_model_lacks(self):
        root = self.laid("flat.bpmn", FLAT)
        process = root.find("bpmn:process", NS)
        for el in list(process):
            if el.get("id") == "F2":
                process.remove(el)
        out = self.refused(ET.tostring(root, encoding="unicode"), "draws F2, which the model does not have")
        self.assertTrue(out)


class TheTools(Case):
    """The layout tool's three ways of not giving a sound drawing, each through a stand-in."""

    def stand_in(self, body):
        path = os.path.join(self.dir, "stand-in")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!%s\n%s" % (sys.executable, textwrap.dedent(body)))
        os.chmod(path, 0o755)
        return path

    def layout_with(self, tool):
        path = self.write("flat.bpmn", FLAT)
        before = self.read("flat.bpmn")
        real = bt.BPMN_AUTO_LAYOUT
        bt.BPMN_AUTO_LAYOUT = tool
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                rc = bt.main(["bpmn-layout", path])
        finally:
            bt.BPMN_AUTO_LAYOUT = real
        self.assertEqual(rc, 1, out.getvalue())
        self.assertEqual(self.read("flat.bpmn"), before)
        self.no_leftovers()
        return out.getvalue()

    def test_a_layout_that_fails(self):
        out = self.layout_with(self.stand_in("""\
            import sys
            print("TypeError: Cannot read properties of undefined", file=sys.stderr)
            sys.exit(1)
        """))
        self.assertIn("bpmn-auto-layout failed (exit 1)", out)

    def test_a_layout_that_warns(self):
        out = self.layout_with(self.stand_in("""\
            import shutil, sys
            shutil.copyfile(sys.argv[1], sys.argv[3])
            print('{"type": "warning", "code": "DI_NOT_CREATED"}', file=sys.stderr)
        """))
        self.assertIn("bpmn-auto-layout warned", out)

    def test_a_layout_that_leaves_a_shape_undrawn_is_refused_by_the_linter(self):
        out = self.layout_with(self.stand_in("""\
            import re, subprocess, sys
            subprocess.run([%r, sys.argv[1], "--output", sys.argv[3]], check=True)
            text = open(sys.argv[3]).read()
            text = re.sub(r'<bpmndi:BPMNShape id="[^"]*" bpmnElement="Do">.*?</bpmndi:BPMNShape>', "", text, flags=re.S)
            open(sys.argv[3], "w").write(text)
        """ % bt.BPMN_AUTO_LAYOUT))
        self.assertIn("bpmnlint refused the layout", out)
        self.assertIn("no-bpmndi", out)


class Against(Case):
    """bpmn-check --against: the room adds to a diagram a person arranged, and moves none of it."""

    def arranged(self):
        """The pool diagram laid out, then one shape nudged by a person: theirs from then on."""
        root = self.laid("pool.bpmn", POOL)
        b = self.bounds(root, "Check")
        b.set("y", str(float(b.get("y")) + 10))
        self.write("pool.bpmn", ET.tostring(root, encoding="unicode"))
        self.write("copy.bpmn", ET.tostring(root, encoding="unicode"))
        self.assertEqual(bt.whose(root), "person")
        return root

    @staticmethod
    def bounds(root, ref):
        return bt.drawn(root)[ref][0].find("dc:Bounds", NS)

    @staticmethod
    def line(plane, fid, a, b):
        edge = ET.SubElement(plane, "{%s}BPMNEdge" % bt.BPMNDI, {"id": fid + "_di", "bpmnElement": fid})
        for box, side in ((a, 1), (b, 0)):
            ET.SubElement(edge, "{%s}waypoint" % NS["di"], {
                "x": str(float(box.get("x")) + side * float(box.get("width"))),
                "y": str(float(box.get("y")) + float(box.get("height")) / 2)})

    def add_a_step(self, root):
        """Sign between Approve and End: in the Boss lane, right of End, the pool and its lanes grown to
        fit, the flow into End re-aimed at Sign and drawn anew, and a new flow from Sign to End."""
        m = lambda tag: "{%s}%s" % (bt.MODEL, tag)   # noqa: E731
        process = root.find("bpmn:process", NS)
        task = ET.SubElement(process, m("task"), {"id": "Sign", "name": "Sign the contract"})
        ET.SubElement(task, m("incoming")).text = "F3"
        ET.SubElement(task, m("outgoing")).text = "F5"
        process.find("bpmn:sequenceFlow[@id='F3']", NS).set("targetRef", "Sign")
        process.find("bpmn:endEvent[@id='End']/bpmn:incoming", NS).text = "F5"
        ET.SubElement(process, m("sequenceFlow"), {"id": "F5", "sourceRef": "Sign", "targetRef": "End"})
        ET.SubElement(process.find("bpmn:laneSet/bpmn:lane[@id='Boss']", NS), m("flowNodeRef")).text = "Sign"
        plane = root.find(".//bpmndi:BPMNPlane", NS)
        end = self.bounds(root, "End")
        shape = ET.SubElement(plane, "{%s}BPMNShape" % bt.BPMNDI, {"id": "Sign_di", "bpmnElement": "Sign"})
        sign = ET.SubElement(shape, "{%s}Bounds" % NS["dc"], {
            "x": str(float(end.get("x")) + float(end.get("width")) + 100),
            "y": str(float(end.get("y")) + float(end.get("height")) / 2 - 40), "width": "100", "height": "80"})
        for ref in ("Firm", "HR", "Boss"):
            b = self.bounds(root, ref)
            b.set("width", str(float(b.get("width")) + 300))
        plane.remove(bt.drawn(root)["F3"][0])
        self.line(plane, "F3", self.bounds(root, "Approve"), sign)
        self.line(plane, "F5", sign, end)
        return root

    def test_a_step_added_moving_nothing_passes(self):
        before = self.arranged()
        after = self.add_a_step(ET.fromstring(ET.tostring(before)))
        self.assertEqual(bt.moved(before, after), [])
        self.write("pool.bpmn", ET.tostring(after, encoding="unicode"))
        rc, out = run("bpmn-check", "pool.bpmn", "--against", "copy.bpmn", cwd=self.dir)
        self.assertEqual(rc, 0, out)
        self.assertIn("arranged by hand", out)

    def test_moving_a_shape_already_there_fails(self):
        before = self.arranged()
        after = self.add_a_step(ET.fromstring(ET.tostring(before)))
        b = self.bounds(after, "End")
        b.set("x", str(float(b.get("x")) + 5))
        problems = bt.moved(before, after)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('"Hired" (End) is no longer drawn as it was', problems[0])
        self.write("pool.bpmn", ET.tostring(after, encoding="unicode"))
        rc, out = run("bpmn-check", "pool.bpmn", "--against", "copy.bpmn", cwd=self.dir)
        self.assertEqual(rc, 1, out)
        self.assertIn('"Hired" (End)', out)

    def test_a_label_moved_is_a_move(self):
        before = self.arranged()
        after = ET.fromstring(ET.tostring(before))
        label = bt.drawn(after)["End"][0].find("bpmndi:BPMNLabel/dc:Bounds", NS)
        label.set("y", str(float(label.get("y")) + 20))
        self.assertEqual(len(bt.moved(before, after)), 1)

    def test_a_pool_that_grows_passes_and_one_that_moves_fails(self):
        before = self.arranged()
        after = ET.fromstring(ET.tostring(before))
        b = self.bounds(after, "Firm")
        b.set("height", str(float(b.get("height")) + 200))
        self.assertEqual(bt.moved(before, after), [])
        b.set("width", str(float(b.get("width")) - 1))
        self.assertEqual(len(bt.moved(before, after)), 1)   # shrunk is not grown
        b.set("width", str(float(self.bounds(before, "Firm").get("width"))))
        b.set("x", str(float(b.get("x")) - 10))
        self.assertEqual(len(bt.moved(before, after)), 1)

    def test_a_line_whose_ends_changed_may_be_drawn_anew_and_no_other(self):
        before = self.arranged()
        after = ET.fromstring(ET.tostring(before))
        for wp in bt.drawn(after)["F2"][0].findall("di:waypoint", NS):
            wp.set("y", str(float(wp.get("y")) + 50))
        self.assertEqual(len(bt.moved(before, after)), 1)
        after.find("bpmn:process/bpmn:sequenceFlow[@id='F2']", NS).set("targetRef", "End")
        self.assertEqual(bt.moved(before, after), [])

    def test_a_shape_taken_out_with_its_element_passes_and_alone_does_not(self):
        before = self.arranged()
        after = ET.fromstring(ET.tostring(before))
        plane = after.find(".//bpmndi:BPMNPlane", NS)
        plane.remove(bt.drawn(after)["Approve"][0])
        self.assertEqual(len(bt.moved(before, after)), 1)
        process = after.find("bpmn:process", NS)
        process.remove(process.find("bpmn:task[@id='Approve']", NS))
        self.assertEqual(bt.moved(before, after), [])


class Unreadable(Case):
    def test_broken_xml(self):
        self.write("x.bpmn", FLAT[:-30])
        rc, out = run("bpmn-layout", "x.bpmn", cwd=self.dir)
        self.assertEqual(rc, 2, out)
        self.assertIn("not well-formed XML", out)

    def test_not_bpmn(self):
        self.write("x.bpmn", "<?xml version='1.0'?><svg xmlns='http://www.w3.org/2000/svg'/>")
        rc, out = run("bpmn-check", "x.bpmn", cwd=self.dir)
        self.assertEqual(rc, 2, out)
        self.assertIn("holds no BPMN 2.0 definitions", out)

    def test_no_file_and_usage(self):
        rc, out = run("bpmn-layout", "missing.bpmn", cwd=self.dir)
        self.assertEqual(rc, 2, out)
        for args in ((), ("a", "b"), ("--help",), ("x.bpmn", "--against")):
            rc, out = run("bpmn-check", *args, cwd=self.dir)
            self.assertEqual(rc, 2, out)
            self.assertIn("usage:", out)


if __name__ == "__main__":
    unittest.main()
