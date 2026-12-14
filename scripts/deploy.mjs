#!/usr/bin/env node
/**
 * Deploy contracts/contract.py and rewrite deployment.json so the recorded
 * deployment always matches the source that produced it.
 *
 *   node contracts/scripts/deploy.mjs
 *
 * Environment
 *   ORDERLOOM_RPC     GenLayer node RPC   (default https://studio.genlayer.com/api)
 *   ORDERLOOM_CHAIN   studionet | localnet | … (default studionet)
 *   GENLAYER_PRIVATE_KEY  deployer key; generated and appended to .env if absent
 *
 * The script refuses to run when the source hash already matches the recorded
 * deployment, so re-running it is safe.
 */
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, existsSync, appendFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CONTRACT = path.join(ROOT, "contract.py");
const DEPLOYMENT = path.join(rootEnv(), "deployment.json");

function rootEnv() {
  return path.join(ROOT);
}

const RPC = process.env.ORDERLOOM_RPC || "https://studio.genlayer.com/api";
const CHAIN_NAME = process.env.ORDERLOOM_CHAIN || "studionet";

const sdk = await import("genlayer-js");

function fail(message) {
  console.error("error: " + message);
  process.exit(1);
}

function sha256(text) {
  return createHash("sha256").update(text, "utf8").digest("hex");
}

const ENV_PATH = path.join(ROOT, "..", ".env");

function envValue(name) {
  if (process.env[name]) return process.env[name];
  if (!existsSync(ENV_PATH)) return null;
  const found = readFileSync(ENV_PATH, "utf8")
    .split("\n")
    .filter((line) => line.startsWith(name + "="))
    .pop();
  return found ? found.slice(name.length + 1).trim() : null;
}

function resolveKey() {
  const existing = envValue("GENLAYER_PRIVATE_KEY");
  if (existing) return existing;
  const generated = sdk.generatePrivateKey();
  const line = `GENLAYER_PRIVATE_KEY=${generated}\n`;
  if (existsSync(ENV_PATH)) appendFileSync(ENV_PATH, line);
  else writeFileSync(ENV_PATH, `ORDERLOOM_RPC=${RPC}\n` + line);
  console.log("generated a deployer key and appended GENLAYER_PRIVATE_KEY to .env");
  console.log("keep that file server-side — it never belongs in a client bundle\n");
  return generated;
}

const source = readFileSync(CONTRACT, "utf8");
const sourceSha256 = sha256(source);
const previous = existsSync(DEPLOYMENT) ? JSON.parse(readFileSync(DEPLOYMENT, "utf8")) : {};

if (previous.sourceSha256 === sourceSha256 && previous.contract && !process.force) {
  console.log("source unchanged — deployment.json already records " + previous.contract);
  console.log("pass --force to redeploy the identical source.");
  if (!process.argv.includes("--force")) process.exit(0);
}

const chain = sdk.chains[CHAIN_NAME] ?? sdk.chains.studionet;
const key = resolveKey();
const account = sdk.createAccount(key.startsWith("0x") ? key : "0x" + key);
const client = sdk.createClient({ chain, account, endpoint: RPC });

console.log("network   ", CHAIN_NAME, "chain id", chain.id);
console.log("rpc       ", RPC);
console.log("deployer  ", account.address);
console.log("source    ", path.relative(process.cwd(), CONTRACT));
console.log("sha256    ", sourceSha256);

const balance = await client.getBalance({ address: account.address });
console.log("balance   ", balance, "wei");
if (balance === 0n) {
  console.log("funding from the Studio faucet …");
  try {
    await client.request({ method: "sim_fundAccount", params: [account.address, 20] });
    console.log("funded");
  } catch (e) {
    fail("could not fund the deployer: " + (e?.message ?? e));
  }
}

console.log("\nestimating fees …");
let fees;
try {
  fees = await client.estimateTransactionFees();
} catch (e) {
  fail("fee estimation failed: " + (e?.message ?? e));
}
console.log("fee value ", fees.feeValue, "wei");

console.log("submitting deploy …");
let hash;
try {
  hash = await client.deployContract({
    code: source,
    args: [],
    fees: { distribution: fees.distribution, feeValue: fees.feeValue },
  });
} catch (e) {
  fail("deploy rejected: " + (e?.message ?? e));
}
console.log("tx        ", hash);
console.log("waiting for FINALIZED …");

let receipt;
try {
  receipt = await client.waitForTransactionReceipt({
    hash,
    waitUntil: "finalized",
    interval: 3000,
    retries: 120,
  });
} catch (e) {
  fail("did not reach FINALIZED: " + (e?.message ?? e));
}

const address =
  receipt?.data?.contract_address ??
  receipt?.contractAddress ??
  receipt?.txDataDecoded?.contractAddress ??
  null;

// The deploy transaction carries the exact source bytes that went on-chain, so
// the recorded deployment can be proved to match the file in this repository.
const onChain = receipt?.data?.contract_code
  ? Buffer.from(receipt.data.contract_code, "base64").toString("utf8")
  : null;
const onChainSha256 = onChain ? sha256(onChain) : null;
if (onChainSha256 && onChainSha256 !== sourceSha256) {
  fail(`on-chain source (${onChainSha256}) does not match contract.py (${sourceSha256})`);
}
console.log("on-chain  ", onChainSha256 ? "source bytes match contract.py" : "not readable");

console.log("status    ", receipt?.statusName ?? receipt?.status);
console.log("contract  ", address ?? "(address not on the receipt — inspect it manually)");

if (!address) {
  console.log("\nreceipt keys:", Object.keys(receipt ?? {}).join(", "));
  fail("could not extract the deployed address");
}

const protocol = await client.readContract({ address, functionName: "get_protocol", args: [] });
const verified = JSON.parse(protocol);
if (verified.version !== "orderloom-1") {
  fail("deployed contract reports unexpected version " + verified.version);
}
console.log("verified  ", protocol);

const record = {
  name: "OrderLoom",
  version: verified.version,
  network: chain.name,
  chainId: chain.id,
  rpc: RPC,
  explorer: "https://explorer-studio.genlayer.com",
  contract: address,
  addressUrl: `https://explorer-studio.genlayer.com/address/${address}`,
  deployTransaction: hash,
  deployer: account.address,
  source: "contract.py",
  sourceSha256,
  schema: "schema.json",
  fixes: previous.fixes ?? [],
  limits: {
    jsonLimit: 60000,
    maxSpaces: verified.max_spaces,
    maxStates: verified.max_states,
    maxChanges: verified.max_changes,
    maxPlans: verified.max_plans,
    planSize: verified.plan_size,
    maxProgramSteps: verified.max_program_steps,
    operations: verified.operations,
  },
  methods: previous.methods ?? {
    write: ["create_space", "register_change", "analyze_plan", "execute_plan"],
    view: ["get_protocol", "list_spaces", "get_space"],
  },
  superseded: previous.contract && previous.contract !== address
    ? { contract: previous.contract, reason: previous.supersededReason ?? "source revision" }
    : previous.superseded,
};

writeFileSync(DEPLOYMENT, JSON.stringify(record, null, 2) + "\n");
console.log("\nwrote", path.relative(process.cwd(), DEPLOYMENT));
console.log("contract:", address);
