# Architecture, feature and contract comparison

This document compares **the project designed here (OrderLoom)** with **the reference
design** (`halihalibt/patchbraid-genlayer`, abbreviated *Reference*) across three axes:
code architecture, features, and contract content. No source file in this repository
mentions the reference project — only this document compares against it.

## 1. Positioning

| | Reference (PatchBraid) | OrderLoom (this project) |
|---|---|---|
| Question proved | Can two changes `A`, `B` be reordered? | Can a plan of 2–3 changes be executed in **any order** and still converge? |
| Proof space | Two orders (`A;B`, `B;A`) × every state | **Every permutation** (2 or 6) × every state |
| Extensibility | the pair (2 elements) is the only unit | the plan is the general unit; a pair is the `n = 2` case |
| Program language | `SET`, `ADD`, `COPY` | `SET`, `ADD`, `MUL`, `COPY`, `SWAP` |
| Version string | `patchbraid-1` | `orderloom-1` |
| Frontend | none | optional console in a separate `frontend/` folder |

## 2. Code architecture

| Reference | OrderLoom | Note |
|---|---|---|
| `contracts/contract.py` | `contracts/contract.py` | both are a single GenVM source file |
| `schema.json` | `contracts/schema.json` | same positional-schema style; OrderLoom exposes 7 methods |
| `examples/changes.json` | `contracts/samples/loom-space.json` | the new sample adds `plans` and `executions` with expected outcomes |
| `tests/host.py`, `tests/test_contract.py` | `tests/host.py`, `tests/test_semantics.py`, `tests/test_contract.py`, `tests/test_samples.py`, `tests/test_schema.py`, `tests/test_storage.py`, `tests/test_deployment.py` | deterministic-core tests are split from lifecycle tests, plus sample, schema, storage-liveness and deployment-record integrity suites |
| `scripts/{call,live,runner,receipt,network,check-journal,verify}.mjs`, `verify-proof.py` | `scripts/{call.mjs,run_samples.py}` | the evidence/journal layer is dropped; an offline lifecycle harness is added |
| `evidence/live.json`, `evidence/verification.json` | `deployment.json` | no transaction journal is committed |
| `PROTOCOL.md`, `DEPLOYMENT.md`, `README.md` | `docs/{PROTOCOL,TESTING,DEPLOYMENT,ARCHITECTURE-COMPARISON}.md`, `README.md` | a dedicated testing guide is added |
| `.github/workflows/ci.yml`, `LICENSE` | — | left to the integrator |
| — | `frontend/**` | console kept in its own folder, carries no contract code |

**Shared architectural decisions:** storage is a `TreeMap[str,str]` holding `pack`ed JSON;
every write passes through `_owned(sid, expected_revision)`; every proof is produced by
deterministic code; the model never supplies a verdict.

## 3. API and schema

| Reference | OrderLoom | Difference |
|---|---|---|
| `create_space(reference, domain, initial)` | identical | — |
| `register_change(sid, expected_revision, reference, instruction)` | identical | — |
| `analyze_pair(sid, expected_revision, reference, first, second)` | `analyze_plan(sid, expected_revision, reference, changes)` | two string params → one JSON array string of 2–3 references |
| `execute_pair(sid, expected_revision, reference, binding, reverse)` | `execute_plan(sid, expected_revision, reference, binding, order)` | `reverse: bool` → `order`, a full permutation as a JSON array string |
| `get_protocol()`, `list_spaces()`, `get_space(sid)` | identical | — |

All views return `pack`ed JSON strings; this is not an EVM-style ABI.

## 4. Contract content

### 4.1 Program language

| | Reference | OrderLoom |
|---|---|---|
| `SET` | assign a literal | assign a literal |
| `ADD` | add a literal | add a literal |
| `MUL` | **absent** | **multiply by a literal** |
| `COPY` | copy a current value | copy a current value |
| `SWAP` | **absent** | **exchange two variables**, bounds-checked on both sides |
| Steps per program | 1–4 | 1–4 |
| Literal bound | ±1,000,000 | ±1,000,000 |
| Implicit behaviour (clamp, wrap, conditions…) | forbidden | forbidden |

