"""Deterministic mock GenLayer host for offline unit tests.

This is NOT a network simulator: it provides the exact host surface the contract
touches (message sender, timestamp, nondeterministic prompts, the validator return
wrapper) so the deterministic core and the write lifecycle can be exercised
without a chain, a wallet or a model API key.
"""
import copy
import importlib.util
import sys
import types
from pathlib import Path

CONTRACT_PATH = Path(__file__).resolve().parents[1] / "contract.py"


class Return:
    """Mirrors gl.vm.Return: a validator's view of the leader's result."""

    def __init__(self, value):
        self.calldata = value


class Decorator:
    """Records whether a method was declared `gl.public.view` or `gl.public.write`."""

    def __getattr__(self, name):
        def decorate(fn):
            fn.__gl_kind__ = name
            return fn

        return decorate


# Three throw-away senders: 0 = owner, 1 = outsider, 2 = second actor.
A = ["0x" + str(i) * 40 for i in range(1, 4)]

gl = types.SimpleNamespace(
    Contract=object,
    public=Decorator(),
    message=types.SimpleNamespace(sender_address=A[0]),
    message_raw={"datetime": "2026-02-01T00:00:00+00:00"},
    vm=types.SimpleNamespace(Return=Return),
    nondet=types.SimpleNamespace(),
)

def _no_model(prompt, **kwargs):
    raise Exception("MODEL_UNAVAILABLE")


def _run_nondet(leader, validate):
    """Default: the leader's answer is accepted without a validator pass."""
    return leader()


gl.nondet.exec_prompt = _no_model
gl.vm.run_nondet_unsafe = _run_nondet

shim = types.ModuleType("genlayer")
shim.gl = gl
shim.TreeMap = dict
shim.DynArray = list
sys.modules["genlayer"] = shim

spec = importlib.util.spec_from_file_location("orderloom_contract", CONTRACT_PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def tx(contract, actor, method, *args):
    """Invoke a write as `actor`, rolling storage back when it raises."""
    gl.message.sender_address = A[actor]
    before = copy.deepcopy(contract.__dict__)
    try:
        return getattr(contract, method)(*args)
    except Exception:
        contract.__dict__.clear()
        contract.__dict__.update(before)
        raise
