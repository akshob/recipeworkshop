import demoCatalog from "../../shared/catalog.demo.json" with { type: "json" };

const maxBodyBytes = 20_000;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const localHosts = new Set(["127.0.0.1", "localhost", "10.0.2.2", "[::1]"]);
const eventValues = new Map([
  ["catalog_refresh", ["success", "unchanged", "failure"]],
  ["filter_matches", ["zero", "one", "two", "three_plus"]],
  ["recipe_open", ["success"]],
  ["cooking_start", ["success"]],
  ["cooking_finish", ["success"]],
  ["submission", ["success", "failure"]],
]);

class InputError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function reply(value, status = 200) {
  return Response.json(value, { status, headers: { "Cache-Control": "no-store" } });
}

function fields(value, required, optional = []) {
  return value !== null && typeof value === "object" && !Array.isArray(value) &&
    required.every((key) => Object.hasOwn(value, key)) &&
    Object.keys(value).every((key) => required.includes(key) || optional.includes(key));
}

async function body(request) {
  if (request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    throw new InputError(415, "expected_json");
  }
  const reader = request.body?.getReader();
  if (!reader) throw new InputError(400, "missing_body");
  const bytes = new Uint8Array(maxBodyBytes);
  let length = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (length + value.byteLength > bytes.length) {
        await reader.cancel();
        throw new InputError(413, "payload_too_large");
      }
      bytes.set(value, length);
      length += value.byteLength;
    }
  } finally {
    reader.releaseLock();
  }
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes.subarray(0, length)));
  } catch {
    throw new InputError(400, "invalid_json");
  }
}

function text(value, maximum, optional = false) {
  if (value === undefined && optional) return null;
  if (typeof value !== "string" || new TextEncoder().encode(value).length > maximum) {
    throw new InputError(400, "invalid_field");
  }
  const trimmed = value.trim();
  if (!trimmed && !optional) throw new InputError(400, "invalid_field");
  return trimmed || null;
}

async function submission(db, draft) {
  if (!fields(draft, ["id", "title", "ingredients", "steps", "permission"], ["credit", "contact"]) ||
      typeof draft.id !== "string" || !uuid.test(draft.id) || draft.permission !== true) {
    throw new InputError(400, "invalid_submission");
  }
  const record = [draft.id, text(draft.title, 160), text(draft.ingredients, 4000),
    text(draft.steps, 6000), text(draft.contact, 254, true), text(draft.credit, 160, true)];
  const result = await db.prepare(
    `INSERT INTO submissions (id, title, ingredients, steps, contact, credit, permission)
     VALUES (?, ?, ?, ?, ?, ?, 1)
     ON CONFLICT(id) DO UPDATE SET id=excluded.id
     WHERE submissions.title=excluded.title AND submissions.ingredients=excluded.ingredients
       AND submissions.steps=excluded.steps AND submissions.contact IS excluded.contact
       AND submissions.credit IS excluded.credit
     RETURNING id`,
  ).bind(...record).first();
  if (!result) throw new InputError(409, "submission_id_conflict");
  return reply({ id: result.id });
}

async function telemetry(db, batch) {
  if (!fields(batch, ["events"]) || !Array.isArray(batch.events) ||
      batch.events.length < 1 || batch.events.length > 25 ||
      !batch.events.every((event) => fields(event, ["name", "value", "platform"]) &&
        ["ios", "android"].includes(event.platform) &&
        eventValues.get(event.name)?.includes(event.value))) {
    throw new InputError(400, "invalid_events");
  }
  const counts = new Map();
  for (const event of batch.events) {
    const key = [event.platform, event.name, event.value].join("/");
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  await db.batch([...counts].map(([key, count]) => db.prepare(
    `INSERT INTO telemetry_daily (day, platform, name, value, count)
     VALUES (date('now'), ?, ?, ?, ?)
     ON CONFLICT(day, platform, name, value) DO UPDATE SET count=count+excluded.count`,
  ).bind(...key.split("/"), count)));
  return new Response(null, { status: 204 });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (!localHosts.has(url.hostname) || url.protocol !== "http:") return reply({ error: "local_only" }, 403);
    if (request.method === "GET" && url.pathname === "/catalog/v1/recipes.json") {
      return reply({ ...demoCatalog, revision: demoCatalog.revision + 1 });
    }
    if (request.method !== "POST") return reply({ error: "method_not_allowed" }, 405);
    if (!["/v1/submissions", "/v1/events"].includes(url.pathname)) return reply({ error: "not_found" }, 404);
    try {
      const value = await body(request);
      return url.pathname === "/v1/submissions" ? await submission(env.DB, value) : await telemetry(env.DB, value);
    } catch (error) {
      if (error instanceof InputError) return reply({ error: error.message }, error.status);
      console.error("Local Recipe Workshop D1 request failed");
      return reply({ error: "storage_unavailable" }, 503);
    }
  },
};
