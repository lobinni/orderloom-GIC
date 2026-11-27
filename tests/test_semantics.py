"""Deterministic core tests: bounded execution, confluence, equivalence, parsing."""
import itertools
import unittest

from host import Return, gl, m

D = [
    {"key": "threads", "description": "Number of parallel weave threads.", "min": 0, "max": 3},
    {"key": "tension", "description": "Thread tension level.", "min": 0, "max": 2},
    {"key": "dye", "description": "Dye batch flag, zero off and one on.", "min": 0, "max": 1},
]
KEYS = ["threads", "tension", "dye"]
BOUNDS = {"threads": (0, 3), "tension": (0, 2), "dye": (0, 1)}
ALL_STATES = [list(s) for s in itertools.product(range(4), range(3), range(2))]


def op(kind="SET", target="threads", value=1, source=""):
    return {"op": kind, "target": target, "value": value, "source": source}


def decision(program, status="KNOWN", quote="Set threads to 1."):
    return {"status": status, "program": program, "quote": quote}


def independent(program, state):
    """A second, deliberately separate implementation of the program language."""
    s = dict(zip(KEYS, state))
    for step in program:
        kind = step["op"]
        if kind == "SWAP":
            a, b = step["target"], step["source"]
            x, y = s[a], s[b]
            if not BOUNDS[b][0] <= x <= BOUNDS[b][1]:
                return None
            if not BOUNDS[a][0] <= y <= BOUNDS[a][1]:
                return None
            s[a], s[b] = y, x
            continue
        t = step["target"]
        if kind == "SET":
            v = step["value"]
        elif kind == "ADD":
            v = s[t] + step["value"]
        elif kind == "MUL":
            v = s[t] * step["value"]
        else:
            v = s[step["source"]]
        if not BOUNDS[t][0] <= v <= BOUNDS[t][1]:
            return None
        s[t] = v
    return [s[k] for k in KEYS]


def expected_status(a, b):
    witness, convergent, total = False, 0, 0
    for state in ALL_STATES:
        x = independent(a, state)
        ab = None if x is None else independent(b, x)
        y = independent(b, state)
        ba = None if y is None else independent(a, y)
        total += 1
        if ab != ba:
            witness = True
        elif ab is not None:
            convergent += 1
    if witness:
        return "CONFLICT"
    if convergent == 0:
        return "NO_COMMON_SUCCESS"
    if convergent == total:
        return "TOTAL_CONFLUENT"
    return "PARTIAL_CONFLUENT"


class ExecutionTests(unittest.TestCase):
    def test_step_order_is_preserved(self):
        self.assertEqual(m.run_program([op(), op("ADD", value=2)], [0, 0, 0], D), [3, 0, 0])

    def test_rejection_is_atomic(self):
        state = [0, 0, 0]
        self.assertIsNone(m.run_program([op(), op("ADD", value=5)], state, D))
        self.assertEqual(state, [0, 0, 0])

    def test_copy_observes_earlier_steps(self):
        program = [op("SET", target="tension", value=1), op("COPY", target="dye", value=0, source="tension")]
        self.assertEqual(m.run_program(program, [0, 0, 0], D), [0, 1, 1])
        too_big = [op("SET", target="tension", value=2), op("COPY", target="dye", value=0, source="tension")]
        self.assertIsNone(m.run_program(too_big, [0, 0, 0], D))

    def test_swap_stays_inside_both_bounds(self):
        self.assertEqual(m.run_program([op("SWAP", target="tension", source="dye")], [0, 0, 1], D), [0, 1, 0])
        self.assertIsNone(m.run_program([op("SWAP", target="tension", source="dye")], [0, 2, 0], D))

    def test_mul_is_bounded(self):
        self.assertEqual(m.run_program([op("MUL", value=2)], [1, 0, 0], D), [2, 0, 0])
        self.assertIsNone(m.run_program([op("MUL", value=2)], [2, 0, 0], D))

    def test_sequence_composition_stops_at_first_reject(self):
        programs = [[op()], [op("ADD", value=9)]]
        self.assertIsNone(m.apply_sequence(programs, [0, 0, 0], D))


def P(*steps):
    """A program is an ordered list of steps."""
    return list(steps)


