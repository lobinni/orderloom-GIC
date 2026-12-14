# OrderLoom semantics and API

## Domain and program language

Dimensions are ordered `{key,description,min,max}` records. There are 1–4 distinct keys,
each width at most eight (`max ≤ min + 7`), with at most 256 combined states. `min` ranges
from -100 to 100, so `max` ranges from -100 to 107. State vectors follow dimension order.

A compiled operation has exactly `{op,target,value,source}`:

| op | Meaning | Fields |
|---|---|---|
| SET | Assign a literal integer | target key, value, source="" |
| ADD | Add a signed integer to the current target | target key, value, source="" |
| MUL | Multiply the current target by a signed integer | target key, value, source="" |
| COPY | Copy the current source value into the target | target key, source key, value=0 |
| SWAP | Exchange the current values of two variables | target key, source key, value=0 |

A program has 1–4 sequential operations. Integer literals are bounded to ±1,000,000.
After each step the target must remain inside its declared inclusive bounds; otherwise the
**entire** program rejects with no partial update. Intermediate out-of-domain values are
not allowed even if a later step would restore them.

`SWAP` is bounds-checked on both sides: the value moving into the target position must fit
the target's bounds and the value moving into the source position must fit the source's
bounds. A swap that would park an out-of-range value anywhere rejects atomically.

COPY and SWAP observe changes made by preceding steps. All rejection causes collapse into
one observable `REJECT` outcome for equivalence purposes; the failed intermediate state is
never observable.

`UNKNOWN` carries an empty program. Conditions, loops, division, unspecified amounts or
order, and unresolved variable references are unsupported rather than guessed. An explicit
out-of-range assignment may still be a KNOWN program — it simply rejects on every input.

## Independent consensus

The leader runs `gl.nondet.exec_prompt` inside `gl.vm.run_nondet_unsafe` and returns
`{status, program, quote}`. Each validator independently derives another program without
seeing the leader's answer, then compares `program_signature`: either `UNKNOWN` status, or
the output/`REJECT` result on **every** legal state. Finally it audits the candidate
program and quote against the complete original instruction and the fixed language rules.
Invalid schema, forged quotes, unsupported operations, or any behavioural mismatch reject
validation. Input commands cannot instruct validators to manufacture agreement.

Equivalent syntax is allowed; equal behaviour at only the current state is not enough.
This proof stays bounded to the declared domain and to the accepted interpretation.

## Plan proof

`confluence(programs, dims)` enumerates every permutation of the plan (2 or 6 orders) and,
for every declared state, runs each order atomically:

- `TOTAL_CONFLUENT`: every order succeeds everywhere and all outcomes are identical.
- `PARTIAL_CONFLUENT`: no state disagrees, at least one state succeeds for every order,
  and at least one state rejects for every order.
- `CONFLICT`: at least one starting state differs across orders in definedness or final
  value. `witness` gives that input, the order list and each order's outcome (`null` is an
  atomic REJECT).
- `NO_COMMON_SUCCESS`: every order rejects on every state. Equal rejection alone is never
  permission to execute.

`states_checked`, `orders_checked`, `convergent_states`, `witness` and `table_hash` are
deterministic outputs. `table_hash` covers the complete ordered `input/outcomes` table.

A plan binding covers the space ID, the domain hash, **every** registered change record
(instruction, input hash, decision, behaviour hash) and the full proof. The domain hash
covers space ID, owner and dimensions.

## Execution gate

Execution is owner-only, bound to the current **space revision** and the exact plan
binding. Only `TOTAL_CONFLUENT` and `PARTIAL_CONFLUENT` plans qualify, the supplied
`order` must be a permutation of exactly the plan's change references, and the chosen
order must still succeed at the current configuration. Success marks the ticket consumed
and appends one `before/after` event with the order, actor, resulting revision and
timestamp. A rejected call changes neither current state, revision, nor consumption.

The owner may analyse a different set of changes under a new plan reference to authorise
another application. Tickets stop accidental replay, not deliberate re-authorisation.

## Storage bound

`decode()` refuses any JSON string longer than `JSON_LIMIT` (60,000 characters), and every
space is stored as one `pack`ed JSON string. Two rules keep those facts compatible:

1. **`persist()` enforces the same `JSON_LIMIT` before the single storage assignment.**
   A write that would push a space past the boundary is refused with `SPACE_TOO_LARGE`
   while the stored record is still untouched, so the space keeps its previous revision,
   current state, changes, plans and consumed tickets — still readable, still writable.
   `pack()` itself stays unbounded so hashing a large behaviour table can never fail.
