"""Sample integrity: the shipped sample must satisfy the contract's own rules."""
import json
import unittest
from pathlib import Path

from host import m

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "samples" / "loom-space.json").read_text(encoding="utf-8"))
DIMENSIONS = m.dimensions(m.pack(SPEC["dimensions"]))
CHANGE_REFS = [c["ref"] for c in SPEC["changes"]]
PROGRAMS = {c["ref"]: c["program"] for c in SPEC["changes"]}


class DomainSamples(unittest.TestCase):
    def test_domain_is_legal_and_small_enough(self):
        self.assertGreaterEqual(len(DIMENSIONS), 1)
        self.assertLessEqual(len(DIMENSIONS), 4)
        self.assertLessEqual(len(m.all_states(DIMENSIONS)), 256)

    def test_initial_state_fits_the_domain(self):
        initial = SPEC["space"]["initial"]
        self.assertEqual(len(initial), len(DIMENSIONS))
        for value, dim in zip(initial, DIMENSIONS):
            m.integer(value, dim["min"], dim["max"])

    def test_space_reference_is_a_valid_slug(self):
        m.slug(SPEC["space"]["reference"])


class ChangeSamples(unittest.TestCase):
    def test_references_are_unique_and_valid(self):
        self.assertEqual(len(CHANGE_REFS), len(set(CHANGE_REFS)))
        self.assertLessEqual(len(CHANGE_REFS), 16)
        for ref in CHANGE_REFS:
            m.slug(ref)

    def test_every_program_is_accepted_by_the_contract_parser(self):
        for change in SPEC["changes"]:
            data = {"dimensions": SPEC["dimensions"], "instruction": change["instruction"]}
            parsed = m.parse_program(
                {"status": change["status"], "program": change["program"],
                 "quote": change["instruction"]},
                data,
            )
            self.assertEqual(parsed["status"], change["status"], msg=change["ref"])
            self.assertEqual(parsed["program"], change["program"], msg=change["ref"])

    def test_every_instruction_is_within_the_text_bounds(self):
        for change in SPEC["changes"]:
            m.text(change["instruction"], 5, 1000)


class PlanSamples(unittest.TestCase):
    def test_plan_shape_and_references(self):
        refs = set(CHANGE_REFS)
        self.assertLessEqual(len(SPEC["plans"]), 16)
        for plan in SPEC["plans"]:
            m.slug(plan["ref"])
            self.assertGreaterEqual(len(plan["changes"]), 2, msg=plan["ref"])
            self.assertLessEqual(len(plan["changes"]), 3, msg=plan["ref"])
            self.assertEqual(len(set(plan["changes"])), len(plan["changes"]), msg=plan["ref"])
            for ref in plan["changes"]:
                self.assertIn(ref, refs, msg=plan["ref"])

    def test_declared_expectations_match_the_deterministic_core(self):
        for plan in SPEC["plans"]:
            if "expected" not in plan:
                continue
            programs = [PROGRAMS[ref] for ref in plan["changes"]]
            proof = m.confluence(programs, DIMENSIONS)
            self.assertEqual(proof["status"], plan["expected"], msg=plan["ref"])
            self.assertEqual(proof["states_checked"], len(m.all_states(DIMENSIONS)))
            self.assertEqual(proof["orders_checked"], 2 if len(plan["changes"]) == 2 else 6)
            self.assertEqual(len(proof["table_hash"]), 64)

    def test_rejection_expectations_are_documented(self):
        for plan in SPEC["plans"]:
            if "expected" in plan:
                self.assertNotIn("expected_error", plan, msg=plan["ref"])
                continue
            self.assertIn(plan.get("expected_error"), (
                "UNCOMPILED_CHANGE", "PLAN_SIZE", "PLAN_CHANGES"), msg=plan["ref"])


class ExecutionSamples(unittest.TestCase):
    def test_orders_are_permutations_of_analysed_plans(self):
        plans = {p["ref"]: p for p in SPEC["plans"]}
        self.assertGreaterEqual(len(SPEC["executions"]), 1)
        for step in SPEC["executions"]:
            self.assertIn(step["plan"], plans, msg=step["plan"])
            order = step["order"]
            self.assertEqual(sorted(order), sorted(plans[step["plan"]]["changes"]), msg=step["plan"])

    def test_every_execution_declares_an_outcome(self):
        for step in SPEC["executions"]:
            outcomes = {"expected_current", "expected_error"} & set(step)
            self.assertEqual(len(outcomes), 1, msg=step["plan"])


if __name__ == "__main__":
    unittest.main()
