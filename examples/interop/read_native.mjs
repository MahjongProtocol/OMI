#!/usr/bin/env node
// Independently authored exchange/lookup reader. No Python or scoring engine is used.
import fs from "node:fs";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

const WIRE = "0.2.0-draft.1";
const MAX_BYTES = 16 * 1024 * 1024;
const MAX_LINE = 1024 * 1024;
const MAX_DEPTH = 64;
const LANGUAGES = ["zh-Hans", "ja", "en"];

function fail(code, message) {
  const error = new Error(message);
  error.code = code;
  throw error;
}

// JSON.parse alone cannot reject duplicate members before values are overwritten.
function strictJSON(text) {
  if (text.startsWith("\uFEFF")) fail("invalid_utf8", "UTF-8 BOM is not permitted");
  let position = 0;
  const space = () => { while (/[\t\r\n ]/.test(text[position] ?? "x")) position++; };
  function string() {
    const start = position++;
    let escaped = false;
    while (position < text.length) {
      const current = text[position++];
      if (escaped) { escaped = false; continue; }
      if (current === "\\") { escaped = true; continue; }
      if (current !== '"') continue;
      let value;
      try { value = JSON.parse(text.slice(start, position)); }
      catch { fail("invalid_json", "Invalid JSON string"); }
      for (let index = 0; index < value.length; index++) {
        const code = value.charCodeAt(index);
        if (code >= 0xD800 && code <= 0xDBFF) {
          const next = value.charCodeAt(++index);
          if (!(next >= 0xDC00 && next <= 0xDFFF)) fail("invalid_unicode", "Unpaired surrogate");
        } else if (code >= 0xDC00 && code <= 0xDFFF) {
          fail("invalid_unicode", "Unpaired surrogate");
        }
      }
      return value;
    }
    fail("invalid_json", "Unterminated JSON string");
  }
  function value(depth = 0) {
    if (depth > MAX_DEPTH) fail("depth_limit", "JSON nesting exceeds the supported limit");
    space();
    const current = text[position];
    if (current === '"') return string();
    if (current === "{") {
      position++; space();
      const object = Object.create(null);
      if (text[position] === "}") { position++; return object; }
      while (true) {
        space();
        if (text[position] !== '"') fail("invalid_json", "Expected an object member");
        const key = string(); space();
        if (Object.hasOwn(object, key)) fail("duplicate_key", "Duplicate JSON member");
        if (text[position++] !== ":") fail("invalid_json", "Expected member separator");
        object[key] = value(depth + 1); space();
        if (text[position] === "}") { position++; return object; }
        if (text[position++] !== ",") fail("invalid_json", "Expected object delimiter");
      }
    }
    if (current === "[") {
      position++; space();
      const array = [];
      if (text[position] === "]") { position++; return array; }
      while (true) {
        array.push(value(depth + 1)); space();
        if (text[position] === "]") { position++; return array; }
        if (text[position++] !== ",") fail("invalid_json", "Expected array delimiter");
      }
    }
    for (const [word, parsed] of [["true", true], ["false", false], ["null", null]]) {
      if (text.startsWith(word, position)) { position += word.length; return parsed; }
    }
    const token = text.slice(position).match(/^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/);
    if (!token) fail("invalid_json", "Invalid JSON value");
    position += token[0].length;
    const parsed = Number(token[0]);
    if (!Number.isFinite(parsed)) fail("invalid_number", "JSON numbers must be finite");
    if (Number.isInteger(parsed) && !Number.isSafeInteger(parsed)) fail("unsafe_integer", "Unsafe JSON integer");
    return parsed;
  }
  const result = value(); space();
  if (position !== text.length) fail("invalid_json", "Unexpected trailing JSON content");
  return result;
}

function readText(filename) {
  const file = fs.openSync(filename, "r");
  try {
    const buffer = Buffer.alloc(MAX_BYTES + 1);
    let count = 0;
    while (count < buffer.length) {
      const next = fs.readSync(file, buffer, count, buffer.length - count, null);
      if (next === 0) break;
      count += next;
    }
    if (count > MAX_BYTES) fail("file_size_limit", "Input exceeds 16 MiB");
    try { return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(buffer.subarray(0, count)); }
    catch { fail("invalid_utf8", "Invalid UTF-8 input"); }
  } finally { fs.closeSync(file); }
}

