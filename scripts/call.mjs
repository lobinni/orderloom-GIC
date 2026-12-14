#!/usr/bin/env node
/**
 * OrderLoom CLI — submit and read the standalone Intelligent Contract.
 *
 *   node contracts/scripts/call.mjs read  get_protocol '[]'
 *   node contracts/scripts/call.mjs read  list_spaces '[]'
 *   node contracts/scripts/call.mjs read  get_space '["0xabc…:loom-lab"]'
 *   node contracts/scripts/call.mjs write create_space '["loom-lab","[...]","[0,0,0]"]'
 *
 * Environment
 *   ORDERLOOM_CONTRACT      deployed contract address (required)
 *   ORDERLOOM_RPC           GenLayer node RPC   (default https://studio.genlayer.com/api)
 *   ORDERLOOM_CHAIN         studionet | localnet | studioDevnet | testnet*  (default studionet)
 *   GENLAYER_PRIVATE_KEY    owner key, required for `write` only
 *
 * Reads are dependency-free JSON-RPC calls; writes go through genlayer-js so the
 * transaction is signed locally and waited on until FINALIZED.
 */
const [, , mode, method, argsJson] = process.argv;

const RPC = process.env.ORDERLOOM_RPC || "https://studio.genlayer.com/api";
const DEPLOYED = "0x63C47dD169459B4119B75E9d0ede8a7256F5E26b";
const ADDRESS = process.env.ORDERLOOM_CONTRACT || DEPLOYED;

function fail(message) {
  console.error("error: " + message);
  process.exit(1);
}

function parseArgs(raw) {
  if (raw === undefined || raw === "") return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) fail("arguments must be a JSON array, e.g. '[\"a\",\"b\"]'");
    return parsed;
  } catch (error) {
    fail("invalid JSON arguments: " + error.message);
  }
}

let sdkPromise = null;

async function sdk() {
  if (!sdkPromise) {
    sdkPromise = import("genlayer-js").catch(() =>
      fail("genlayer-js is not installed — run `npm install` in the project root first"),
    );
  }
  return sdkPromise;
}

function chainOf(mod) {
  const name = process.env.ORDERLOOM_CHAIN || "studionet";
  const named = mod.chains;
  return named[name] ?? named.studionet;
}

/** Read-only call: no key, no gas, no transaction. Returns the raw return value. */
async function rpcRead(functionName, args) {
  const mod = await sdk();
  const client = mod.createClient({
    chain: chainOf(mod),
    account: mod.createAccount(),
    endpoint: RPC,
  });
  return client.readContract({
    address: ADDRESS,
    functionName,
    args,
  });
}

async function rpcWrite(functionName, args) {
  const key = process.env.GENLAYER_PRIVATE_KEY;
  if (!key) fail("GENLAYER_PRIVATE_KEY is required for writes (server-side secret, never commit it)");
  let sdk;
  try {
    sdk = await import("genlayer-js");
  } catch {
    fail("genlayer-js is not installed — run `npm install` in the project root first");
  }
  const chainName = process.env.ORDERLOOM_CHAIN || "studionet";
  const chain = sdk.chains[chainName];
  if (!chain) fail("unknown ORDERLOOM_CHAIN '" + chainName + "'");
  const account = sdk.createAccount(key.startsWith("0x") ? key : "0x" + key);
  const client = sdk.createClient({ chain, account, endpoint: RPC });
  // Studionet refuses any transaction without an explicit fee deposit.
  const fees = await client.estimateTransactionFeesForWrite({
    address: ADDRESS,
    functionName,
    args,
  });
  const hash = await client.writeContract({
    address: ADDRESS,
    functionName,
    args,
    value: 0n,
    fees: { distribution: fees.distribution, feeValue: fees.feeValue },
  });
  console.log("submitted " + hash + " — waiting for FINALIZED …");
  const receipt = await client.waitForTransactionReceipt({
    hash,
    status: "FINALIZED",
    interval: 3000,
    retries: 120,
  });
  return { hash, receipt };
}

async function main() {
  if (mode !== "read" && mode !== "write") fail("usage: call.mjs read|write <method> '<json args>'");
  if (!method) fail("missing method name");
  if (!ADDRESS) fail("ORDERLOOM_CONTRACT is not set");
  const args = parseArgs(argsJson);
  const result = mode === "read" ? await rpcRead(method, args) : await rpcWrite(method, args);
  console.log(typeof result === "string" ? result : JSON.stringify(result, null, 2));
}

main().catch((error) => fail(error.message || String(error)));
