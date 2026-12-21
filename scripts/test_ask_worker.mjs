import assert from "node:assert/strict";
import worker from "../cloudflare/ask-worker.js";

const pagesOrigin = "https://terencefong62.github.io";
const workerOrigin = "https://lkk-ga4-dashboard.terencefong622.workers.dev";

function request(path, options = {}) {
  return new Request("https://lkk-ga4-dashboard.terencefong622.workers.dev" + path, options);
}

async function readJson(response) {
  return { status: response.status, headers: response.headers, body: await response.json() };
}

const originalFetch = globalThis.fetch;
let lastOpenAIRequest = null;
globalThis.fetch = async (url, options) => {
  lastOpenAIRequest = { url: String(url), options };
  const payload = JSON.parse(options.body);
  const user = JSON.parse(payload.messages[1].content);
  return new Response(JSON.stringify({
    choices: [{ message: { content: "Mock OpenAI answer for " + user.question } }],
  }), { status: 200, headers: { "Content-Type": "application/json" } });
};

try {
  const health = await readJson(await worker.fetch(
    request("/ask/health", { headers: { Origin: pagesOrigin } }),
    { OPENAI_API_KEY: "test-key" },
  ));
  assert.equal(health.status, 200);
  assert.deepEqual(health.body, { ok: true, openai: true });
  assert.equal(health.headers.get("Access-Control-Allow-Origin"), pagesOrigin);

  const missingKey = await readJson(await worker.fetch(request("/ask/health"), {}));
  assert.deepEqual(missingKey.body, { ok: true, openai: false });

  const ask = await readJson(await worker.fetch(
    request("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: workerOrigin },
      body: JSON.stringify({ question: "How many sessions?", context: { domain: "Total" } }),
    }),
    { OPENAI_API_KEY: "test-key", OPENAI_MODEL: "gpt-4o-mini" },
  ));
  assert.equal(ask.status, 200);
  assert.equal(ask.body.answer, "Mock OpenAI answer for How many sessions?");
  assert.equal(ask.headers.get("Access-Control-Allow-Origin"), workerOrigin);
  assert.match(lastOpenAIRequest.url, /\/chat\/completions$/);
  assert.equal(JSON.parse(lastOpenAIRequest.options.body).model, "gpt-4o-mini");
  assert.equal(lastOpenAIRequest.options.headers.Authorization, "Bearer test-key");

  const preflight = await worker.fetch(
    request("/ask", { method: "OPTIONS", headers: { Origin: pagesOrigin } }),
    {},
  );
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Origin"), pagesOrigin);

  const assets = await worker.fetch(request("/"), {
    ASSETS: { fetch: async () => new Response("dashboard", { status: 200 }) },
  });
  assert.equal(await assets.text(), "dashboard");

  console.log("ask worker tests passed");
} finally {
  globalThis.fetch = originalFetch;
}
