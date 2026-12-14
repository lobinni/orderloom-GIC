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
Ran 77 tests in 0.0Xs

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

### `tests/test_storage.py` — 7 space-size liveness tests

This file exists because of a real defect: `decode()` refuses JSON over `JSON_LIMIT`
while `_save()` used `pack()` with no bound, so an accumulated space could be stored
larger than it could ever be read back — after which `get_space` and every later write
failed with `JSON_BOUNDS`.

| Class | Covers |
|---|---|
| `SuccessfulWritesStayReadable` | after **every** registration the stored record is within `JSON_LIMIT` and `get_space` still works; and 16 changes + 16 plans + 16 execution events all fit in one space with every plan `TOTAL_CONFLUENT` and every ticket consumed |
| `RefusedWritesChangeNothing` | the boundary is placed *between* the current size and the size the next write would produce: `register_change` and `execute_plan` each fail with `SPACE_TOO_LARGE`, storage stays **byte-identical**, revision / current state / consumed tickets survive, and the same write succeeds once the limit is restored |
| `BoundaryIsSharedAndPreserved` | `decode()` still refuses oversized untrusted input with `JSON_BOUNDS`; `persist()` uses exactly the same bound; `pack()` stays unbounded so hashing a large behaviour table can never fail |

The refusal tests deliberately **measure** what the next write would cost (run it at the
default limit, then roll storage back to a snapshot) before lowering `m.JSON_LIMIT` into
the gap. That way the boundary is genuinely crossed through the real write path instead
of being simulated.

```python
m.JSON_LIMIT = len(snapshot) + max(1, delta // 2)
```

`m.JSON_LIMIT` is restored in `tearDown`, so the suite is order-independent.

### `tests/test_deployment.py` — 10 deployment-record tests

A deployment record that drifts from the source is worse than no record: it makes a
reviewer believe a fixed contract is live while the address still runs old code. Every
claim in `deployment.json` is **re-derived**, never trusted:

| Class | Covers |
|---|---|
| `SourceRecordAgreement` | `sourceSha256` equals the SHA-256 of `contract.py`; `version`, `jsonLimit`, `maxSpaces`, `maxStates`, `maxChanges`, `maxPlans`, `planSize`, `maxProgramSteps` and `operations` equal the contract's own constants; the recorded `write` / `view` method sets equal the contract's public methods with matching `gl.public.view` / `gl.public.write` decorators |
| `DeploymentRecord` | chain id 61999 and the Studionet RPC; the address is `0x` + 40 hex and the explorer URL ends with it; every superseded address is well formed and distinct; every recorded fix points at a test file that exists |
| `DefaultAddressesAgree` | the address compiled into `scripts/call.mjs` and the address defaulted in `frontend/src/lib/genlayer.ts` are both exactly the recorded contract — one address, three defaults, no drift |

Run it after any redeploy:

```sh
python3 -m unittest discover -s tests -p "test_deployment.py" -v
```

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
export ORDERLOOM_CONTRACT=0x63C47dD169459B4119B75E9d0ede8a7256F5E26b
node scripts/call.mjs read get_protocol '[]'
node scripts/call.mjs read list_spaces '[]'
```

`get_protocol` must return `{"version":"orderloom-1", …, "chain_id":61999}` and
`list_spaces` returns the current space ids as a JSON array.