class ConfluenceTests(unittest.TestCase):
    def test_total_confluent(self):
        proof = m.confluence([P(op("SET", target="tension", value=2)), P(op("SET", target="dye", value=1))], D)
        self.assertEqual(proof["status"], "TOTAL_CONFLUENT")
        self.assertEqual(proof["states_checked"], 24)
        self.assertEqual(proof["orders_checked"], 2)
        self.assertEqual(proof["convergent_states"], 24)
        self.assertIsNone(proof["witness"])

    def test_partial_confluent(self):
        proof = m.confluence([P(op("ADD", value=1)), P(op("ADD", target="tension", value=1))], D)
        self.assertEqual(proof["status"], "PARTIAL_CONFLUENT")
        self.assertGreater(proof["convergent_states"], 0)
        self.assertLess(proof["convergent_states"], proof["states_checked"])

    def test_conflict_carries_a_witness(self):
        proof = m.confluence([P(op(value=3)), P(op("ADD", value=1))], D)
        self.assertEqual(proof["status"], "CONFLICT")
        witness = proof["witness"]
        self.assertEqual(len(witness["outcomes"]), 2)
        self.assertNotEqual(witness["outcomes"][0], witness["outcomes"][1])
        self.assertEqual(witness["orders"], [[0, 1], [1, 0]])

    def test_no_common_success(self):
        proof = m.confluence([P(op(value=9)), P(op("ADD", value=1))], D)
        self.assertEqual(proof["status"], "NO_COMMON_SUCCESS")
        self.assertEqual(proof["convergent_states"], 0)

    def test_three_change_plan_checks_six_orders(self):
        proof = m.confluence([P(op(value=3)), P(op("SET", target="tension", value=2)),
                              P(op("SET", target="dye", value=1))], D)
        self.assertEqual(proof["status"], "TOTAL_CONFLUENT")
        self.assertEqual(proof["orders_checked"], 6)
        self.assertEqual(len(m.permutations([0, 1, 2])), 6)

    def test_table_hash_is_deterministic_and_input_bound(self):
        a = m.confluence([P(op()), P(op("SET", target="dye", value=1))], D)
        b = m.confluence([P(op()), P(op("SET", target="dye", value=1))], D)
        c = m.confluence([P(op()), P(op("SET", target="dye", value=0))], D)
        self.assertEqual(a["table_hash"], b["table_hash"])
        self.assertNotEqual(a["table_hash"], c["table_hash"])
        self.assertEqual(len(a["table_hash"]), 64)

    def test_exhaustive_pairs_against_independent_transformer(self):
        programs = (
            [[op("SET", key, value)] for key in KEYS for value in (0, 1, 2)]
            + [[op("ADD", key, value)] for key in KEYS for value in (0, 1)]
            + [[op("MUL", value=2)], [op("COPY", target="dye", value=0, source="tension")],
               [op("SWAP", target="tension", source="dye")]]
        )
        for a, b in itertools.product(programs, repeat=2):
            self.assertEqual(m.confluence([a, b], D)["status"], expected_status(a, b),
                             msg="pair %s / %s" % (m.pack(a), m.pack(b)))


class EquivalenceTests(unittest.TestCase):
    def test_signature_is_behaviour_not_syntax(self):
        add_zero = decision([op("ADD", value=0)])
        copy_self = decision([op("COPY", target="threads", value=0, source="threads")])
        set_one = decision([op()])
        self.assertEqual(m.program_signature(add_zero, D), m.program_signature(copy_self, D))
        self.assertNotEqual(m.program_signature(add_zero, D), m.program_signature(set_one, D))

    def test_unknown_signature_collapses(self):
        self.assertEqual(m.program_signature(decision([], status="UNKNOWN"), D), {"status": "UNKNOWN"})


