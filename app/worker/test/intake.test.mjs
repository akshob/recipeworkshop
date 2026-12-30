import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import test from "node:test";
import worker from "../src/worker.mjs";

function store(t) {
  const sqlite = new DatabaseSync(":memory:");
  sqlite.exec(readFileSync(new URL("../migrations/0001_local_intake.sql", import.meta.url), "utf8"));
  t.after(() => sqlite.close());
  const db = {
    prepare(sql) {
      return {
        bind(...values) {
          const statement = sqlite.prepare(sql);
          return { first: () => statement.get(...values), run: () => statement.run(...values) };
        },
      };
    },
    async batch(statements) {
      sqlite.exec("BEGIN");
      try {
        statements.forEach((statement) => statement.run());
        sqlite.exec("COMMIT");
      } catch (error) {
        sqlite.exec("ROLLBACK");
        throw error;
      }
    },
  };
  return { sqlite, db };
}

function send(db, route, value, origin = "http://127.0.0.1") {
  return worker.fetch(new Request(`${origin}/v1/${route}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(value),
  }), { DB: db });
}

const recipe = {
  id: "b521edf3-e8ad-4f02-a35a-311b61bee702",
  title: "Synthetic test recipe",
  ingredients: "Synthetic ingredient",
  steps: "Synthetic instruction",
  permission: true,
};

test("private submission only acknowledges a persisted, matching draft", async (t) => {
  const { db, sqlite } = store(t);
  assert.equal((await send(db, "submissions", { ...recipe, permission: false })).status, 400);
  const result = await send(db, "submissions", recipe);
  assert.equal(result.status, 200);
  assert.deepEqual(await result.json(), { id: recipe.id });
  assert.equal((await send(db, "submissions", recipe)).status, 200);
  assert.equal((await send(db, "submissions", { ...recipe, title: "Different draft" })).status, 409);
  assert.equal(sqlite.prepare("SELECT count(*) AS n FROM submissions").get().n, 1);
  assert.equal(sqlite.prepare("SELECT contact FROM submissions").get().contact, null);
});

test("telemetry accepts only defined aggregate events, without contribution fields", async (t) => {
  const { db, sqlite } = store(t);
  const event = { platform: "ios", name: "filter_matches", value: "zero" };
  for (const invalid of [{ ...event, contact: "example.invalid" }, { ...event, value: "recipe title" }]) {
    assert.equal((await send(db, "events", { events: [invalid] })).status, 400);
  }
  assert.equal((await send(db, "events", { events: [event, event] })).status, 204);
  const row = sqlite.prepare("SELECT platform, name, value, count FROM telemetry_daily").get();
  assert.deepEqual({ ...row }, { ...event, count: 2 });
  assert.equal(sqlite.prepare("SELECT count(*) AS n FROM submissions").get().n, 0);
});

test("disabled remote intake and oversized requests fail before storage", async () => {
  assert.equal((await send(undefined, "submissions", recipe, "https://example.invalid")).status, 403);
  const large = { ...recipe, steps: "x".repeat(20_000) };
  assert.equal((await send(undefined, "submissions", large)).status, 413);
});

test("catalog fixture is only served to local development clients", async () => {
  const path = "/catalog/v1/recipes.json";
  const local = await worker.fetch(new Request(`http://127.0.0.1${path}`), {});
  assert.equal(local.status, 200);
  const catalog = await local.json();
  assert.equal(catalog.version, 1);
  assert.equal(catalog.revision, 2);
  assert.ok(catalog.recipes.every((entry) => entry.id.startsWith("demo-")));
  const remote = await worker.fetch(new Request(`https://example.invalid${path}`), {});
  assert.equal(remote.status, 403);
});
