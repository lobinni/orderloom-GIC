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
| Contract | [`0x616878A688CB8DBa3E42eA390f2d236Da283C8a1`](https://explorer-studio.genlayer.com/address/0x616878A688CB8DBa3E42eA390f2d236Da283C8a1) |
| Version | `orderloom-1` |
| Record | [`deployment.json`](deployment.json) |

## Layout

```
contracts/
├── contract.py              Intelligent Contract (single GenVM source file)
├── schema.json              positional method schema for genlayer-js / genlayer CLI
├── deployment.json          deployed address, network and limit metadata
├── samples/
│   └── loom-space.json      domain + 10 instructions + 6 plans + 5 executions
├── scripts/
│   ├── run_samples.py       full lifecycle offline, asserting every documented outcome
│   └── call.mjs             read / write the deployed contract
├── tests/
│   ├── host.py              mock GenLayer host (sender, timestamp, prompts, validator)
│   ├── test_semantics.py    20 deterministic-core tests
│   ├── test_contract.py     21 write-lifecycle tests
│   ├── test_samples.py      sample file integrity + expected proofs
│   └── test_schema.py       schema.json ↔ contract signature agreement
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
ORDERLOOM_CONTRACT=0x616878A688CB8DBa3E42eA390f2d236Da283C8a1 \
  node scripts/call.mjs read get_protocol '[]'

# write (owner key required; keep it server-side)
ORDERLOOM_CONTRACT=0x616878A688CB8DBa3E42eA390f2d236Da283C8a1 \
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
| Program language | `SET`, `ADD`, `MUL`, `COPY`, `SWAP` |
| Plan status | `TOTAL_CONFLUENT`, `PARTIAL_CONFLUENT`, `CONFLICT`, `NO_COMMON_SUCCESS` |

Semantics and API: [`docs/PROTOCOL.md`](docs/PROTOCOL.md).
Testing guide: [`docs/TESTING.md`](docs/TESTING.md).
Deployment guide: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

MIT. GenLayer identifies its respective project; this contract is independent.
