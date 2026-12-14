# Deployment and submission guide

This project is **frontend-free**. Everything you submit to GenLayer lives in
`contracts/` — one source file plus its schema. The optional console in `../frontend/`
only talks to an address that has already been deployed.

## 1. Current deployment

| | |
|---|---|
| Network | Stable Studionet |
| Chain ID | **61999** |
| RPC | `https://studio.genlayer.com/api` |
| Explorer | `https://explorer-studio.genlayer.com` |
| Contract | [`0x63C47dD169459B4119B75E9d0ede8a7256F5E26b`](https://explorer-studio.genlayer.com/address/0x63C47dD169459B4119B75E9d0ede8a7256F5E26b) |
| Version | `orderloom-1` |
| Machine-readable record | [`deployment.json`](../deployment.json) |

Verify it in one command — no key, no transaction:

```sh
ORDERLOOM_CONTRACT=0x63C47dD169459B4119B75E9d0ede8a7256F5E26b \
  node contracts/scripts/call.mjs read get_protocol '[]'
```

Expected:

```json
{"chain_id":61999,"external_side_effects":false,"max_changes":16,"max_plans":16,
 "max_program_steps":4,"max_spaces":128,"max_states":256,
 "operations":["SET","ADD","MUL","COPY","SWAP"],"plan_size":[2,3],
 "safe_statuses":["TOTAL_CONFLUENT","PARTIAL_CONFLUENT"],"version":"orderloom-1"}
```

### Source ↔ deployment match

`deployment.json` records the SHA-256 of the repository file. The deployed contract can
be read back **as source** with `getContractCode`, so the match is checkable at any time
without trusting anyone's word:

```sh
node -e '
const {createAccount,createClient,chains}=require("genlayer-js"),fs=require("fs"),c=require("crypto");
const cl=createClient({chain:chains.studionet,account:createAccount(),endpoint:"https://studio.genlayer.com/api"});
(async()=>{
  const norm=s=>s.replace(/\r\n/g,"\n");
  const h=s=>c.createHash("sha256").update(s,"utf8").digest("hex");
  const onchain=await cl.getContractCode("0x63C47dD169459B4119B75E9d0ede8a7256F5E26b");
  const local=fs.readFileSync("contracts/contract.py","utf8");
  console.log("normalized equal :", norm(onchain)===norm(local));
  console.log("sha on-chain     :", h(norm(onchain)));
  console.log("sha repository   :", h(norm(local)));
})();'
```

Expected:

```
normalized equal : true
sha on-chain     : 722dfcf7f10144bbadbe320d6f8a8fd2db3ebfe9a0552545a9cea48e3af573c8
sha repository   : 722dfcf7f10144bbadbe320d6f8a8fd2db3ebfe9a0552545a9cea48e3af573c8
```

**Line endings.** The on-chain copy is CRLF (18,415 bytes) while the repository file is
LF (17,991 bytes) — a checkout/deploy conversion, not a code change. The two are
identical after normalization; `sourceSha256` records that normalized hash, and the raw
on-chain hash is `8abbab7b674935e0c905168f634fedd1d62b2fde92fccbdfcf14bc6f176679b2`.

`contracts/tests/test_deployment.py` re-hashes `contract.py` against `sourceSha256` and
re-derives the limits, the method surface and the default addresses, so the record cannot
silently drift from the source it claims to describe.

### Superseded deployment

| Contract | Source | Why it was replaced | Action |
|---|---|---|---|
| [`0xb2782a4A5648E06433182AF07d298897747eA46D`](https://explorer-studio.genlayer.com/address/0xb2782a4A5648E06433182AF07d298897747eA46D) | corrected (`orderloom-1`) | superseded by the current deployment | safe to read, no longer authoritative |
| [`0x616878A688CB8DBa3E42eA390f2d236Da283C8a1`](https://explorer-studio.genlayer.com/address/0x616878A688CB8DBa3E42eA390f2d236Da283C8a1) | pre-fix | `_save()` used `pack()` with no size check, so an accumulated space could exceed what `decode()` accepts and become permanently unreadable (`JSON_BOUNDS`) | **do not write to it** |

### Live verification of the current deployment

| Check | Result |
|---|---|
| `getContractCode` | source identical to `contract.py` after line-ending normalization |
| `get_protocol` | `version: orderloom-1`, `chain_id: 61999`, all limits as recorded |
| `list_spaces` (fresh) | `[]` before the smoke test |
| `create_space` | execution outcome `Accepted` |
| `list_spaces` (after) | returns the created space at `revision 0` |
| `get_space` | returns the full record, `revision 0`, empty `changes` / `plans` / `executions` |

The size boundary itself is covered offline by `tests/test_storage.py`, which crosses
`JSON_LIMIT` through the real write path — an on-chain crossing would need fifteen
1000-character registrations and proves nothing extra.

## 2. Requirements

| Component | Version |
|---|---|
| Python | 3.11+ (tests and offline samples) |
| Node.js | 20+ (`scripts/call.mjs`, genlayer-js) |
| GenLayer CLI (recommended) | `genlayer` — `deploy`, `call`, `write`, `estimate-fees`, `schema` |
| Network | Stable Studionet, Chain ID 61999 |

No model API key, no database and no frontend are required to deploy or verify the
contract.

## 3. Environment

Set these in your shell (recommended) or in a local `.env` you never commit:

```sh
export ORDERLOOM_RPC=https://studio.genlayer.com/api
export ORDERLOOM_CHAIN=studionet
export ORDERLOOM_CONTRACT=0x63C47dD169459B4119B75E9d0ede8a7256F5E26b
export GENLAYER_PRIVATE_KEY=0x…          # owner key, writes only
```

`ORDERLOOM_*` are safe to expose. `GENLAYER_PRIVATE_KEY` is a server-side secret — the
console reads it only inside `/api/contract/write` and never serialises it to the client.

## 4. Verify before deploying a new revision

```sh
cd contracts
python3 -m unittest discover -s tests -p "test_*.py" -v   # 77 tests
python3 scripts/run_samples.py                            # documented lifecycle
```

Both must be green before you submit anything.

## 5. Deploy

```sh
# scripted: deploys, verifies the on-chain source bytes, rewrites deployment.json
node contracts/scripts/deploy.mjs              # no-op when the source hash already matches
node contracts/scripts/deploy.mjs --force      # redeploy the identical source

# or by hand
genlayer deploy --contract contracts/contract.py --rpc "$ORDERLOOM_RPC"
genlayer schema <CONTRACT_ADDRESS> --rpc "$ORDERLOOM_RPC"   # compare with schema.json
```

`deploy.mjs` funds a fresh deployer from the Studio faucet when needed, estimates fees,
waits for `FINALIZED`, decodes `data.contract_code` to prove the deployed bytes match
`contract.py`, reads `get_protocol` back, and only then rewrites `deployment.json` with
the address, the transaction hash and the source SHA-256. If the source is unchanged it
refuses to spend a transaction unless you pass `--force`.

After a manual deploy, update `deployment.json`, `ORDERLOOM_CONTRACT` and the defaults in
`../frontend/src/lib/genlayer.ts` with the new address.

**Studionet requires an explicit fee deposit on every transaction.** All three write
paths estimate them — `deploy.mjs`, `scripts/call.mjs` and the console's
`src/lib/genlayer.ts` — via `estimateTransactionFeesForWrite()`; omitting `fees` makes
the node reject the call with `fees are required on this chain`.

The first line of `contract.py` is a runtime dependency pin:

```
# { "Depends": "py-genlayer:…" }
```

That pins the **py-genlayer** runtime library (infrastructure, not project code). If your
toolchain expects a different pin, take the recommended one from the GenLayer
documentation and update that line before deploying.

## 6. Reads — no key

```sh
node contracts/scripts/call.mjs read get_protocol '[]'
node contracts/scripts/call.mjs read list_spaces '[]'
node contracts/scripts/call.mjs read get_space '["<owner>:loom-lab"]'
```

`call.mjs read` issues a read-only `readContract` through genlayer-js: nothing is signed,
nothing costs gas, no transaction is created.

## 7. Writes — owner key required

Every write after `create_space` must carry the owner's signature **and** the exact
`expected_revision`:

```sh
# 1. create a space: reference, domain (JSON), initial (JSON)
node contracts/scripts/call.mjs write create_space \
  '["loom-lab","[{\"key\":\"threads\",\"description\":\"Number of parallel weave threads.\",\"min\":0,\"max\":3}]","[0]"]'

# 2. register an instruction (validators compile it independently)
node contracts/scripts/call.mjs write register_change \
  '["0x…:loom-lab",0,"set-threads","Set threads to 3."]'

# 3. prove a plan (changes is a JSON array string of 2–3 references)
node contracts/scripts/call.mjs write analyze_plan \
  '["0x…:loom-lab",1,"flat","[\"set-threads\",\"set-tension\"]"]'

# 4. execute one certified permutation
node contracts/scripts/call.mjs write execute_plan \
  '["0x…:loom-lab",3,"flat","<binding>","[\"set-tension\",\"set-threads\"]"]'
```

`call.mjs write` signs locally with genlayer-js, attaches zero value and waits for
`FINALIZED`. Always require `FINALIZED` **and** re-read `get_space` — do not trust the
transaction return value alone.

## 8. Lifecycle and common rejections

| Step | Error | Cause |
|---|---|---|
| `create_space` | `SPACE_EXISTS`, `REFERENCE`, `DOMAIN_BOUND` | duplicate slug, slug not `[a-z0-9-]{3,40}`, domain over 256 states |
| `register_change` | `OWNER_ONLY`, `STALE_REVISION`, `CHANGE_EXISTS` | wrong signer, reused revision, duplicate reference |
| `analyze_plan` | `PLAN_CHANGES`, `UNCOMPILED_CHANGE` | missing/duplicate/unknown change reference, change still `UNKNOWN` |
| `execute_plan` | `PLAN_BINDING`, `PLAN_CONSUMED`, `UNSAFE_ORDER`, `CURRENT_STATE_REJECTED`, `EXEC_ORDER` | binding mismatch (usually copied wrong), ticket already used, plan is `CONFLICT`/`NO_COMMON_SUCCESS`, current state rejects, `order` is not a permutation of the plan |

There is **no administrator override** for `UNKNOWN` or `CONFLICT`: register a correct
instruction or choose a different plan.

## 9. Submitting a full acceptance pass

A useful acceptance sequence against the deployed contract:

1. `create_space` → `FINALIZED`, then `get_space` shows `revision: 0`.
2. `register_change` × 4 → each `FINALIZED`; `get_space` shows `decision.status` and
   `behavior_hash`.
3. `analyze_plan` for a known-total, a known-partial and a known-conflict combination →
   read back `proof.status`, `states_checked`, `orders_checked`, `table_hash`.
4. `execute_plan` on the total plan → `FINALIZED`, `current` changed, `consumed: true`.
5. Replay the same plan → must reject with `PLAN_CONSUMED` and leave `current` unchanged.
6. Execute the conflict plan → must reject with `UNSAFE_ORDER`, ticket untouched.
7. Re-use an old revision → must reject with `STALE_REVISION`.
8. Send any write from a non-owner account → must reject with `OWNER_ONLY`.

Record the transaction hashes alongside `deployment.json`.

## 10. Console integration

The optional console in `../frontend/` needs only the address:

| Route | Behaviour |
|---|---|
| `GET /api/contract/status` | reports which variables are set and reads `get_protocol()` |
| `POST /api/contract/read` | proxies a view call |
| `POST /api/contract/write` | signs, submits, waits, journals to PostgreSQL |
| `GET /api/journal` | lists prior submissions |

Set `ORDERLOOM_CONTRACT` (defaults to the deployed address above) and
`GENLAYER_PRIVATE_KEY` for writes; no contract code is ever shipped from the frontend.