function object(value, required, optional = []) {
  if (!value || typeof value !== "object" || Array.isArray(value)) fail("invalid_shape", "Expected an object");
  if (required.some(key => !Object.hasOwn(value, key))) fail("invalid_shape", "Missing object member");
  if (Object.keys(value).some(key => !required.includes(key) && !optional.includes(key))) fail("invalid_shape", "Unknown object member");
}
function mapping(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function token(value) {
  return typeof value === "string" && value.length > 0 && [...value].length <= 256;
}

function reference(value) {
  object(value, ["id", "revision"]);
  if (!token(value.id) || !token(value.revision)) {
    fail("invalid_reference", "References require nonempty id and revision");
  }
}
function equal(left, right) {
  if (left === right) return true;
  if (!left || !right || typeof left !== "object" || typeof right !== "object") return false;
  if (Array.isArray(left) !== Array.isArray(right)) return false;
  const keys = Object.keys(left);
  return keys.length === Object.keys(right).length && keys.every(key => Object.hasOwn(right, key) && equal(left[key], right[key]));
}
function readJSON(filename) { return strictJSON(readText(filename)); }

function loadDefinitions(directory) {
  const catalogs = {};
  for (const name of ["awards", "labels", "units", "provider_bindings"]) {
    catalogs[name] = readJSON(path.join(directory, "catalogs", `${name}.json`));
    if (catalogs[name].revision !== "1") fail("catalog_revision", "Only catalog revision 1 is supported");
  }
  const profiles = ["riichi4-reference", "riichi4-fu2", "riichi4-no-open-tanyao", "riichi3-reference"]
    .map(name => readJSON(path.join(directory, "rules", "native", `${name}.json`)));
  return { catalogs, profiles };
}

// Configured snapshots contain only ASCII keys, enum values, integers and booleans.
function ordered(value) {
  if (Array.isArray(value)) return value.map(ordered);
  if (!mapping(value)) return value;
  return Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])]));
}

function checkProfile(profile, definitions) {
  object(profile, ["id", "revision", "family", "players", "tile_inventory_ref", "modules", "provenance"]);
  reference({ id: profile.id, revision: profile.revision });
  if (!token(profile.family) || !mapping(profile.provenance) || !Number.isSafeInteger(profile.players) || profile.players < 1) {
    fail("invalid_profile", "Profile must declare a family and player count");
  }
  reference(profile.tile_inventory_ref);
  if (!profile.modules || Array.isArray(profile.modules) || typeof profile.modules !== "object") fail("invalid_profile", "Expected module snapshots");
  for (const module of Object.values(profile.modules)) {
    object(module, ["id", "revision", "parameters"]);
    reference({ id: module.id, revision: module.revision });
    if (!module.parameters || typeof module.parameters !== "object" || Array.isArray(module.parameters)) fail("invalid_profile", "Expected module parameters");
  }
  if (profile.id.startsWith("omi.riichi.configured.")) {
    const snapshot = { ...profile, id: "omi.riichi.configured" };
    delete snapshot.provenance;
    const digest = createHash("sha256").update(JSON.stringify(ordered(snapshot))).digest("hex");
    if (profile.id !== snapshot.id + "." + digest) fail("profile_identity_conflict", "Rule snapshot mismatch");
  }
  const builtin = definitions.profiles.find(item => item.id === profile.id && item.revision === profile.revision);
  if (builtin) {
    for (const key of ["revision", "family", "players", "tile_inventory_ref", "modules"]) {
      if (!equal(profile[key], builtin[key])) fail("profile_identity_conflict", "Built-in identity cannot change its semantic snapshot");
    }
  }
}

function readDocument(filename) {
  const text = readText(filename);
  if (path.extname(filename).toLowerCase() !== ".jsonl") return strictJSON(text);
  const lines = text.endsWith("\n") ? text.slice(0, -1).split("\n") : text.split("\n");
  const entries = lines.map(line => {
    if (!line.trim()) fail("jsonl_blank_line", "Blank JSONL lines are not permitted");
    if (Buffer.byteLength(line, "utf-8") > MAX_LINE) fail("line_size_limit", "JSONL line exceeds 1 MiB");
    return strictJSON(line);
  });
  const manifest = entries.shift(); object(manifest, ["type", "record"]);
  if (manifest.type !== "manifest") fail("jsonl_manifest", "First entry must be a manifest");
  if (Object.hasOwn(manifest.record, "events") || Object.hasOwn(manifest.record, "analyses")) fail("jsonl_manifest", "Manifest omits events and analyses");
  const record = { ...manifest.record, events: [], analyses: [] };
  let analysisStarted = false;
  for (const entry of entries) {
    if (entry.type === "event") {
      object(entry, ["type", "event"]);
      if (analysisStarted) fail("jsonl_order", "Events must precede analyses");
      record.events.push(entry.event);
    } else if (entry.type === "analysis") {
      object(entry, ["type", "analysis"]); analysisStarted = true; record.analyses.push(entry.analysis);
    } else fail("jsonl_envelope", "Unknown JSONL envelope");
  }
  return record;
}

