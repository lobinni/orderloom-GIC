#!/usr/bin/env python3
"""Offline sample runner: drive the whole OrderLoom lifecycle without a chain.

    python3 scripts/run_samples.py

It loads contracts/samples/loom-space.json, feeds the canned compiler decisions
into the contract, then creates a space, registers the changes, analyses every
plan and executes the planned sequence — asserting the documented outcome at each
step. Model consensus is stubbed on purpose: this harness exercises the
deterministic half of the contract (the half that produces every certificate).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from host import A, gl, m, tx  # noqa: E402

SAMPLE = ROOT / "samples" / "loom-space.json"


def line(char="-"):
    print(char * 78)


def main():
    spec = json.loads(SAMPLE.read_text(encoding="utf-8"))
    dims = spec["dimensions"]
    domain = m.pack(dims)
    initial = json.dumps(spec["space"]["initial"])

    gl.message.sender_address = A[0]
    contract = m.OrderLoom()
    contract.spaces = {}
    contract.ids = []

    decisions = {c["ref"]: {"status": c["status"], "program": c["program"], "quote": c["instruction"]}
                 for c in spec["changes"]}
    m.compile_program = lambda data: decisions[
        next(r for r, d in decisions.items() if d["quote"] == data["instruction"])]

    line("=")
    print("OrderLoom offline sample run —", SAMPLE.name)
    line("=")

    sid = contract.create_space(spec["space"]["reference"], domain, initial)
    print("space      ", sid)
    print("protocol   ", contract.get_protocol())

    for change in spec["changes"]:
        tx(contract, 0, "register_change", sid, current_revision(contract, sid),
           change["ref"], change["instruction"])
        decision = json.loads(contract.get_space(sid))["changes"][change["ref"]]["decision"]
        print("registered ", change["ref"].ljust(16), decision["status"])

    line()
    print("%-16s %-34s %-18s %s" % ("plan", "changes", "expected", "proof"))
    line()
    proofs = {}
    for plan in spec["plans"]:
        changes = json.dumps(plan["changes"])
        if plan.get("expected_error"):
            try:
                tx(contract, 0, "analyze_plan", sid, current_revision(contract, sid), plan["ref"], changes)
            except Exception as exc:  # noqa: BLE001 - the point of the sample
                ok = str(exc) == plan["expected_error"]
                print("%-16s %-34s %-18s %s" % (plan["ref"], ",".join(plan["changes"]),
                                                plan["expected_error"], "rejected as documented"
                                                if ok else "UNEXPECTED %s" % exc))
                if not ok:
                    return 1
                continue
            print("%-16s %-34s %-18s %s" % (plan["ref"], ",".join(plan["changes"]),
                                            plan["expected_error"], "NOT REJECTED"))
            return 1
        tx(contract, 0, "analyze_plan", sid, current_revision(contract, sid), plan["ref"], changes)
        proof = json.loads(contract.get_space(sid))["plans"][plan["ref"]]["proof"]
        proofs[plan["ref"]] = proof
        ok = proof["status"] == plan["expected"]
        print("%-16s %-34s %-18s %s (%d states, %d orders, hash %s)" % (
            plan["ref"], ",".join(plan["changes"]), plan["expected"],
            proof["status"] if ok else "MISMATCH " + proof["status"],
            proof["states_checked"], proof["orders_checked"], proof["table_hash"][:12]))
        if not ok:
            return 1

    line()
    print("%-16s %-46s %s" % ("execute", "order", "result"))
    line()
    for step in spec["executions"]:
        space = json.loads(contract.get_space(sid))
        plan = space["plans"].get(step["plan"])
        binding = plan["binding"] if plan else "0" * 64
        try:
            tx(contract, 0, "execute_plan", sid, space["revision"], step["plan"], binding,
               json.dumps(step["order"]))
        except Exception as exc:  # noqa: BLE001
            expected = step.get("expected_error")
            if expected != str(exc):
                print("%-16s %-46s %s" % (step["plan"], ",".join(step["order"]),
                                          "UNEXPECTED %s" % exc))
                return 1
            space = json.loads(contract.get_space(sid))
            consumed = space["plans"][step["plan"]]["consumed"]
            print("%-16s %-46s rejected: %s (ticket kept: %s)" % (
                step["plan"], ",".join(step["order"]), exc, "no" if not consumed else "YES"))
            continue
        space = json.loads(contract.get_space(sid))
        if step.get("expected_current") != space["current"]:
            print("%-16s %-46s MISMATCH %s" % (step["plan"], ",".join(step["order"]), space["current"]))
            return 1
        print("%-16s %-46s current -> %s" % (step["plan"], ",".join(step["order"]), space["current"]))

    line()
    space = json.loads(contract.get_space(sid))
    print("final current ", space["current"])
    print("revision      ", space["revision"])
    print("executions    ", len(space["executions"]))
    print("consumed      ", {k: v["consumed"] for k, v in space["plans"].items()})

    line()
    print("outsider write refused: ", end="")
    try:
        tx(contract, 1, "register_change", sid, space["revision"], "intruder", "Apply intruder edit.")
    except Exception as exc:  # noqa: BLE001
        print(exc)
    else:
        print("NOT REFUSED")
        return 1

    print("stale revision refused: ", end="")
    try:
        tx(contract, 0, "register_change", sid, space["revision"] - 1, "stale-one", "Apply stale edit.")
    except Exception as exc:  # noqa: BLE001
        print(exc)
    else:
        print("NOT REFUSED")
        return 1

    line("=")
    print("all sample steps behaved as documented")
    return 0


def current_revision(contract, sid):
    return json.loads(contract.get_space(sid))["revision"]


if __name__ == "__main__":
    sys.exit(main())
