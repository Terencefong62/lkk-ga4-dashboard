import assert from "node:assert/strict";
import worker from "../cloudflare/ask-worker.js";

const workerOrigin = "https://lkk-ga4-dashboard.terencefong622.workers.dev";
function memoryKv() {
  const store = new Map();
  return {
    async get(key, type) {
      const hit = store.get(key);
      if (!hit) return null;
      return type === "json" ? JSON.parse(hit.value) : hit.value;
    },
    async put(key, value) {
      store.set(key, { value });
    },
    async delete(key) {
      store.delete(key);
    },
  };
}

const env = {
  OPENAI_API_KEY: "test-key",
  OPENAI_MODEL: "gpt-4o-mini",
  DASHBOARD_PASSWORD: "team-secret",
  LOGIN_LOCKS: memoryKv(),
  ASSETS: {
    fetch: async (request) => new Response("asset:" + new URL(request.url).pathname, { status: 200 }),
  },
};

function request(path, options = {}) {
  return new Request("https://lkk-ga4-dashboard.terencefong622.workers.dev" + path, options);
}

async function readJson(response) {
  return { status: response.status, headers: response.headers, body: await response.json() };
}

function cookieFrom(response) {
  const raw = response.headers.get("Set-Cookie") || "";
  return raw.split(";")[0];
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
  const missingPassword = await worker.fetch(request("/"), {});
  assert.equal(missingPassword.status, 503);
  assert.match(await missingPassword.text(), /Login is not configured/);

  const blocked = await worker.fetch(request("/", { headers: { Accept: "text/html" } }), env);
  assert.equal(blocked.status, 303);
  assert.equal(blocked.headers.get("Location"), "/login?next=%2F");

  const blockedData = await worker.fetch(request("/data.js"), env);
  assert.equal(blockedData.status, 401);

  const blockedAsk = await readJson(await worker.fetch(request("/ask/health"), env));
  assert.equal(blockedAsk.status, 401);
  assert.equal(blockedAsk.body.error, "Sign in required");

  const loginPage = await worker.fetch(request("/login"), env);
  assert.equal(loginPage.status, 200);
  assert.match(await loginPage.text(), /Team password/);

  const badLogin = await worker.fetch(
    request("/login", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "password=wrong&next=/",
    }),
    env,
  );
  assert.equal(badLogin.status, 401);
  assert.match(await badLogin.text(), /2 chances left/);

  const login = await worker.fetch(
    request("/login", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "password=team-secret&next=/",
    }),
    env,
  );
  assert.equal(login.status, 303);
  assert.equal(login.headers.get("Location"), "/");
  const cookie = cookieFrom(login);
  assert.match(cookie, /^lkk_dashboard_session=/);
  assert.match(login.headers.get("Set-Cookie") || "", /HttpOnly/);

  const authed = { ...env };
  const dashboard = await worker.fetch(request("/", { headers: { Cookie: cookie, Accept: "text/html" } }), authed);
  assert.equal(dashboard.status, 200);
  assert.equal(await dashboard.text(), "asset:/");
  assert.equal(dashboard.headers.get("Cache-Control"), "private, no-store");

  const health = await readJson(await worker.fetch(
    request("/ask/health", { headers: { Cookie: cookie, Origin: workerOrigin } }),
    env,
  ));
  assert.equal(health.status, 200);
  assert.deepEqual(health.body, { ok: true, openai: true });
  assert.equal(health.headers.get("Access-Control-Allow-Origin"), workerOrigin);

  const missingKey = await readJson(await worker.fetch(
    request("/ask/health", { headers: { Cookie: cookie } }),
    { DASHBOARD_PASSWORD: "team-secret" },
  ));
  assert.deepEqual(missingKey.body, { ok: true, openai: false });

  const ask = await readJson(await worker.fetch(
    request("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: workerOrigin, Cookie: cookie },
      body: JSON.stringify({ question: "How many sessions?", context: { domain: "Total" } }),
    }),
    env,
  ));
  assert.equal(ask.status, 200);
  assert.equal(ask.body.answer, "Mock OpenAI answer for How many sessions?");
  assert.equal(ask.headers.get("Access-Control-Allow-Origin"), workerOrigin);
  assert.match(lastOpenAIRequest.url, /\/chat\/completions$/);
  assert.equal(JSON.parse(lastOpenAIRequest.options.body).model, "gpt-4o-mini");
  assert.equal(lastOpenAIRequest.options.headers.Authorization, "Bearer test-key");

  const logout = await worker.fetch(request("/logout", { headers: { Cookie: cookie } }), env);
  assert.equal(logout.status, 303);
  assert.equal(logout.headers.get("Location"), "/login");
  assert.match(logout.headers.get("Set-Cookie") || "", /Max-Age=0/);

  const attacker = { "CF-Connecting-IP": "203.0.113.10", "Content-Type": "application/x-www-form-urlencoded" };
  for (const expected of ["2 chances left", "1 chance left", "disabled for the next 12 hours"]) {
    const attempt = await worker.fetch(
      request("/login", { method: "POST", headers: attacker, body: "password=wrong&next=/" }),
      env,
    );
    assert.match(await attempt.text(), new RegExp(expected));
  }
  const lockedLogin = await worker.fetch(
    request("/login", { method: "POST", headers: attacker, body: "password=team-secret&next=/" }),
    env,
  );
  assert.equal(lockedLogin.status, 429);
  assert.match(await lockedLogin.text(), /disabled for the next 12 hours/);

  const otherNetwork = await worker.fetch(
    request("/login", {
      method: "POST",
      headers: { "CF-Connecting-IP": "203.0.113.20", "Content-Type": "application/x-www-form-urlencoded" },
      body: "password=team-secret&next=/",
    }),
    env,
  );
  assert.equal(otherNetwork.status, 303);

  console.log("ask worker tests passed");
} finally {
  globalThis.fetch = originalFetch;
}