function projectResult(result, definitions, language) {
  if (result.format_version !== WIRE || result.type !== "hand_value_result") fail("unsupported_result", "Expected native hand-value result");
  reference(result.profile_ref);
  if (result.status !== "success") {
    if (!["unsupported", "insufficient_information", "invalid_hand", "no_yaku"].includes(result.status)
        || !Array.isArray(result.awards) || result.awards.length || result.payments != null) {
      fail("invalid_result", "Inconsistent unavailable result");
    }
    return { status: result.status, profile_ref: result.profile_ref, module_refs: result.module_refs,
      units_ref: result.units_ref, awards: [], totals: result.totals ?? null };
  }
  reference(result.units_ref);
  if (!equal(result.units_ref, { id: definitions.catalogs.units.id, revision: "1" })) fail("units_reference", "Unsupported units catalog reference");
  if (!Array.isArray(result.awards)) fail("invalid_result", "Awards must be an array");
  if (!result.module_refs || typeof result.module_refs !== "object") fail("invalid_result", "Missing result module references");
  for (const module of Object.values(result.module_refs)) reference(module);
  const requested = result.profile_evidence?.requested;
  if (requested) {
    checkProfile(requested, definitions);
    if (!equal(result.profile_ref, { id: requested.id, revision: requested.revision })) fail("profile_reference", "Result and requested profile references differ");
  }
  const catalogs = definitions.catalogs;
  const awards = result.awards.map(award => {
    reference(award.definition_ref);
    const concept = catalogs.awards.concepts.find(item => item.id === award.concept_id);
    const definition = catalogs.awards.definitions.find(item => equal({ id: item.id, revision: item.revision }, award.definition_ref));
    if (!concept || !definition || definition.concept_id !== award.concept_id) fail("award_reference", "Unresolved or conflicting canonical award definition");
    if (!Number.isSafeInteger(award.amount) || award.amount < 0) fail("invalid_award", "Award amount must be a nonnegative safe integer");
    if (award.role !== definition.role || award.unit !== definition.valuation.unit) fail("award_unit", "Award role or unit conflicts with definition");
    if (!catalogs.units.units.some(item => item.id === award.unit)) fail("award_unit", "Unknown award unit");
    if (result.module_refs.hand_value && !equal(definition.module_ref, result.module_refs.hand_value)) fail("award_module", "Definition belongs to a different hand module");
    const labels = catalogs.labels.entries.find(item => item.concept_id === award.concept_id);
    if (!labels?.labels[language]) fail("award_label", "Canonical concept has no requested label");
    const native = award.native;
    const binding = native && native.binding_revision === "1" ? catalogs.provider_bindings.bindings.find(item =>
      item.provider.id === native.provider_id && item.provider.version === native.provider_version && item.native.id === native.id
    ) ?? null : null;
    if (binding && (binding.concept_id !== award.concept_id || !equal(binding.definition_ref, award.definition_ref))) {
      fail("native_mapping_conflict", "Native code conflicts with canonical identity");
    }
    return { concept_id: award.concept_id, definition_ref: award.definition_ref, amount: award.amount,
      unit: award.unit, role: award.role, language, label: labels.labels[language],
      native_binding: binding ? { provider: binding.provider, native_id: binding.native.id, binding_revision: "1", coverage: binding.coverage.relation } : null,
      native_mapping_verified: binding !== null };
  });
  return { status: result.status, profile_ref: result.profile_ref, module_refs: result.module_refs,
    units_ref: result.units_ref, awards, totals: result.totals ?? null };
}

