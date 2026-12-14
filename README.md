# OrderLoom — standalone GenLayer Intelligent Contract

OrderLoom is a **pure GenLayer Intelligent Contract**. It takes configuration changes
written as natural-language instructions, lets validators independently compile each
instruction into a bounded atomic program, then has deterministic code execute **every
permutation of the plan on every declared state** to certify that the plan converges
regardless of execution order.

There is no frontend in this folder — nothing else needs to be submitted. Everything
required to deploy and call the contract lives here.

## Deployed

| | |
|---|---|
| Network | Stable Studionet |
| Chain ID | **61999** |
| RPC | `https://studio.genlayer.com/api` |
| Contract | [`0x63C47dD169459B4119B75E9d0ede8a7256F5E26b`](https://explorer-studio.genlayer.com/address/0x63C47dD169459B4119B75E9d0ede8a7256F5E26b) |
| Version | `orderloom-1` |
| Record | [`deployment.json`](deployment.json) |

## Last update — 2026-12-13

**Live contract:** [`0x63C47dD169459B4119B75E9d0ede8a7256F5E26b`](https://explorer-studio.genlayer.com/address/0x63C47dD169459B4119B75E9d0ede8a7256F5E26b)
· chain 61999 · `orderloom-1` · source SHA-256
`722dfcf7f10144bbadbe320d6f8a8fd2db3ebfe9a0552545a9cea48e3af573c8` (verified against
the deployed bytes via `getContractCode`).

Fixed and updated in this release:

- **Fixed — space-size liveness (critical).** `decode()` rejects anything over
  `JSON_LIMIT`, but `_save()` used unbounded `pack()`, so an accumulated space could be
  stored larger than it could ever be read back. After that, `get_space` and every later
  write failed with `JSON_BOUNDS`. `persist()` now enforces the same `JSON_LIMIT` before
  the storage assignment, and `quote` is no longer stored twice. **Every successful write
  now leaves the space readable and writable; a write refused by the boundary changes
  nothing.**
- **Added — `scripts/deploy.mjs`.** Deploys, verifies the on-chain source bytes and
  rewrites `deployment.json` so the record always matches the source.
- **Added — `tests/test_storage.py` (7)** and **`tests/test_deployment.py` (10)**; suite
  now **77 tests**.
- **Fixed — fees.** Studionet rejects transactions without an explicit fee deposit, so
  every write path estimates them first.
- **Docs** — `PROTOCOL.md` (storage bound, `SPACE_TOO_LARGE`), `DEPLOYMENT.md`
  (source↔deployment verification, superseded table), `TESTING.md` (both new suites),
  `ARCHITECTURE-COMPARISON.md` (storage-bound difference).

Full repository changelog: [`../README.md`](../README.md).

## Layout

```
contracts/
├── contract.py              Intelligent Contract (single GenVM source file)
├── schema.json              positional method schema for genlayer-js / genlayer CLI
├── deployment.json          address · source SHA-256 · limits · recorded fixes
├── samples/
│   └── loom-space.json      domain + 10 instructions + 6 plans + 5 executions
├── scripts/
│   ├── run_samples.py       full lifecycle offline, asserting every documented outcome
│   ├── call.mjs             read / write the deployed contract
│   └── deploy.mjs           deploy + rewrite deployment.json
├── tests/
│   ├── host.py              mock GenLayer host (sender, timestamp, prompts, validator)
│   ├── test_semantics.py    20 deterministic-core tests
│   ├── test_contract.py     21 write-lifecycle tests
│   ├── test_samples.py      sample file integrity + expected proofs
│   ├── test_schema.py       schema.json ↔ contract signature agreement
│   ├── test_storage.py      space-size liveness + refusal atomicity
│   └── test_deployment.py   deployment.json ↔ contract.py ↔ default addresses
└── docs/
    ├── PROTOCOL.md              semantics, API, error codes, guarantees
    ├── TESTING.md               how to run and write tests
    ├── DEPLOYMENT.md            deploy, configure, submit
    └── ARCHITECTURE-COMPARISON.md   architecture / feature / contract comparison
```

## Run

```sh
cd contracts

# full unit test suite — stdlib only, no pip install, no network
python3 -m unittest discover -s tests -p "test_*.py" -v

# end-to-end sample lifecycle
python3 scripts/run_samples.py

# read the deployed contract (no key needed)
ORDERLOOM_CONTRACT=0x63C47dD169459B4119B75E9d0ede8a7256F5E26b \
  node scripts/call.mjs read get_protocol '[]'

# write (owner key required; keep it server-side)
ORDERLOOM_CONTRACT=0x63C47dD169459B4119B75E9d0ede8a7256F5E26b \
GENLAYER_PRIVATE_KEY=0x… \
  node scripts/call.mjs write create_space '["loom-lab","[…]","[0,0,0]"]'
```

Requirements: Python 3.11+ for tests and samples, Node 20+ for `call.mjs`. No model API
key, no database, no frontend is needed to verify the contract.

## Protocol limits

| Item | Value |
|---|---|
| Dimensions per space | 1–4, each width ≤ 8 |
| Legal states | ≤ 256 |
| Changes per space | 16, each 1–4 operations |
| Plan size | 2–3 changes (2 or 6 orders) |
| Plans per space | 16 |
| Spaces per contract | 128 |
| Stored space (`JSON_LIMIT`) | 60,000 characters — enforced by `persist()` before every write |
| Program language | `SET`, `ADD`, `MUL`, `COPY`, `SWAP` |
| Plan status | `TOTAL_CONFLUENT`, `PARTIAL_CONFLUENT`, `CONFLICT`, `NO_COMMON_SUCCESS` |

Semantics and API: [`docs/PROTOCOL.md`](docs/PROTOCOL.md).
Testing guide: [`docs/TESTING.md`](docs/TESTING.md).
Deployment guide: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

MIT. GenLayer identifies its respective project; this contract is independent.