class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.data = {"dimensions": D, "instruction": "Set threads to 1 and raise tension."}

    def test_accepts_well_formed_program(self):
        out = m.parse_program(decision([op(), op("ADD", target="tension", value=1)],
                                       quote="Set threads to 1 and raise tension."), self.data)
        self.assertEqual(len(out["program"]), 2)

    def test_rejects_forged_quote(self):
        with self.assertRaisesRegex(Exception, "MODEL_QUOTE"):
            m.parse_program(decision([op()], quote="invented excerpt"), self.data)

    def test_rejects_unsupported_operation(self):
        with self.assertRaisesRegex(Exception, "OP_UNSUPPORTED"):
            m.parse_program(decision([op("DIVIDE")], quote=self.data["instruction"]), self.data)

    def test_rejects_unknown_target_and_self_swap(self):
        with self.assertRaisesRegex(Exception, "OP_TARGET"):
            m.parse_program(decision([op(target="absent")], quote=self.data["instruction"]), self.data)
        with self.assertRaisesRegex(Exception, "SWAP_SCHEMA"):
            m.parse_program(decision([op("SWAP", target="dye", source="dye")],
                                     quote=self.data["instruction"]), self.data)

    def test_rejects_boolean_literal_and_extra_field(self):
        with self.assertRaises(Exception):
            m.parse_program(decision([op(value=True)], quote=self.data["instruction"]), self.data)
        forged = decision([op()], quote=self.data["instruction"])
        forged["approver"] = "anyone"
        with self.assertRaisesRegex(Exception, "MODEL_SCHEMA"):
            m.parse_program(forged, self.data)

    def test_unknown_must_have_empty_program(self):
        with self.assertRaisesRegex(Exception, "UNKNOWN_PROGRAM"):
            m.parse_program(decision([op()], status="UNKNOWN", quote=self.data["instruction"]), self.data)

    def test_rejects_too_many_steps(self):
        program = [op() for _ in range(5)]
        with self.assertRaisesRegex(Exception, "PROGRAM_SIZE"):
            m.parse_program(decision(program, quote=self.data["instruction"]), self.data)

    def test_duplicate_json_keys_are_rejected(self):
        with self.assertRaisesRegex(Exception, "DUPLICATE_KEY"):
            m.decode('{"a":1,"a":2}')


class ConsensusTests(unittest.TestCase):
    """The leader/validator dance is mocked; the verdict still comes from deterministic code."""

    def setUp(self):
        self.data = {"dimensions": D, "instruction": "Leave the threads variable unchanged."}
        self.good = decision([op("ADD", value=0)], quote=self.data["instruction"])
        self.equivalent = decision([op("COPY", target="threads", value=0, source="threads")],
                                   quote=self.data["instruction"])
        self.wrong = decision([op()], quote=self.data["instruction"])
        self.original_prompt = gl.nondet.exec_prompt
        self.original_run = gl.vm.run_nondet_unsafe

    def tearDown(self):
        gl.nondet.exec_prompt = self.original_prompt
        gl.vm.run_nondet_unsafe = self.original_run

    def test_leader_result_is_parsed_and_bound_to_the_instruction(self):
        gl.nondet.exec_prompt = lambda prompt, **kw: self.good
        gl.vm.run_nondet_unsafe = lambda leader, validate: leader()
        self.assertEqual(m.compile_program(self.data), self.good)

    def test_validator_accepts_extensionally_equal_program(self):
        gl.nondet.exec_prompt = lambda prompt, **kw: ({"valid": True} if prompt.startswith("Audit")
                                                     else self.good)

        def run(leader, validate):
            self.assertTrue(validate(Return(self.equivalent)))
            self.assertFalse(validate(Return(self.wrong)))
            return leader()

        gl.vm.run_nondet_unsafe = run
        self.assertEqual(m.compile_program(self.data)["status"], "KNOWN")

    def test_validator_rejects_when_the_semantic_audit_fails(self):
        gl.nondet.exec_prompt = lambda prompt, **kw: ({"valid": False} if prompt.startswith("Audit")
                                                     else self.good)

        def run(leader, validate):
            self.assertFalse(validate(Return(self.good)))
            return leader()

        gl.vm.run_nondet_unsafe = run
        m.compile_program(self.data)

    def test_leader_failure_propagates_as_a_rejection(self):
        gl.nondet.exec_prompt = lambda prompt, **kw: decision([op()], quote="not in the instruction")
        gl.vm.run_nondet_unsafe = lambda leader, validate: leader()
        with self.assertRaisesRegex(Exception, "MODEL_QUOTE"):
            m.compile_program(self.data)


if __name__ == "__main__":
    unittest.main()