function checkArchive(document, definitions) {
  object(document, ["format", "format_version", "record_id", "rules", "participants",
    "events", "source", "profiles", "extensions", "analyses"]);
  if (document.format !== "omi" || !token(document.record_id) || !mapping(document.source)) {
    fail("invalid_header", "Invalid OMI archive header");
  }
  checkProfile(document.rules, definitions);
  const { profiles, participants, events, analyses, extensions } = document;
  const { players } = document.rules;
  if (![profiles, participants, events, analyses, extensions].every(Array.isArray)) {
    fail("invalid_header", "Expected archive arrays");
  }
  if (!profiles.every(token) || new Set(profiles).size !== profiles.length
      || !profiles.includes("core.record")
      || (profiles.includes("riichi3.record") && players !== 3)
      || (profiles.includes("riichi4.record") && players !== 4)) {
    fail("reference.profile", "Invalid profile declaration");
  }
  const seats = new Set();
  for (const seat of participants) {
    object(seat, ["seat"], ["id", "name", "source"]);
    if (!Number.isSafeInteger(seat.seat) || seat.seat < 0 || seat.seat >= players
        || ("id" in seat && !token(seat.id)) || ("name" in seat && typeof seat.name !== "string")
        || ("source" in seat && !mapping(seat.source))) fail("reference.seats", "Invalid participant");
    seats.add(seat.seat);
  }
  if (participants.length !== players || seats.size !== players) fail("reference.seats", "Invalid seat set");
  const ids = new Set();
  for (const [i, event] of events.entries()) {
    object(event, ["event_id", "seq", "type", "data"], ["source"]);
    if (!token(event.event_id) || !token(event.type) || !mapping(event.data)
        || ("source" in event && !mapping(event.source))) fail("invalid_event_envelope", "Invalid event envelope");
    if (event.seq !== i) fail("reference.sequence", "Invalid sequence");
    if (ids.has(event.event_id)) fail("reference.event_id", "Duplicate event");
    ids.add(event.event_id);
  }
  const extensionIds = new Set();
  for (const item of extensions) {
    object(item, ["id", "version", "scope", "critical", "data"]);
    const key = JSON.stringify([item.id, item.version]);
    if (!token(item.id) || !token(item.version) || !["annotation", "semantic"].includes(item.scope)
        || typeof item.critical !== "boolean" || !mapping(item.data) || extensionIds.has(key)) {
      fail("reference.extension_id", "Invalid or duplicate extension");
    }
    extensionIds.add(key);
  }
  const analysisIds = new Set();
  for (const item of analyses) {
    if (!mapping(item)) fail("invalid_shape", "Invalid analysis");
    if (typeof item.id === "string") {
      if (analysisIds.has(item.id)) fail("reference.analysis_id", "Duplicate analysis");
      analysisIds.add(item.id);
    }
    if ("event_ref" in item && !ids.has(item.event_ref)) fail("reference.event_ref", "Unknown event reference");
  }
}

function readExchange(document, definitions, language) {
  if (document.format_version !== WIRE) fail("unsupported_format", "Exact native wire revision is required; migrate legacy data explicitly");
  let ruleSnapshot = null;
  let eventCount = null;
  const results = [];
  if (document.type === "hand_value_result") {
    results.push(projectResult(document, definitions, language));
    ruleSnapshot = document.profile_evidence?.requested ?? null;
  } else {
    checkArchive(document, definitions);
    ruleSnapshot = document.rules;
    eventCount = document.events.length;
    for (const analysis of document.analyses) {
      if (analysis.type === "scoring" && analysis.score?.format_version === WIRE) results.push(projectResult(analysis.score, definitions, language));
    }
  }
  return { conformance: "exchange-and-label-lookup-only", independently_authored: true,
    scoring_verified: false, game_legality_verified: false, execution_support_checked: false,
    header: { format_version: WIRE, event_count: eventCount, players: ruleSnapshot?.players, archive_verified: eventCount !== null }, rule_snapshot: ruleSnapshot, results };
}

function argumentsFrom(values) {
  if (!values.length || values[0].startsWith("--")) fail("arguments", "Usage: node read_native.mjs INPUT [--language zh-Hans|ja|en] [--resources DIR]");
  const args = { input: values[0], language: "zh-Hans", resources: fileURLToPath(new URL("../../src/omi/resources", import.meta.url)) };
  for (let index = 1; index < values.length; index += 2) {
    const key = values[index], value = values[index + 1];
    if (!value || !["--language", "--resources"].includes(key)) fail("arguments", "Unknown or incomplete reader argument");
    args[key.slice(2)] = value;
  }
  if (!LANGUAGES.includes(args.language)) fail("arguments", "Only zh-Hans, ja and en labels are supported");
  return args;
}

try {
  const args = argumentsFrom(process.argv.slice(2));
  const result = readExchange(readDocument(args.input), loadDefinitions(args.resources), args.language);
  const output = JSON.stringify(result) + "\n";
  if (Buffer.byteLength(output, "utf-8") > MAX_BYTES) fail("output_size_limit", "Output exceeds 16 MiB");
  process.stdout.write(output);
} catch (error) {
  process.stderr.write(JSON.stringify({ error: { code: error.code ?? "reader_error", message: error.message } }) + "\n");
  process.exitCode = 1;
}
