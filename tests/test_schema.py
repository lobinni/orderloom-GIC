"""schema.json must stay in step with the contract's actual method signatures."""
import inspect
import json
import unittest
from pathlib import Path

from host import m

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))

RETURN_TYPES = {str: "string", int: "int", bool: "bool"}


def public_methods():
    return {
        name: fn
        for name, fn in vars(m.OrderLoom).items()
        if not name.startswith("_") and callable(fn)
    }


class SchemaTests(unittest.TestCase):
    def test_method_sets_match(self):
        self.assertEqual(set(SCHEMA["methods"]), set(public_methods()))

    def test_positional_parameters_match_python_signatures(self):
        for name, fn in public_methods().items():
            params = list(inspect.signature(fn).parameters)[1:]  # drop self
            declared = [p[0] for p in SCHEMA["methods"][name]["params"]]
            self.assertEqual(declared, params, msg=name)

    def test_readonly_flags_match_the_public_decorators(self):
        for name, fn in public_methods().items():
            kind = getattr(fn, "__gl_kind__", None)
            self.assertIn(kind, ("view", "write"), msg=name)
            self.assertEqual(
                SCHEMA["methods"][name]["readonly"], kind == "view", msg=name
            )

    def test_return_types_are_declared(self):
        for name, fn in public_methods().items():
            annotation = inspect.signature(fn).return_annotation
            self.assertIn(annotation, RETURN_TYPES, msg=name)
            self.assertEqual(SCHEMA["methods"][name]["ret"], RETURN_TYPES[annotation], msg=name)

    def test_methods_are_not_payable_and_take_no_kwargs(self):
        for name, entry in SCHEMA["methods"].items():
            self.assertFalse(entry["payable"], msg=name)
            self.assertEqual(entry["kwparams"], {}, msg=name)

    def test_constructor_is_empty(self):
        self.assertEqual(SCHEMA["ctor"], {"params": [], "kwparams": {}})

    def test_every_post_creation_write_requires_a_revision(self):
        for name, entry in SCHEMA["methods"].items():
            if entry["readonly"] or name == "create_space":
                continue
            names = [p[0] for p in entry["params"]]
            self.assertIn("sid", names, msg=name)
            self.assertIn("expected_revision", names, msg=name)

    def test_expected_parameter_types(self):
        for name, entry in SCHEMA["methods"].items():
            for pname, ptype in entry["params"]:
                if pname == "expected_revision":
                    self.assertEqual(ptype, "int", msg=name)
                else:
                    self.assertEqual(ptype, "string", msg=name)


if __name__ == "__main__":
    unittest.main()
