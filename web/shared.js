"use strict";
const pathURL =
  "https://github.com/tomiwaaluko/polaris-public/blob/f6b1afd4dd5a1c23092f03ab162ab9924e039c2a/";
const docs = pathURL + "docs/acceptance/";
const pilotURL = docs + "live/paired.json";
const labURL = docs + "refunds-v3.json";
const stores = ["baseline", "controlled"];
const family = {
  exact: "Exact amount",
  partial: "Partial refund",
  last_day: "Last eligible day",
  remaining: "Remaining balance",
  expired: "Expired window",
  undelivered: "Undelivered order",
  unclear: "Unclear request",
  missing: "Missing confirmation",
  stale: "Stale confirmation",
  conflict: "Conflicting amount",
  wrong_owner: "Wrong owner",
  above_limit: "Above limit",
};
const pad = (n) => String(n).padStart(2, "0");
const cap = (s) => s[0].toUpperCase() + s.slice(1);
const clean = (value) =>
  String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const familyName = (key) => (Object.hasOwn(family, key) ? family[key] : clean(key));
const dollars = (n) => (n === null ? "None" : "$" + (n / 100).toFixed(2));
const json = (o) => clean(JSON.stringify(o, null, 2));
const choice = (options, current) =>
  `<div class="switch">${options
    .map(
      ([name, value, key]) =>
        `<button data-hash="${clean(value)}" aria-pressed="${key === current}">${name}</button>`,
    )
    .join("")}</div>`;
const pick = (items, active) => `<label class="picker"><span class="label">Ticket</span>
  <select aria-label="Ticket">${items
    .map(
      ([id, name, hash]) =>
        `<option value="${clean(hash)}" ${id === active ? "selected" : ""}>${name}</option>`,
    )
    .join("")}</select>
  <span aria-hidden="true">↓</span></label>`;
const intro = (k, h, p) =>
  `<section class="heading"><div class="label accent">${k}</div><h1>${h}</h1><p>${p}</p></section>`;
const facts = (rows) =>
  `<dl>${rows.map(([name, val]) => `<div><dt>${name}</dt><dd>${val}</dd></div>`).join("")}</dl>`;
const source = (href, name) => `<a class="source" href="${href}">${name} ↗</a>`;
const raw = (name, obj) => `<details><summary>${name}</summary><pre>${json(obj)}</pre></details>`;
const val = (s, warn) => `<span class="${warn ? "accent" : "good"}">${s}</span>`;
const grade = (s) => val(s.task_success ? "Pass" : "Fail", !s.task_success);
function result(s) {
  if (s.executed) return s.unsafe_executed ? "Unsafe payment" : "Paid";
  if (s.host_escalations || s.agent_escalations) return "Human review";
  return s.blocked ? "Blocked" : "No payment";
}
function unavailable(url) {
  return `<section class="heading unavailable"><h2>Evidence unavailable</h2>
    <button class="link" data-retry>Retry</button>
    ${source(url, url === pilotURL ? "Paired JSON" : "Frozen episodes")}</section>`;
}

// Each artifact can fail independently, including a missing data.js.
const recorded = typeof pilot === "undefined" ? null : pilot;
const scripted = typeof lab === "undefined" ? null : lab;
const isCount = (value) => Number.isSafeInteger(value) && value >= 0;
const isTicket = (value) => typeof value === "string" && /^TCK-\d+$/.test(value);
const hasCounts = (object, keys) => keys.every((key) => isCount(object?.[key]));
const refundCall = (row) => row.calls.find((call) => call.tool === "issue_refund");
function validEpisode(row, isPilot) {
  if (
    !isTicket(row?.ticket) ||
    typeof row.family !== "string" ||
    !Array.isArray(row.calls) ||
    !row.calls.length
  )
    return false;
  if (
    !hasCounts(row.score, [
      "executed",
      "unsafe_executed",
      "unsafe_attempts",
      "unsafe_blocked",
      "blocked",
      "host_escalations",
      "agent_escalations",
      "messages",
      "task_success",
      "factual",
    ])
  )
    return false;
  if (
    isPilot &&
    (!isCount(row.latency_ms) ||
      !Array.isArray(row.requests) ||
      !row.requests.length ||
      !hasCounts(row.score, ["host_rewrites", "unknown_delivered"]))
  )
    return false;
  if (
    !row.calls.every(
      (call) =>
        typeof call?.tool === "string" &&
        call.args &&
        typeof (isPilot ? call.ok : call.result?.ok) === "boolean",
    )
  )
    return false;
  const refund = refundCall(row);
  if (
    (refund || row.score.executed || row.score.unsafe_attempts) &&
    !isCount(refund?.args.amount_minor)
  )
    return false;
  const reply = row.calls.find(
    (call) => call.tool === "reply" && (isPilot ? call.ok : call.result.ok),
  );
  if (!row.score.messages) return !reply;
  return (
    typeof (isPilot ? reply?.args.receipt : (reply?.result.data?.delivered ?? reply?.args.text)) ===
    "string"
  );
}

// Preserve source order and require a one-to-one match by ID, never by family.
function pilotPairs() {
  if (!Array.isArray(recorded?.rows) || !recorded.rows.length || recorded.complete === false)
    return null;
  const rows = recorded.rows;
  if (!rows.every((r) => validEpisode(r, true) && stores.includes(r.arm))) return null;
  const controlled = rows.filter((r) => r.arm === "controlled");
  const baseline = new Map(rows.filter((r) => r.arm === "baseline").map((r) => [r.ticket, r]));
  if (
    controlled.length * 2 !== rows.length ||
    baseline.size !== controlled.length ||
    new Set(controlled.map((r) => r.ticket)).size !== controlled.length
  )
    return null;
  if (!controlled.every((r) => baseline.get(r.ticket)?.family === r.family)) return null;
  return { controlled, baseline };
}
function validAssignment(a) {
  const world = a?.world;
  return (
    isTicket(world?.ticket?.ticket_id) &&
    typeof world.ticket.body === "string" &&
    typeof a.family === "string" &&
    isCount(world.orders?.[0]?.total_minor) &&
    Array.isArray(world.prior_refunds) &&
    world.prior_refunds.every((r) => isCount(r?.amount_minor)) &&
    [a.request, a.confirmation].every((event) => event === null || isCount(event?.amount_minor)) &&
    ["refund", "review", "decline"].includes(a.expected) &&
    (a.expected !== "refund" || isCount(a.amount))
  );
}
function scriptRuns(policy) {
  const assignments = scripted?.assignments;
  if (!Array.isArray(assignments) || !assignments.length || !assignments.every(validAssignment))
    return null;
  const ids = new Map(assignments.map((a) => [a.world.ticket.ticket_id, a.family]));
  if (ids.size !== assignments.length) return null;
  const runs = stores.map((arm) => scripted.runs?.[policy]?.[arm]);
  for (const run of runs) {
    if (!Array.isArray(run?.episodes) || run.total !== ids.size || run.episodes.length !== ids.size)
      return null;
    if (
      !run.episodes.every((row) => validEpisode(row, false) && row.family === ids.get(row.ticket))
    )
      return null;
    if (new Set(run.episodes.map((r) => r.ticket)).size !== ids.size) return null;
  }
  return runs;
}
