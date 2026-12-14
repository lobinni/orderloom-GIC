"""Write-lifecycle tests: authorization, revisions, bindings, tickets, limits."""
import json
import unittest

from host import A, gl, m, tx

D = [
    {"key": "threads", "description": "Number of parallel weave threads.", "min": 0, "max": 3},
    {"key": "tension", "description": "Thread tension level.", "min": 0, "max": 2},
    {"key": "dye", "description": "Dye batch flag, zero off and one on.", "min": 0, "max": 1},
]
DOMAIN = m.pack(D)
INITIAL = "[0,0,0]"


def op(kind="SET", target="threads", value=1, source=""):
    return {"op": kind, "target": target, "value": value, "source": source}


def decision(program, status="KNOWN", quote="Set threads to 1."):
    return {"status": status, "program": program, "quote": quote}


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        gl.message.sender_address = A[0]
        self.c = m.OrderLoom()
        self.c.spaces = {}
        self.c.ids = []
        self.sid = self.c.create_space("loom-lab", DOMAIN, INITIAL)
        self.original_compile = m.compile_program
        self.original_prompt = gl.nondet.exec_prompt
        self.original_run = gl.vm.run_nondet_unsafe

    def tearDown(self):
        m.compile_program = self.original_compile
        gl.nondet.exec_prompt = self.original_prompt
        gl.vm.run_nondet_unsafe = self.original_run

    def space(self):
        return json.loads(self.c.get_space(self.sid))

    def call(self, method, *args, actor=0, revision=None):
        rev = self.space()["revision"] if revision is None else revision
        return tx(self.c, actor, method, self.sid, rev, *args)

    def register(self, ref, program, status="KNOWN"):
        instruction = "Apply the %s configuration edit." % ref
        m.compile_program = lambda data: decision(program, status, instruction)
        return self.call("register_change", ref, instruction)

    def analyze(self, ref, changes):
        self.call("analyze_plan", ref, m.pack(changes))
        return self.space()["plans"][ref]

    # ---- happy path

    def test_space_is_created_and_listed(self):
        self.assertEqual(self.space()["current"], [0, 0, 0])
        self.assertEqual(self.space()["owner"], A[0].lower())
        self.assertEqual(json.loads(self.c.list_spaces()), [self.sid])
        protocol = json.loads(self.c.get_protocol())
        self.assertEqual(protocol["version"], "orderloom-1")
        self.assertEqual(protocol["operations"], ["SET", "ADD", "MUL", "COPY", "SWAP"])
        self.assertEqual(protocol["plan_size"], [2, 3])

    def test_confluent_plan_executes_once_and_records_the_order(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        self.register("set-dye", [op("SET", target="dye", value=1)])
        plan = self.analyze("flat", ["set-tension", "set-dye"])
        self.assertEqual(plan["proof"]["status"], "TOTAL_CONFLUENT")
        self.call("execute_plan", "flat", plan["binding"], m.pack(["set-dye", "set-tension"]))
        after = self.space()
        self.assertEqual(after["current"], [0, 2, 1])
        self.assertEqual(after["revision"], 4)
        self.assertTrue(after["plans"]["flat"]["consumed"])
        self.assertEqual(len(after["executions"]), 1)
        event = after["executions"][0]
        self.assertEqual(event["order"], ["set-dye", "set-tension"])
        self.assertEqual(event["before"], [0, 0, 0])
        self.assertEqual(event["after"], [0, 2, 1])
        self.assertEqual(event["actor"], A[0].lower())
        self.assertEqual(event["revision"], 4)
        self.assertEqual(event["at"], 1769904000)
        with self.assertRaisesRegex(Exception, "PLAN_CONSUMED"):
            self.call("execute_plan", "flat", plan["binding"], m.pack(["set-tension", "set-dye"]))

    # ---- authorization and freshness

    def test_outsider_cannot_touch_the_space(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        with self.assertRaisesRegex(Exception, "OWNER_ONLY"):
            tx(self.c, 1, "register_change", self.sid, self.space()["revision"], "other", "Apply other edit.")
        with self.assertRaisesRegex(Exception, "OWNER_ONLY"):
            tx(self.c, 1, "analyze_plan", self.sid, self.space()["revision"], "plan-x", m.pack(["aa", "bb"]))
        with self.assertRaisesRegex(Exception, "OWNER_ONLY"):
            tx(self.c, 1, "execute_plan", self.sid, self.space()["revision"], "plan-x", "0" * 64, "[]")

    def test_stale_revision_is_refused(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        with self.assertRaisesRegex(Exception, "STALE_REVISION"):
            tx(self.c, 0, "register_change", self.sid, 0, "stale-edit", "Apply stale edit.")

    # ---- binding, safety and atomicity of rejection

    def test_binding_must_match(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        self.register("set-dye", [op("SET", target="dye", value=1)])
        plan = self.analyze("flat", ["set-tension", "set-dye"])
        with self.assertRaisesRegex(Exception, "PLAN_BINDING"):
            self.call("execute_plan", "flat", "0" * 64, m.pack(["set-tension", "set-dye"]))

    def test_conflicting_plan_cannot_execute(self):
        self.register("race-a", [op(value=3)])
        self.register("race-b", [op("ADD", value=1)])
        plan = self.analyze("race", ["race-a", "race-b"])
        self.assertEqual(plan["proof"]["status"], "CONFLICT")
        with self.assertRaisesRegex(Exception, "UNSAFE_ORDER"):
            self.call("execute_plan", "race", plan["binding"], m.pack(["race-a", "race-b"]))
        after = self.space()
        self.assertEqual(after["current"], [0, 0, 0])
        self.assertFalse(after["plans"]["race"]["consumed"])
        self.assertEqual(after["executions"], [])

    def test_partial_plan_can_still_reject_at_the_current_state(self):
        self.register("fill-threads", [op(value=3)])
        self.register("set-dye", [op("SET", target="dye", value=1)])
        fill = self.analyze("fill", ["fill-threads", "set-dye"])
        self.assertEqual(fill["proof"]["status"], "TOTAL_CONFLUENT")
        self.call("execute_plan", "fill", fill["binding"], m.pack(["fill-threads", "set-dye"]))
        self.register("bump-threads", [op("ADD", value=1)])
        self.register("bump-tension", [op("ADD", target="tension", value=1)])
        bump = self.analyze("bump", ["bump-threads", "bump-tension"])
        self.assertEqual(bump["proof"]["status"], "PARTIAL_CONFLUENT")
        with self.assertRaisesRegex(Exception, "CURRENT_STATE_REJECTED"):
            self.call("execute_plan", "bump", bump["binding"], m.pack(["bump-threads", "bump-tension"]))
        after = self.space()
        self.assertFalse(after["plans"]["bump"]["consumed"])
        self.assertEqual(after["current"], [3, 0, 1])
        self.assertEqual(len(after["executions"]), 1)
        self.assertEqual(after["revision"], 7)

    def test_order_must_be_a_permutation_of_the_plan(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        self.register("set-dye", [op("SET", target="dye", value=1)])
        plan = self.analyze("flat", ["set-tension", "set-dye"])
        with self.assertRaisesRegex(Exception, "EXEC_ORDER"):
            self.call("execute_plan", "flat", plan["binding"], m.pack(["set-dye"]))
        with self.assertRaisesRegex(Exception, "EXEC_ORDER"):
            self.call("execute_plan", "flat", plan["binding"], m.pack(["set-dye", "set-dye"]))
        with self.assertRaisesRegex(Exception, "EXEC_ORDER"):
            self.call("execute_plan", "flat", plan["binding"], m.pack(["set-dye", "unknown-change"]))
        self.assertEqual(self.space()["current"], [0, 0, 0])

    # ---- registration rules

    def test_unknown_change_blocks_analysis(self):
        self.register("vague", [], status="UNKNOWN")
        self.register("set-dye", [op("SET", target="dye", value=1)])
        with self.assertRaisesRegex(Exception, "UNCOMPILED_CHANGE"):
            self.analyze("plan-one", ["vague", "set-dye"])

    def test_plan_shape_rules(self):
        self.register("alpha", [op()])
        self.register("beta", [op("SET", target="dye", value=1)])
        with self.assertRaisesRegex(Exception, "PLAN_SIZE"):
            self.analyze("plan-one", ["alpha"])
        with self.assertRaisesRegex(Exception, "PLAN_CHANGES"):
            self.analyze("plan-two", ["alpha", "alpha"])
        with self.assertRaisesRegex(Exception, "PLAN_CHANGES"):
            self.analyze("plan-three", ["alpha", "missing"])

    def test_duplicate_references_are_refused(self):
        self.register("alpha", [op()])
        with self.assertRaisesRegex(Exception, "CHANGE_EXISTS"):
            self.register("alpha", [op()])
        self.register("beta", [op("SET", target="dye", value=1)])
        self.analyze("plan-one", ["alpha", "beta"])
        with self.assertRaisesRegex(Exception, "PLAN_EXISTS"):
            self.analyze("plan-one", ["alpha", "beta"])

    def test_missing_space(self):
        with self.assertRaisesRegex(Exception, "SPACE_NOT_FOUND"):
            self.c.get_space("nobody:absent")

    # ---- domain rules

    def test_domain_limits(self):
        five = m.pack(D + [{"key": "beams", "description": "Beam count.", "min": 0, "max": 1},
                           {"key": "heddles", "description": "Heddle count.", "min": 0, "max": 1}])
        with self.assertRaisesRegex(Exception, "DIMENSION_COUNT"):
            self.c.create_space("too-many", five, "[0,0,0,0,0,0]")
        wide = m.pack([{"key": "threads", "description": "Number of parallel weave threads.",
                        "min": -100, "max": 107}])
        with self.assertRaisesRegex(Exception, "INTEGER_BOUNDS"):
            self.c.create_space("too-wide", wide, "[0]")
        huge = m.pack([{"key": "a-a1", "description": "First wide variable.", "min": 0, "max": 7},
                       {"key": "a-a2", "description": "Second wide variable.", "min": 0, "max": 7},
                       {"key": "a-a3", "description": "Third wide variable.", "min": 0, "max": 7},
                       {"key": "a-a4", "description": "Fourth wide variable.", "min": 0, "max": 7}])
        with self.assertRaisesRegex(Exception, "DOMAIN_BOUND"):
            self.c.create_space("too-big", huge, "[0,0,0,0]")

    def test_initial_state_must_fit_the_domain(self):
        with self.assertRaisesRegex(Exception, "INITIAL_SHAPE"):
            self.c.create_space("bad-shape", DOMAIN, "[0,0]")
        with self.assertRaisesRegex(Exception, "INTEGER_BOUNDS"):
            self.c.create_space("bad-value", DOMAIN, "[0,0,9]")
        with self.assertRaisesRegex(Exception, "REFERENCE"):
            self.c.create_space("Bad Reference!", DOMAIN, INITIAL)


if __name__ == "__main__":
    unittest.main()