2. **`register_change` stores the verdict and the program, not the `quote`.** The quote
   is bound to the instruction by `parse_program` and never read again; keeping a second
   copy of up to 1000 characters — roughly twice that once JSON-escaped — is what drove
   accumulated spaces past the limit before `CHANGE_LIMIT` was ever reached.
   `behavior_hash` is computed from the full decision and is unchanged.

The consequence is a liveness guarantee rather than a best effort:

> Every successful write leaves the space readable and writable. A write refused by the
> size boundary changes nothing at all.

Worst-case occupancy at the documented caps — 16 changes with 1000-character
escape-heavy instructions, 16 plans with witnesses, 16 execution events — measures
45,747 characters against the 60,000 limit, so every stated limit is reachable in a
single space.

A refusal is not a partial failure: `execute_plan` refuses before the ticket is marked
consumed and before `current` moves, exactly as it does for `UNSAFE_ORDER`.

## API

| Write | Positional arguments |
|---|---|
| create_space | reference, domain, initial |
| register_change | sid, expected_revision, reference, instruction |
| analyze_plan | sid, expected_revision, reference, changes |
| execute_plan | sid, expected_revision, reference, binding, order |

| View | Arguments |
|---|---|
| get_protocol | — |
| list_spaces | — |
| get_space | sid |

All post-creation writes require the actual owner signature. `domain` and `initial` are
JSON strings: an array of dimension records and an integer array in dimension order.
`changes` and `order` are JSON string arrays of change references (2–3 entries for
`changes`; `order` must be a permutation of the analysed plan's references). Instruction is
5–1000 characters. References and variable keys use lowercase `[a-z0-9-]{3,40}`.
Duplicate JSON keys, numeric booleans, floats, reused references, unknown changes and
stale revisions are rejected.

```sh
node contracts/scripts/call.mjs read get_protocol '[]'
node contracts/scripts/call.mjs read get_space '["0xowner:loom-lab"]'
```

For writes use `call.mjs write` with the exact positional array from `schema.json`, your
securely provisioned owner key, and zero attached value. Require `FINALIZED` and inspect
the latest-final state rather than only the transaction return.

## Error codes

| Group | Codes |
|---|---|
| Space | `SPACE_NOT_FOUND`, `SPACE_EXISTS`, `SPACE_LIMIT`, `INITIAL_SHAPE` |
| Authorization | `OWNER_ONLY`, `STALE_REVISION` |
| Domain | `DIMENSION_COUNT`, `DIMENSION_SCHEMA`, `DOMAIN_BOUND`, `INTEGER_BOUNDS`, `TEXT_BOUNDS`, `TEXT_CONTROL`, `REFERENCE` |
| Changes | `CHANGE_EXISTS`, `CHANGE_LIMIT`, `UNCOMPILED_CHANGE` |
| Plans | `PLAN_EXISTS`, `PLAN_LIMIT`, `PLAN_SIZE`, `PLAN_CHANGES` |
| Execution | `PLAN_NOT_FOUND`, `PLAN_BINDING`, `PLAN_CONSUMED`, `UNSAFE_ORDER`, `EXEC_ORDER`, `CURRENT_STATE_REJECTED` |
| Model output | `MODEL_SCHEMA`, `MODEL_STATUS`, `MODEL_QUOTE`, `UNKNOWN_PROGRAM`, `PROGRAM_SIZE`, `OP_SCHEMA`, `OP_UNSUPPORTED`, `OP_TARGET`, `COPY_SCHEMA`, `SWAP_SCHEMA`, `LITERAL_SCHEMA` |
| Encoding | `JSON_BOUNDS`, `DUPLICATE_KEY` |
| Storage | `SPACE_TOO_LARGE` — the write would make the space unreadable; refused before anything is stored |

## Limits

| Limit | Value |
|---|---|
| Spaces per contract | 128 |
| Stored space (`JSON_LIMIT`) | 60,000 characters, enforced by `persist()` before every write |
| Dimensions per space | 1–4 |
| States per space | 256 |
| Changes per space | 16 |
| Plans per space | 16 |
| Plan size | 2–3 |
| Steps per program | 4 |

## GenLayer references

- [Equivalence Principle and substantive independent validators](https://docs.genlayer.com/developers/intelligent-contracts/equivalence-principle)
- [Stable network configuration](https://docs.genlayer.com/developers/intelligent-contracts/deploying/network-configuration)
