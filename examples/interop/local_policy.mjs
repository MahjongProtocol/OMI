// A trusted Node.js host exchanges JSONL with the local OMI CLI.
// Only input is forwarded to the policy. The archive and tickets stay with the host.
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createInterface } from "node:readline";
import assert from "node:assert/strict";

const source = new URL("../../conformance/riichi-held.json", import.meta.url);
const fixture = JSON.parse(await readFile(source, "utf8"));
const python = process.argv[2] || "python3";
const session = spawn(python, ["-m", "omi", "agent", "--player", "0",
  "--rules", "builtin:riichi4-reference", "--objective", "1146", "--chip-pt", "3"],
  { stdio: ["pipe", "pipe", "inherit"] });
const finished = once(session, "close");
const lines = createInterface({ input: session.stdout, crlfDelay: Infinity })[Symbol.asyncIterator]();

async function exchange(body) {
  session.stdin.write(JSON.stringify(body) + "\n");
  const next = await lines.next();
  if (next.done) throw new Error("Unexpected end of the local OMI session");
  return JSON.parse(next.value);
}

function policy(input) {
  assert.equal(input.observation.player, 0);
  assert.equal(input.objective.chip_pt, 3);
  // A deliberately simple example chooses a held copy when both origins exist.
  return input.candidates.findIndex(action => action.type === "discard" && !action.tsumogiri);
}

try {
  await exchange({ op: "feed", events: fixture.events.slice(0, 3) });
  const candidates = [
    { type: "discard", tile: "7m", tsumogiri: true },
    { type: "discard", tile: "7m", tsumogiri: false }
  ];
  const { request_id, input } = await exchange({ op: "request", candidates });
  const index = policy(input);
  const prediction = await exchange({
    op: "prediction", request_id,
    estimate: {
      model_ref: { id: "example.held", revision: "1" },
      perspective: "actor", metric: "selection_probability", scale: 1,
      amounts: input.candidates.map((_, i) => Number(i === index))
    }
  });
  assert.deepEqual(prediction.analysis.objective, input.objective);
  assert.deepEqual(prediction.analysis.entries[index], { action: input.candidates[index], amount: 1 });
  const { proposal } = await exchange({ op: "submit", request_id, index });
  assert.deepEqual(proposal, fixture.analyses[0].response.value);
  const { analysis } = await exchange({ op: "evidence", request_id, basis: "simulation", resolution: "applied" });
  assert.deepEqual(analysis, fixture.analyses[0]);
  await exchange({ op: "feed", events: fixture.events.slice(3) });
  console.log(JSON.stringify({ actor: input.observation.player, index, label: proposal, verified: true }));
} finally {
  session.stdin.end();
  const [code] = await finished;
  if (code !== 0) process.exitCode = 1;
}
