# Testing guide

Everything runs **offline**: no chain, no wallet, no model API key, no third-party
Python packages. The mock host (`tests/host.py`) supplies exactly the host surface the
contract touches — sender address, timestamp, the nondeterministic prompt function and
the validator result wrapper.

## 1. Running the suite

```sh
cd contracts

# all tests
python3 -m unittest discover -s tests -p "test_*.py" -v

# one file
python3 -m unittest discover -s tests -p "test_semantics.py" -v
python3 -m unittest discover -s tests -p "test_contract.py" -v

# or with pytest, if you prefer
pytest tests -q
```

Requirements: Python 3.11+, standard library only.

Expected output:

```
Ran 60 tests in 0.0Xs

OK
```

## 2. Sample harness

```sh
python3 scripts/run_samples.py
```

This drives the **entire lifecycle** from `samples/loom-space.json`: create a space,
register 10 instructions, analyse 6 plans, execute 5 steps. Every step asserts the
outcome documented in the sample, including three deliberate rejections. It exits `0`
when everything behaves as documented and prints `MISMATCH` / `UNEXPECTED` otherwise.

It is the fastest way for a new contributor to confirm the contract still works after a
change.

## 3. Test structure

### `tests/host.py`

| Symbol | Meaning |
|---|---|
| `gl` | mocked namespace: `Contract`, `public`, `message`, `message_raw`, `vm`, `nondet` |
| `Return` | stands in for `gl.vm.Return` — how a validator sees the leader's result |
| `A` | three throw-away senders: `0` owner, `1` outsider, `2` second actor |
| `m` | the contract module, loaded from `contracts/contract.py` via `importlib` |
| `tx(contract, actor, method, *args)` | invokes a write **as `actor`** and rolls storage back if it raises |

`tx` is the critical helper: the contract writes to `self.spaces` one line at a time, so
every assertion about the atomicity of a rejection depends on restoring the exact prior
state.

### `tests/test_semantics.py` — 20 deterministic-core tests

| Class | Covers |
|---|---|
| `ExecutionTests` | step order, atomic `REJECT`, `COPY` observing earlier steps, `SWAP` bounds-checking both sides, `MUL` blocked at the boundary, a sequence stopping at the first rejection |
| `ConfluenceTests` | all four statuses, a 3-change plan = 6 orders, the witness, `table_hash` determinism and input-binding |
| `EquivalenceTests` | equivalence is **behaviour**, not syntax (`ADD 0` ≡ `COPY self` ≢ `SET 1`) |
| `ParsingTests` | forged quote, unsupported operation, unknown target, self-`SWAP`, boolean literal, extra field, non-empty `UNKNOWN`, more than 4 steps, duplicate JSON keys |
| `ConsensusTests` | leader result parsed and bound to the instruction, validator accepting an extensionally equal program, validator refusing when the semantic audit fails, leader failure propagating |
| cross-check | **324** single-operation program pairs against a separately written transformer |

The cross-check is the most important test: if you change `run_program`, it catches every
divergence from the second implementation.

### `tests/test_contract.py` — 21 write-lifecycle tests

| Group | Covers |
|---|---|
| Happy path | space creation, `get_protocol` / `list_spaces` / `get_space`, executing a certified plan, the event recording `order/before/after/actor/revision/at`, the ticket flipping to `consumed` |
| Authorization | `OWNER_ONLY` for an outsider on all three writes, `STALE_REVISION` for a reused revision |
| Binding & safety | wrong `PLAN_BINDING`, a `CONFLICT` plan hitting `UNSAFE_ORDER`, a `PARTIAL` plan rejected at the current state with `CURRENT_STATE_REJECTED` **without** consuming the ticket, a non-permutation `order` hitting `EXEC_ORDER` |
| Registration | an `UNKNOWN` change blocking analysis, `PLAN_SIZE`, `PLAN_CHANGES` (duplicate / missing), `CHANGE_EXISTS`, `PLAN_EXISTS`, `SPACE_NOT_FOUND` |
| Domain | five dimensions, width 108, a 4096-state domain, malformed initial state, out-of-range initial value, invalid slug |

### `tests/test_samples.py` — sample integrity

Every `ref` referenced by a plan exists, every plan carries an `expected` status that the
deterministic core actually produces, every `program` inside a sample is accepted by the
contract's own `parse_program`, and no sample exceeds a protocol limit.

### `tests/test_schema.py` — schema ↔ contract agreement

Parses `schema.json` and asserts the method set, positional parameter names, parameter
order (matching the Python signatures), `readonly` flags and return types. This is what
keeps the SDK-facing schema honest when the contract signature changes.

### `tests/test_samples.py` — 11 sample-integrity tests

The shipped sample must satisfy the contract's own rules, otherwise the harness proves
nothing:

| Class | Covers |
|---|---|
| `DomainSamples` | domain legality, ≤ 256 states, initial state inside the bounds, valid space slug |
| `ChangeSamples` | unique and valid change references, every sample program accepted by the contract's `parse_program`, every instruction inside the 5–1000 character bounds |
| `PlanSamples` | plan size 2–3, distinct references, references actually exist, and — the important one — **every declared `expected` status is what `confluence()` really produces**, with matching `states_checked`, `orders_checked` and a 64-hex `table_hash` |
| `ExecutionSamples` | each execution order is a genuine permutation of an analysed plan, and each step declares exactly one outcome (`expected_current` or `expected_error`) |

### `tests/test_schema.py` — 8 schema-agreement tests

`schema.json` is what every SDK client builds its calls from, so it is tested against the
contract itself rather than reviewed by hand:

- the method set equals the contract's public method set;
- positional parameter names match the Python signatures, in order;
- `readonly` matches whether the method was declared `gl.public.view` or
  `gl.public.write` (the mock decorator records this on the function);
- `ret` matches the `-> str` / `-> int` / `-> bool` annotations;
- nothing is `payable`, nothing takes `kwparams`, the constructor is empty;
- every post-creation write carries `sid` and `expected_revision`;
- every parameter except `expected_revision` is declared as `string`.

## 4. Writing more tests

1. **Deterministic-core tests** → `test_semantics.py`, using the existing `op()` and
   `P(*steps)` helpers.
2. **Lifecycle tests** → subclass `LifecycleTests` in `test_contract.py` and use
   `self.register(ref, program)`, `self.analyze(ref, changes)` and `self.call(...)`.
   `self.call` reads the current revision for you, so you never count revisions by hand.
3. **New samples** → append to `samples/loom-space.json` (no code change needed) and
   re-run `python3 scripts/run_samples.py`.

Convention: every rejection assertion uses `assertRaisesRegex` with the exact error code.
Error codes are the integration surface — changing one changes the contract with clients.

## 5. What these tests do not cover

The mock host is **not** a network simulator. It does not exercise GenVM scheduling,
validator disagreement on a live network, fee accounting or finalisation. Those are
separately covered by submitting against Stable Studionet — see
[`DEPLOYMENT.md`](DEPLOYMENT.md).

## 6. Network smoke test

```sh
export ORDERLOOM_CONTRACT=0x616878A688CB8DBa3E42eA390f2d236Da283C8a1
node scripts/call.mjs read get_protocol '[]'
node scripts/call.mjs read list_spaces '[]'
```

`get_protocol` must return `{"version":"orderloom-1", …, "chain_id":61999}` and
`list_spaces` returns the current space ids as a JSON array.
