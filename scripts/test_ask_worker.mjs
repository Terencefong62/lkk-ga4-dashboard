import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import { readFileSync } from "node:fs";
import worker from "../cloudflare/ask-worker.js";
import { referrerClass, referrerKey } from "../cloudflare/ga4-origin.js";

const wranglerToml = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
assert.match(wranglerToml, /id = "52f7511abfa742fbab34cd245371a788"/);
assert.doesNotMatch(wranglerToml, /04b1809f5c1c4ca5a1d584dbe347975b/);
assert.doesNotMatch(wranglerToml, /2bcd61a7709649bb8d4619449f90931d/);

const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const ga4Account = {
  type: "service_account",
  client_email: "ga4-test@example.iam.gserviceaccount.com",
  private_key: privateKey.export({ type: "pkcs8", format: "pem" }),
};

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
  DB: {
    prepare(sql) {
      const statement = {
        bind() {
          return statement;
        },
        async all() {
          if (sql.includes("FROM properties")) {
            return { results: [{ host: "hk.lkk.com", label: "Hong Kong", property_id: "377253102", region: "APAC" }] };
          }
          if (sql.includes("FROM sync_status")) {
            return { results: [{ environment: "local", status: "seeded" }] };
          }
          return { results: [] };
        },
        async run() {
          return { success: true };
        },
      };
      return statement;
    },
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
let lastGa4Request = null;
globalThis.fetch = async (url, options) => {
  const href = String(url);
  if (href.includes("oauth2.googleapis.com/token")) {
    return new Response(JSON.stringify({ access_token: "ga4-token", expires_in: 3600 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }
  if (href.includes("analyticsdata.googleapis.com")) {
    lastGa4Request = { url: href, options, body: JSON.parse(options.body) };
    return new Response(JSON.stringify({
      rows: [
        { dimensionValues: [{ value: "https://hk.lkk.com/recipes/oyster-sauce-chicken" }], metricValues: [{ value: "10" }] },
        { dimensionValues: [{ value: "https://hk.lkk.com/products" }], metricValues: [{ value: "8" }] },
        { dimensionValues: [{ value: "https://hk.lkk.com/" }], metricValues: [{ value: "40" }] },
        { dimensionValues: [{ value: "https://www.google.com/" }], metricValues: [{ value: "25" }] },
        { dimensionValues: [{ value: "(not set)" }], metricValues: [{ value: "12" }] },
        { dimensionValues: [{ value: "https://hk.lkk.com/about-us" }], metricValues: [{ value: "9" }] },
        { dimensionValues: [{ value: "https://facebook.com/lkk" }], metricValues: [{ value: "7" }] },
        { dimensionValues: [{ value: "https://hk.lkk.com/news" }], metricValues: [{ value: "3" }] },
      ],
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  }
  lastOpenAIRequest = { url: href, options };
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

  const blockedOther = await readJson(await worker.fetch(request("/origin-other/health"), env));
  assert.equal(blockedOther.status, 401);
  assert.equal(blockedOther.body.error, "Sign in required");

  const blockedApi = await readJson(await worker.fetch(request("/api/properties"), env));
  assert.equal(blockedApi.status, 401);
  assert.equal(blockedApi.body.error, "Sign in required");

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

  const apiProperties = await readJson(await worker.fetch(
    request("/api/properties", { headers: { Cookie: cookie } }),
    env,
  ));
  assert.equal(apiProperties.status, 200);
  assert.equal(apiProperties.body.properties[0].host, "hk.lkk.com");

  const missingApi = await worker.fetch(
    request("/api/overview", { headers: { Cookie: cookie, Accept: "text/html" } }),
    env,
  );
  assert.equal(missingApi.status, 400);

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

  assert.equal(referrerClass("https://hk.lkk.com/recipes/oyster-sauce-chicken", "product"), "recipe");
  assert.equal(referrerClass("https://hk.lkk.com/products", "product"), "listing");
  assert.equal(referrerClass("https://hk.lkk.com/", "product"), "other");
  assert.equal(referrerKey("https://www.google.com/"), "www.google.com");
  assert.equal(referrerKey("https://hk.lkk.com/about-us"), "/about-us");

  const missingGa4 = await readJson(await worker.fetch(
    request("/origin-other/health", { headers: { Cookie: cookie } }),
    env,
  ));
  assert.deepEqual(missingGa4.body, { ok: true, ga4: false });

  const unconfiguredOther = await readJson(await worker.fetch(
    request("/origin-other", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({
        host: "hk.lkk.com",
        path: "/products/oyster-sauce",
        kind: "product",
        start: "2026-12-01",
        end: "2026-12-07",
      }),
    }),
    env,
  ));
  assert.equal(unconfiguredOther.status, 503);
  assert.equal(unconfiguredOther.body.error, "GA4 is not configured");

  const ga4Env = { ...env, GA4_SERVICE_ACCOUNT_JSON: JSON.stringify(ga4Account) };
  const ga4Health = await readJson(await worker.fetch(
    request("/origin-other/health", { headers: { Cookie: cookie } }),
    ga4Env,
  ));
  assert.deepEqual(ga4Health.body, { ok: true, ga4: true });

  const badMarket = await readJson(await worker.fetch(
    request("/origin-other", {
      method: "POST",
      headers: { "Content-Type": "application/json", Cookie: cookie },
      body: JSON.stringify({
        host: "example.com",
        path: "/products/oyster-sauce",
        kind: "product",
        start: "2026-12-01",
        end: "2026-12-07",
      }),
    }),
    ga4Env,
  ));
  assert.equal(badMarket.status, 400);
  assert.equal(badMarket.body.error, "Unknown market");

  const otherPages = await readJson(await worker.fetch(
    request("/origin-other", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: workerOrigin, Cookie: cookie },
      body: JSON.stringify({
        host: "hk.lkk.com",
        path: "/products/oyster-sauce",
        kind: "product",
        start: "2026-12-01",
        end: "2026-12-07",
      }),
    }),
    ga4Env,
  ));
  assert.equal(otherPages.status, 200);
  assert.equal(otherPages.body.otherTotal, 96);
  assert.deepEqual(otherPages.body.pages, [
    { ref: "/", views: 40 },
    { ref: "www.google.com", views: 25 },
    { ref: "(not set)", views: 12 },
    { ref: "/about-us", views: 9 },
    { ref: "facebook.com/lkk", views: 7 },
  ]);
  assert.match(lastGa4Request.url, /properties\/377253102:runReport$/);
  assert.equal(lastGa4Request.options.headers.Authorization, "Bearer ga4-token");
  assert.equal(lastGa4Request.body.dimensionFilter.andGroup.expressions[1].filter.stringFilter.value, "/products/oyster-sauce");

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