`SWAP` is the largest semantic difference: exchanged values can land **outside the
target's bounds**, so the contract must check bounds *after* the swap and reject
atomically if either side falls outside the domain. `test_swap_stays_inside_both_bounds`
covers exactly that case.

### 4.2 Proof algorithm

| | Reference `analyze(a, b, dims)` | OrderLoom `confluence(programs, dims)` |
|---|---|---|
| Orders examined | fixed 2 | **every permutation** (2 or 6) |
| Proof table | `{input, ab, ba}` | `{input, outcomes[]}` |
| Statuses | `TOTAL_COMMUTE`, `PARTIAL_COMMUTE`, `CONFLICT`, `NO_COMMON_SUCCESS` | `TOTAL_CONFLUENT`, `PARTIAL_CONFLUENT`, `CONFLICT`, `NO_COMMON_SUCCESS` |
| `states_checked` | number of states | number of states |
| `common_successes` / `convergent_states` | states where both orders succeed | states where **all** orders succeed |
| extra field | — | `orders_checked` |
| Witness | `{input, ab, ba}` | `{input, orders[], outcomes[]}` — names which order diverged |
| `table_hash` | SHA-256 of the full table | SHA-256 of the full table |

The state classification is conceptually unchanged: `CONFLICT` when some starting state
yields different results across orders — including a difference in *definedness*, where
one order succeeds and another `REJECT`s; `NO_COMMON_SUCCESS` when every order rejects
everywhere, because equal failure is never permission to execute.

### 4.3 Execution gate

| | Reference | OrderLoom |
|---|---|---|
| Only certified proofs may run | `TOTAL_COMMUTE`, `PARTIAL_COMMUTE` | `TOTAL_CONFLUENT`, `PARTIAL_CONFLUENT` |
| Current-state check | `compose(...)` at `current` | `apply_sequence(...)` at `current` |
| Order choice | `reverse: bool` | `order`, a permutation of exactly the plan's changes |
| Single-use ticket | `consumed` on the pair | `consumed` on the plan |
| Event record | `pair, binding, reverse, before, after, actor, revision` | `plan, binding, order, before, after, actor, revision, at` (adds a timestamp) |
| Rejection is inert | state / revision / ticket untouched | identical |

### 4.4 Bindings and hashes

| | Reference | OrderLoom |
|---|---|---|
| `domain_hash` | `{id, owner, dimensions}` | `{id, owner, dimensions}` |
| `input_hash` | `{dimensions, instruction}` | `{dimensions, instruction}` |
| `behavior_hash` | `program_signature` (full-domain output vector) | `program_signature` |
| proof `binding` | `{space, domain, first, second, proof}` | `{space, domain, changes[], proof}` — `changes` holds the **full record** of each change, so the binding covers `input_hash`, `decision` and `behavior_hash` too |

### 4.5 Semantic consensus

The leader/validator structure is preserved: the leader runs `gl.nondet.exec_prompt`
inside `gl.vm.run_nondet_unsafe`; each validator derives its **own** program independently
and compares `program_signature` (the complete output vector over the domain — never the
syntax), then audits the program and quote against the original instruction. The only
difference is that `COMPILE_RULES` and the audit prompt were rewritten to cover `MUL` and
`SWAP`, including the `SWAP` distinct-key constraint.

### 4.6 Storage bound

Both designs store a space as one `pack`ed JSON string and read it back through a
`decode()` that rejects anything over 60,000 characters. The reference leaves the write
side unchecked, so an accumulated space can be stored larger than it can ever be read
back: from that point `get_space` and every later write fail with `JSON_BOUNDS` and the
space is dead. OrderLoom closes it in two moves:

