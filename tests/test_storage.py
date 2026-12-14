"""Storage-boundary tests for the space-size liveness guarantee.

The invariant under test:

    every successful write leaves the space readable and writable, and
    a write refused by the size boundary changes nothing at all.

`decode()` refuses any JSON string longer than JSON_LIMIT, so a stored space that
exceeds it becomes permanently unreadable — `get_space` and every later write
then fail with JSON_BOUNDS. These tests drive the real write path and cross the
boundary deliberately.
"""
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


def long_instruction(tag):
    """A 1000-character instruction that inflates to ~2x once JSON-encoded.

    This is the shape reported in the bug: quotes, backslashes and escaped
    newlines survive `text()` but expand when the record is packed.
    """
    core = (tag + " " + ('"\\n\t' * 400))[:1000]
    return core.strip().ljust(1000, "x")


class StorageBase(unittest.TestCase):
    def setUp(self):
        gl.message.sender_address = A[0]
        self.c = m.OrderLoom()
        self.c.spaces = {}
        self.c.ids = []
        self.sid = self.c.create_space("storage-lab", DOMAIN, INITIAL)
        self.original_compile = m.compile_program
        self.original_limit = m.JSON_LIMIT

    def tearDown(self):
        m.compile_program = self.original_compile
        m.JSON_LIMIT = self.original_limit

    def space(self):
        return json.loads(self.c.get_space(self.sid))

    def stored(self):
        return self.c.spaces[self.sid]

    def call(self, method, *args, actor=0):
        return tx(self.c, actor, method, self.sid, self.space()["revision"], *args)

    def register(self, ref, program, instruction=None):
        m.compile_program = lambda data, p=program: decision(p, quote=data["instruction"])
        return self.call("register_change", ref, instruction or ("Apply the %s edit." % ref))

    def assert_readable(self):
        """The stored record must survive decode() and expose a usable revision."""
        raw = self.stored()
        self.assertLessEqual(len(raw), m.JSON_LIMIT)
        space = self.c.get_space(self.sid)
        self.assertEqual(json.loads(space)["id"], self.sid)
        return json.loads(space)


class SuccessfulWritesStayReadable(StorageBase):
    def test_every_registration_keeps_the_space_within_the_boundary(self):
        for i in range(16):
            self.register("bulk-%02d" % i, [op()], long_instruction("bulk%02d" % i))
            space = self.assert_readable()
            self.assertEqual(len(space["changes"]), i + 1)
            self.assertEqual(space["revision"], i + 1)

    def test_documented_caps_are_reachable_in_one_space(self):
        """16 changes + 16 plans + 16 events must all fit under JSON_LIMIT."""
        # Four commuting SET programs, each four steps long, keep every plan
        # TOTAL_CONFLUENT so all of them can actually be executed.
        program = [op("SET", target="tension", value=2), op("SET", target="dye", value=1),
                   op("SET", target="threads", value=0), op("ADD", target="tension", value=0)]
        for i in range(16):
            self.register("bulk-%02d" % i, program, long_instruction("bulk%02d" % i))

        for i in range(16):
            refs = ["bulk-%02d" % (i % 16), "bulk-%02d" % ((i + 1) % 16),
                    "bulk-%02d" % ((i + 2) % 16)]
            self.call("analyze_plan", "plan-%02d" % i, json.dumps(refs))
            self.assert_readable()

        space = self.space()
        for name, plan in space["plans"].items():
            self.assertEqual(plan["proof"]["status"], "TOTAL_CONFLUENT", msg=name)

        for i in range(16):
            name = "plan-%02d" % i
            plan = self.space()["plans"][name]
            self.call("execute_plan", name, plan["binding"], json.dumps(plan["changes"]))
            self.assert_readable()

        space = self.assert_readable()
        self.assertEqual(len(space["changes"]), 16)
        self.assertEqual(len(space["plans"]), 16)
        self.assertEqual(len(space["executions"]), 16)
        self.assertTrue(all(p["consumed"] for p in space["plans"].values()))
        self.assertLessEqual(len(self.stored()), m.JSON_LIMIT)


