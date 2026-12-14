"""deployment.json must stay in step with contract.py and with every default address.

A deployment record that drifts from the source is worse than no record: it makes a
reviewer believe a fixed contract is live when the address still runs the old code.
These tests re-derive every claim the record makes instead of trusting it.
"""
import hashlib
import json
import re
import unittest
from pathlib import Path

from host import m

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
CONTRACT = ROOT / "contract.py"
RECORD = json.loads((ROOT / "deployment.json").read_text(encoding="utf-8"))
SOURCE = CONTRACT.read_text(encoding="utf-8")

ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def public_methods():
    return {
        name: fn
        for name, fn in vars(m.OrderLoom).items()
        if not name.startswith("_") and callable(fn)
    }


class SourceRecordAgreement(unittest.TestCase):
    def test_recorded_source_hash_is_the_hash_of_contract_py(self):
        self.assertEqual(RECORD["sourceSha256"], sha256(SOURCE))

    def test_recorded_version_is_the_contract_version(self):
        self.assertEqual(RECORD["version"], m.VERSION)

    def test_recorded_limits_are_the_contract_constants(self):
        limits = RECORD["limits"]
        self.assertEqual(limits["jsonLimit"], m.JSON_LIMIT)
        self.assertEqual(limits["maxSpaces"], m.MAX_SPACES)
        self.assertEqual(limits["maxStates"], m.MAX_STATES)
        self.assertEqual(limits["maxChanges"], m.MAX_CHANGES)
        self.assertEqual(limits["maxPlans"], m.MAX_PLANS)
        self.assertEqual(limits["planSize"], [m.MIN_PLAN_SIZE, m.MAX_PLAN_SIZE])
        self.assertEqual(limits["maxProgramSteps"], m.MAX_PROGRAM_STEPS)
        self.assertEqual(limits["operations"], list(m.OPS))

    def test_recorded_methods_are_the_contract_surface(self):
        methods = public_methods()
        recorded = set(RECORD["methods"]["write"]) | set(RECORD["methods"]["view"])
        self.assertEqual(recorded, set(methods))
        for name, entry in RECORD["methods"].items():
            for method in entry:
                kind = getattr(methods[method], "__gl_kind__", None)
                expected = "view" if name == "view" else "write"
                self.assertEqual(kind, expected, msg=method)


class DeploymentRecord(unittest.TestCase):
    def test_network_matches_the_contract_chain_id(self):
        self.assertEqual(RECORD["chainId"], 61999)
        self.assertIn("studionet", RECORD["network"].lower())
        self.assertEqual(RECORD["rpc"], "https://studio.genlayer.com/api")

    def test_contract_address_is_well_formed(self):
        self.assertRegex(RECORD["contract"], ADDRESS_RE)
        self.assertTrue(RECORD["addressUrl"].endswith(RECORD["contract"]))

    def test_superseded_addresses_are_recorded_and_distinct(self):
        superseded = RECORD["superseded"]
        self.assertIsInstance(superseded, list)
        self.assertGreaterEqual(len(superseded), 1)
        for entry in superseded:
            self.assertRegex(entry["contract"], ADDRESS_RE)
            self.assertNotEqual(entry["contract"], RECORD["contract"])
            self.assertTrue(entry["reason"])

    def test_recorded_fixes_reference_existing_tests(self):
        fixes = RECORD["fixes"]
        self.assertGreaterEqual(len(fixes), 1)
        ids = {f["id"] for f in fixes}
        self.assertIn("space-size-liveness", ids)
        for fix in fixes:
            self.assertTrue(fix["summary"])
            self.assertTrue(fix["after"])
            self.assertTrue((ROOT / "tests" / Path(fix["tests"]).name).exists(),
                            msg=fix["tests"])


class DefaultAddressesAgree(unittest.TestCase):
    """One address, three defaults — they must never drift apart."""

    def read_default(self, path, pattern):
        text = (REPO / path).read_text(encoding="utf-8")
        found = re.search(pattern, text)
        self.assertIsNotNone(found, msg=path)
        return found.group(1)

    def test_cli_default_matches_the_record(self):
        address = self.read_default(
            "contracts/scripts/call.mjs", r'const DEPLOYED = "(0x[0-9a-fA-F]{40})"'
        )
        self.assertEqual(address, RECORD["contract"])

    def test_console_default_matches_the_record(self):
        path = REPO / "frontend/src/lib/genlayer.ts"
        if not path.exists():
            self.skipTest("console is not present in this checkout")
        address = re.search(
            r'DEPLOYED_CONTRACT = "(0x[0-9a-fA-F]{40})"', path.read_text(encoding="utf-8")
        )
        self.assertIsNotNone(address)
        self.assertEqual(address.group(1), RECORD["contract"])


if __name__ == "__main__":
    unittest.main()