| | Reference | OrderLoom |
|---|---|---|
| Write-side bound | none — `pack()` result assigned directly | `persist()` enforces the same `JSON_LIMIT` **before** the single storage assignment |
| Crossing the boundary | writes an unreadable record; the space is permanently poisoned | refused with `SPACE_TOO_LARGE`; storage stays byte-identical, so revision, current state and consumed tickets survive |
| Stored change record | `{instruction, input_hash, decision{status, program, quote}, behavior_hash}` | same, but `quote` is dropped — it was a second copy of up to 1000 characters, and the main reason records crossed the limit |
| Worst case at the documented caps | unreachable — `CHANGE_LIMIT` (16) is passed first | 45,747 of 60,000 characters, so every stated limit is reachable in one space |

The resulting guarantee is stated in `PROTOCOL.md` as an invariant rather than a hope:
every successful write leaves the space readable and writable, and a refused write
changes nothing. It is covered by `tests/test_storage.py`, which crosses the boundary
through the real write path instead of simulating it.

## 5. Limits and error codes

| | Reference | OrderLoom |
|---|---|---|
| Spaces / changes / proofs | 128 / 16 / 32 pairs | 128 / 16 / **16 plans** |
| Proof size | always 2 | 2–3 |
| Proof-specific codes | `PAIR_EXISTS`, `PAIR_LIMIT`, `CHANGE_PAIR`, `PAIR_BINDING`, `PAIR_CONSUMED`, `UNSAFE_REORDER` | `PLAN_EXISTS`, `PLAN_LIMIT`, `PLAN_SIZE`, `PLAN_CHANGES`, `PLAN_BINDING`, `PLAN_CONSUMED`, `UNSAFE_ORDER`, `EXEC_ORDER` |
| Shared codes | `OWNER_ONLY`, `STALE_REVISION`, `UNCOMPILED_CHANGE`, `CURRENT_STATE_REJECTED`, `SPACE_*`, `CHANGE_*`, `MODEL_*`, `OP_*`, `TEXT_*`, `INTEGER_*`, `JSON_BOUNDS`, `DUPLICATE_KEY`, `REFERENCE`, `DOMAIN_BOUND`, `DIMENSION_COUNT`, `INITIAL_SHAPE` | same, plus `OP_UNSUPPORTED`, `SWAP_SCHEMA` |

All error codes are **immutable strings** — they are the integration surface for clients
and tests.

## 6. Tests

| | Reference | OrderLoom |
|---|---|---|
| Test count | 11 (per its README) | **77** |
| Layout | single file | `test_semantics.py` (20) + `test_contract.py` (21) + `test_samples.py` (11) + `test_schema.py` (8) + `test_storage.py` (7) + `test_deployment.py` (10) |
| Exhaustive cross-check | 400 single-op pairs vs an independent transformer | **324 pairs** (SET/ADD/MUL/COPY/SWAP) vs a separately written transformer |
| `SWAP` boundary | n/a | covered |
| 3-change plans / 6 orders | n/a | covered |
| Sample harness | `examples/changes.json` + CI | `scripts/run_samples.py`, runnable directly, asserting every step |
| Schema integrity | n/a | `test_schema.py` keeps `schema.json` in step with the contract |
| Frontend analyzer | n/a | `frontend/src/lib/orderloom.ts` — TypeScript port of the deterministic core |

## 7. Deliberately preserved

- Storage layout, owner + revision gate, single-use ticket, atomic `REJECT`.
- Strict JSON parsing (duplicate keys blocked, booleans never coerced to integers, the
  quote must be a real contiguous excerpt of the instruction).
- Domain rules: 1–4 dimensions, width ≤ 8, ≤ 256 states, `min ∈ [-100, 100]`.
- Slugs `[a-z0-9-]{3,40}`, instructions 5–1000 characters, no control characters.
- No side effects beyond the contract: no network calls, no external IO, no arbitrary
  code execution; `now()` is used only to timestamp execution events.

## 8. Scope and limits

The proof is **bounded**: absolute within the declared domain and within the programs
consensus accepted. It is not a theorem about unbounded arithmetic, says nothing about
systems outside the contract, and does not turn unverified prose into real-world truth.
Semantic consensus can fail, disagree or be mistaken — this project does not change that
limit.