class RefusedWritesChangeNothing(StorageBase):
    def test_registration_refused_at_the_boundary_keeps_the_prior_state(self):
        self.register("first-change", [op()], long_instruction("first"))
        snapshot = self.stored()
        before = self.space()

        # Measure what the next registration would cost, then roll back.
        self.register("second-change", [op("SET", target="dye", value=1)],
                      long_instruction("second"))
        delta = len(self.stored()) - len(snapshot)
        self.assertGreater(delta, 0)
        self.c.spaces[self.sid] = snapshot
        self.assertEqual(self.space(), before)

        # Place the boundary strictly between the current size and the next one.
        m.JSON_LIMIT = len(snapshot) + max(1, delta // 2)
        with self.assertRaisesRegex(Exception, "SPACE_TOO_LARGE"):
            self.register("second-change", [op("SET", target="dye", value=1)],
                          long_instruction("second"))

        m.JSON_LIMIT = self.original_limit
        self.assertEqual(self.stored(), snapshot, "storage must be byte-identical")
        after = self.assert_readable()
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["changes"], before["changes"])
        self.assertNotIn("second-change", after["changes"])

        # Still writable: the space accepts a smaller write afterwards.
        self.register("small-change", [op("SET", target="dye", value=1)], "Set dye to 1.")
        self.assertIn("small-change", self.space()["changes"])

    def test_execution_refused_at_the_boundary_keeps_ticket_state_and_current(self):
        self.register("set-tension", [op("SET", target="tension", value=2)])
        self.register("set-dye", [op("SET", target="dye", value=1)])
        self.call("analyze_plan", "flat", json.dumps(["set-tension", "set-dye"]))
        plan = self.space()["plans"]["flat"]
        self.assertEqual(plan["proof"]["status"], "TOTAL_CONFLUENT")

        snapshot = self.stored()
        before = self.space()

        self.call("execute_plan", "flat", plan["binding"], json.dumps(plan["changes"]))
        delta = len(self.stored()) - len(snapshot)
        self.assertGreater(delta, 0)
        self.c.spaces[self.sid] = snapshot
        self.assertEqual(self.space(), before)

        m.JSON_LIMIT = len(snapshot) + max(1, delta // 2)
        with self.assertRaisesRegex(Exception, "SPACE_TOO_LARGE"):
            self.call("execute_plan", "flat", plan["binding"], json.dumps(plan["changes"]))

        m.JSON_LIMIT = self.original_limit
        self.assertEqual(self.stored(), snapshot, "storage must be byte-identical")
        after = self.assert_readable()
        self.assertFalse(after["plans"]["flat"]["consumed"], "ticket must survive")
        self.assertEqual(after["current"], before["current"])
        self.assertEqual(after["executions"], [])
        self.assertEqual(after["revision"], before["revision"])

        # Still writable: the very same execution succeeds once the limit is back.
        self.call("execute_plan", "flat", plan["binding"], json.dumps(plan["changes"]))
        done = self.assert_readable()
        self.assertTrue(done["plans"]["flat"]["consumed"])
        self.assertEqual(len(done["executions"]), 1)


class BoundaryIsSharedAndPreserved(StorageBase):
    def test_decode_still_refuses_oversized_untrusted_input(self):
        # A JSON string of exactly JSON_LIMIT bytes is accepted; one byte more is
        # refused before json.loads ever runs.
        self.assertEqual(m.decode('"' + "a" * (m.JSON_LIMIT - 2) + '"'),
                         "a" * (m.JSON_LIMIT - 2))
        with self.assertRaisesRegex(Exception, "JSON_BOUNDS"):
            m.decode('"' + "a" * (m.JSON_LIMIT - 1) + '"')
        with self.assertRaisesRegex(Exception, "JSON_BOUNDS"):
            m.decode("x" * (m.JSON_LIMIT + 1))
        with self.assertRaisesRegex(Exception, "JSON_BOUNDS"):
            m.decode(m.pack(["x"] * 40000))

    def test_persist_uses_exactly_the_same_bound_as_decode(self):
        # pack() must stay unbounded so hashing a large proof table never fails.
        self.assertGreater(len(m.pack("a" * (m.JSON_LIMIT + 10))), m.JSON_LIMIT)
        self.assertEqual(len(m.pack("a" * (m.JSON_LIMIT - 2))), m.JSON_LIMIT)
        m.persist("a" * (m.JSON_LIMIT - 2))
        with self.assertRaisesRegex(Exception, "SPACE_TOO_LARGE"):
            m.persist("a" * (m.JSON_LIMIT - 1))

    def test_a_fresh_space_is_stored_through_the_checked_path(self):
        raw = self.stored()
        self.assertLessEqual(len(raw), m.JSON_LIMIT)
        self.assertEqual(json.loads(raw)["id"], self.sid)


if __name__ == "__main__":
    unittest.main()
