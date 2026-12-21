import { ga4Ready, parseOriginOtherRequest, topOtherPages } from "./ga4-origin.js";
import { handleApi, isApiPath } from "./api.js";

const ALLOWED_ORIGINS = new Set([
  "https://lkk-ga4-dashboard.terencefong622.workers.dev",
  "http://127.0.0.1:8080",
  "http://localhost:8080",
  "http://127.0.0.1:8787",
  "http://localhost:8787",
]);

const SYSTEM_PROMPT = [
  "You answer questions about a Lee Kum Kee GA4 dashboard.",
  "Use only the supplied JSON snapshot. If a figure is missing, say so.",
  "Do not invent metrics, markets, or date ranges.",
  "Keep answers short and cite the domain, period, and traffic type.",
].join(" ");

const COOKIE_NAME = "lkk_dashboard_session";
const SESSION_TTL_SECONDS = 60 * 60 * 24 * 7;
const MAX_LOGIN_FAILURES = 3;
const LOGIN_LOCK_SECONDS = 12 * 60 * 60;

function corsHeaders(request) {
  const origin = request.headers.get("Origin") || "";
  const headers = {
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    Vary: "Origin",
  };
  if (ALLOWED_ORIGINS.has(origin)) {
    headers["Access-Control-Allow-Origin"] = origin;
    headers["Access-Control-Allow-Credentials"] = "true";
  }
  return headers;
}

function privateHeaders(extra = {}) {
  return {
    "Cache-Control": "private, no-store",
    "X-Robots-Tag": "noindex, nofollow",
    ...extra,
  };
}

function jsonResponse(request, status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...privateHeaders(),
      ...corsHeaders(request),
    },
  });
}

function openaiReady(env) {
  return Boolean(String(env.OPENAI_API_KEY || "").trim());
}

function dashboardPassword(env) {
  return String(env.DASHBOARD_PASSWORD || "").trim();
}

function sessionSecret(env) {
  return String(env.DASHBOARD_SESSION_SECRET || env.DASHBOARD_PASSWORD || "").trim();
}

function loginConfigured(env) {
  return Boolean(dashboardPassword(env) && sessionSecret(env));
}

function normalizePath(pathname) {
  return pathname.replace(/\/$/, "") || "/";
}

function readCookie(request, name) {
  const raw = request.headers.get("Cookie") || "";
  for (const part of raw.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return rest.join("=");
  }
  return "";
}

function cookieHeader(request, value, maxAge) {
  const secure = new URL(request.url).protocol === "https:" ? "; Secure" : "";
  return `${COOKIE_NAME}=${value}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

function safeNextPath(value) {
  const next = String(value || "/").trim() || "/";
  if (!/^\/[A-Za-z0-9/_\-.]*$/.test(next) || next.startsWith("//") || next === "/login" || next.startsWith("/login/")) {
    return "/";
  }
  return next;
}

function wantsHtml(request) {
  if (request.method !== "GET" && request.method !== "HEAD") return false;
  const dest = request.headers.get("Sec-Fetch-Dest") || "";
  if (dest === "document") return true;
  return (request.headers.get("Accept") || "").includes("text/html");
}

function toBase64Url(bytes) {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function fromBase64Url(value) {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((value.length + 3) % 4);
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

async function sha256(value) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)));
}

function timingSafeEqualBytes(left, right) {
  if (typeof crypto.subtle.timingSafeEqual === "function") {
    return crypto.subtle.timingSafeEqual(left, right);
  }
  if (left.byteLength !== right.byteLength) return false;
  let diff = 0;
  for (let i = 0; i < left.byteLength; i += 1) diff |= left[i] ^ right[i];
  return diff === 0;
}

async function secretsEqual(left, right) {
  const [leftHash, rightHash] = await Promise.all([sha256(String(left)), sha256(String(right))]);
  return timingSafeEqualBytes(leftHash, rightHash);
}

async function hmacSign(secret, value) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(value));
  return toBase64Url(new Uint8Array(signature));
}

async function hmacValid(secret, value, signature) {
  try {
    const expected = fromBase64Url(await hmacSign(secret, value));
    const actual = fromBase64Url(signature);
    if (expected.byteLength !== actual.byteLength) return false;
    return timingSafeEqualBytes(expected, actual);
  } catch (err) {
    return false;
  }
}

async function createSessionValue(env) {
  const expires = Math.floor(Date.now() / 1000) + SESSION_TTL_SECONDS;
  const nonce = crypto.randomUUID();
  const payload = `${expires}.${nonce}`;
  return `${payload}.${await hmacSign(sessionSecret(env), payload)}`;
}

async function sessionValid(request, env) {
  const token = readCookie(request, COOKIE_NAME);
  const parts = token.split(".");
  if (parts.length !== 3) return false;
  const [expires, nonce, signature] = parts;
  if (!/^\d+$/.test(expires) || !nonce) return false;
  if (Number(expires) < Math.floor(Date.now() / 1000)) return false;
  return hmacValid(sessionSecret(env), `${expires}.${nonce}`, signature);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"]/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
  }[char]));
}

function clientAddress(request) {
  return String(request.headers.get("CF-Connecting-IP") || "unknown").trim() || "unknown";
}

async function lockKey(request) {
  return "lock:" + toBase64Url(await sha256("login:" + clientAddress(request)));
}

function isLocked(record) {
  return Boolean(record && Number(record.lockedUntil) > Math.floor(Date.now() / 1000));
}

function lockMessage(record) {
  if (isLocked(record)) {
    return "Too many incorrect passwords. Login from this network is disabled for the next 12 hours.";
  }
  const left = MAX_LOGIN_FAILURES - Number(record?.failures || 0);
  return left === 1
    ? "That password is not correct. 1 chance left."
    : "That password is not correct. " + left + " chances left.";
}

async function readLock(env, request) {
  if (!env.LOGIN_LOCKS) return null;
  const record = await env.LOGIN_LOCKS.get(await lockKey(request), "json");
  if (!record || typeof record !== "object") return null;
  const now = Math.floor(Date.now() / 1000);
  if (Number(record.lockedUntil) > now) return record;
  if (now - Number(record.updated || 0) > LOGIN_LOCK_SECONDS) return null;
  return record;
}

async function writeLock(env, request, record) {
  if (!env.LOGIN_LOCKS) return;
  const now = Math.floor(Date.now() / 1000);
  const ttl = Number(record.lockedUntil) > now
    ? Math.max(60, Number(record.lockedUntil) - now)
    : LOGIN_LOCK_SECONDS;
  await env.LOGIN_LOCKS.put(await lockKey(request), JSON.stringify(record), { expirationTtl: ttl });
}

async function clearLock(env, request) {
  if (env.LOGIN_LOCKS) await env.LOGIN_LOCKS.delete(await lockKey(request));
}

function loginPage({ error = "", next = "/", configured = true, locked = false } = {}) {
  const message = !configured
    ? "Login is not configured yet. Ask the dashboard owner to set the team password."
    : error;
  const disabled = configured && !locked ? "" : "disabled";
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="robots" content="noindex,nofollow">
  <title>Sign in · Lee Kum Kee Website Performance</title>
  <style>
    :root{--ink:#171719;--muted:#6d6a68;--paper:#f5f3ef;--card:#fff;--line:#dedbd4;--red:#b20e18;--shadow:0 1px 2px rgba(25,20,18,.04),0 16px 45px rgba(25,20,18,.06)}
    *{box-sizing:border-box} body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--paper);color:var(--ink);font-family:Inter,ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
    main{width:min(420px,calc(100% - 32px));background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:28px 26px 24px}
    img{height:46px;width:auto;display:block;margin-bottom:16px}
    h1{font-family:Georgia,serif;font-size:28px;line-height:1.1;margin:0 0 6px;font-weight:600}
    p{margin:0 0 18px;color:var(--muted);font-size:14px;line-height:1.45}
    label{display:block;font-size:12px;font-weight:700;margin:0 0 6px}
    input{width:100%;border:1px solid var(--line);border-radius:10px;padding:11px 12px;background:#f8f7f4;color:var(--ink);font:inherit}
    input:focus-visible,button:focus-visible{outline:2px solid #315b8a;outline-offset:2px}
    button{margin-top:14px;width:100%;border:0;background:var(--red);color:#fff;border-radius:10px;padding:11px 14px;font:inherit;font-weight:700;cursor:pointer}
    button:disabled{opacity:.45;cursor:not-allowed}
    .error{margin:0 0 14px;color:var(--red);font-size:13px}
  </style>
</head>
<body>
  <main>
    <img src="/images/lkk-logo-corporate.svg" alt="Lee Kum Kee" width="61" height="46">
    <h1>Website Performance Portal</h1>
    <p>Enter the team password to open the Lee Kum Kee GA4 dashboard.</p>
    ${message ? `<p class="error">${escapeHtml(message)}</p>` : ""}
    <form method="post" action="/login">
      <input type="hidden" name="next" value="${safeNextPath(next).replace(/"/g, "")}">
      <label for="password">Team password</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required ${disabled}>
      <button type="submit" ${disabled}>Sign in</button>
    </form>
  </main>
</body>
</html>`;
}

function htmlResponse(body, status = 200, extraHeaders = {}) {
  return new Response(body, {
    status,
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      ...privateHeaders(),
      ...extraHeaders,
    },
  });
}

function redirect(location, extraHeaders = {}) {
  return new Response(null, {
    status: 303,
    headers: {
      Location: location,
      ...privateHeaders(),
      ...extraHeaders,
    },
  });
}

async function handleLogin(request, env) {
  const url = new URL(request.url);
  const next = safeNextPath(url.searchParams.get("next"));
  if (!loginConfigured(env)) {
    return htmlResponse(loginPage({ next, configured: false }), 503);
  }
  const currentLock = await readLock(env, request);
  if (request.method === "GET" || request.method === "HEAD") {
    if (!isLocked(currentLock) && await sessionValid(request, env)) return redirect(next);
    if (isLocked(currentLock)) {
      return htmlResponse(loginPage({ error: lockMessage(currentLock), next, locked: true }), 429);
    }
    return htmlResponse(loginPage({ next }));
  }
  if (request.method !== "POST") {
    return new Response("Method not allowed", { status: 405, headers: privateHeaders() });
  }

  const form = await request.formData();
  const password = String(form.get("password") || "");
  const postedNext = safeNextPath(form.get("next") || next);
  if (isLocked(currentLock)) {
    return htmlResponse(loginPage({ error: lockMessage(currentLock), next: postedNext, locked: true }), 429);
  }
  if (!(await secretsEqual(password, dashboardPassword(env)))) {
    const now = Math.floor(Date.now() / 1000);
    const failures = Number(currentLock?.failures || 0) + 1;
    const record = {
      failures,
      updated: now,
      lockedUntil: failures >= MAX_LOGIN_FAILURES ? now + LOGIN_LOCK_SECONDS : 0,
    };
    await writeLock(env, request, record);
    const locked = isLocked(record);
    return htmlResponse(loginPage({ error: lockMessage(record), next: postedNext, locked }), locked ? 429 : 401);
  }
  await clearLock(env, request);
  return redirect(postedNext, {
    "Set-Cookie": cookieHeader(request, await createSessionValue(env), SESSION_TTL_SECONDS),
  });
}

function handleLogout(request) {
  return redirect("/login", {
    "Set-Cookie": cookieHeader(request, "", 0),
  });
}

async function openaiAnswer(question, context, env) {
  const key = String(env.OPENAI_API_KEY || "").trim();
  if (!key) throw new Error("OPENAI_API_KEY is not set");
  const model = String(env.OPENAI_MODEL || "gpt-4o-mini").trim() || "gpt-4o-mini";
  const apiBase = String(env.OPENAI_API_BASE || "https://api.openai.com/v1").replace(/\/$/, "");
  const response = await fetch(apiBase + "/chat/completions", {
    method: "POST",
    headers: {
      Authorization: "Bearer " + key,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
      temperature: 0.2,
      messages: [
        { role: "system", content: SYSTEM_PROMPT },
        { role: "user", content: JSON.stringify({ question, context }) },
      ],
    }),
  });
  if (!response.ok) {
    throw new Error("OpenAI request failed with status " + response.status);
  }
  const data = await response.json();
  const answer = String(data?.choices?.[0]?.message?.content || "").trim();
  if (!answer) throw new Error("OpenAI returned an empty answer");
  return answer;
}

async function handleAsk(request, env) {
  const url = new URL(request.url);
  const path = normalizePath(url.pathname);

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: { ...corsHeaders(request), ...privateHeaders() } });
  }

  if (path === "/ask/health") {
    if (request.method !== "GET") {
      return jsonResponse(request, 405, { error: "Method not allowed" });
    }
    return jsonResponse(request, 200, { ok: true, openai: openaiReady(env) });
  }

  if (path !== "/ask") {
    return jsonResponse(request, 404, { error: "Not found" });
  }
  if (request.method !== "POST") {
    return jsonResponse(request, 405, { error: "Method not allowed" });
  }

  try {
    const payload = await request.json();
    const question = String(payload?.question || "").trim();
    const context = payload?.context;
    if (!question) throw new Error("Question is required");
    if (question.length > 280) throw new Error("Question is too long");
    if (!context || typeof context !== "object" || Array.isArray(context)) {
      throw new Error("Context must be an object");
    }
    const answer = await openaiAnswer(question, context, env);
    return jsonResponse(request, 200, { answer });
  } catch (err) {
    return jsonResponse(request, 400, { error: String(err && err.message ? err.message : err) });
  }
}

function originOtherStatus(message) {
  if (/Unknown market|Invalid |Date range|too long|JSON/.test(message)) return 400;
  if (/not set|not valid|not a Google/.test(message)) return 503;
  return 502;
}

async function handleOriginOther(request, env) {
  const url = new URL(request.url);
  const path = normalizePath(url.pathname);

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: { ...corsHeaders(request), ...privateHeaders() } });
  }

  if (path === "/origin-other/health") {
    if (request.method !== "GET") {
      return jsonResponse(request, 405, { error: "Method not allowed" });
    }
    return jsonResponse(request, 200, { ok: true, ga4: ga4Ready(env) });
  }

  if (path !== "/origin-other") {
    return jsonResponse(request, 404, { error: "Not found" });
  }
  if (request.method !== "POST") {
    return jsonResponse(request, 405, { error: "Method not allowed" });
  }
  if (!ga4Ready(env)) {
    return jsonResponse(request, 503, { error: "GA4 is not configured" });
  }

  try {
    const payload = await request.json();
    const query = parseOriginOtherRequest(payload);
    const result = await topOtherPages(env, query);
    return jsonResponse(request, 200, result);
  } catch (err) {
    const message = String(err && err.message ? err.message : err);
    return jsonResponse(request, originOtherStatus(message), { error: message });
  }
}

async function serveAsset(request, env) {
  if (!env.ASSETS) return new Response("Not found", { status: 404, headers: privateHeaders() });
  const asset = await env.ASSETS.fetch(request);
  const headers = new Headers(asset.headers);
  headers.set("Cache-Control", "private, no-store");
  headers.set("X-Robots-Tag", "noindex, nofollow");
  return new Response(asset.body, { status: asset.status, statusText: asset.statusText, headers });
}

function unauthorized(request) {
  const url = new URL(request.url);
  if (wantsHtml(request)) {
    const next = encodeURIComponent(url.pathname + url.search);
    return redirect("/login?next=" + next);
  }
  return new Response("Sign in required", {
    status: 401,
    headers: privateHeaders({ "Content-Type": "text/plain; charset=utf-8" }),
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = normalizePath(url.pathname);

    if (path === "/login") return handleLogin(request, env);
    if (path === "/logout") return handleLogout(request);
    if (path === "/images/lkk-logo-corporate.svg") return serveAsset(request, env);

    if (!loginConfigured(env)) {
      if (path === "/ask" || path === "/ask/health" || path === "/origin-other" || path === "/origin-other/health" || isApiPath(path)) {
        return jsonResponse(request, 503, { error: "Login is not configured" });
      }
      return htmlResponse(loginPage({ configured: false }), 503);
    }

    if (!(await sessionValid(request, env))) {
      if (path === "/ask" || path === "/ask/health" || path === "/origin-other" || path === "/origin-other/health" || isApiPath(path)) {
        if (request.method === "OPTIONS") {
          return new Response(null, { status: 204, headers: { ...corsHeaders(request), ...privateHeaders() } });
        }
        return jsonResponse(request, 401, { error: "Sign in required" });
      }
      return unauthorized(request);
    }

    if (path === "/ask" || path === "/ask/health") {
      return handleAsk(request, env);
    }
    if (path === "/origin-other" || path === "/origin-other/health") {
      return handleOriginOther(request, env);
    }
    if (isApiPath(path)) {
      return handleApi(request, env, jsonResponse);
    }
    return serveAsset(request, env);
  },
  async scheduled(event, env) {
    if (!env.DB) return;
    const now = new Date().toISOString();
    const environment = String(env.ENVIRONMENT || "production");
    if (environment !== "production") {
      await env.DB.prepare(
        "INSERT OR REPLACE INTO sync_status (id, environment, last_success_at, last_attempt_at, status, detail) VALUES (1, ?, NULL, ?, ?, ?)",
      ).bind(environment, now, "skipped", "Scheduled production refresh is disabled outside production.").run();
      return;
    }
    await env.DB.prepare(
      "INSERT OR REPLACE INTO sync_status (id, environment, last_success_at, last_attempt_at, status, detail) VALUES (1, ?, COALESCE((SELECT last_success_at FROM sync_status WHERE id = 1), NULL), ?, ?, ?)",
    ).bind(
      environment,
      now,
      ga4Ready(env) ? "pending" : "blocked",
      ga4Ready(env)
        ? "Hourly sync is configured. GA4 import into D1 still needs an approved production rollout."
        : "GA4_SERVICE_ACCOUNT_JSON is not set on the Worker.",
    ).run();
  },
};
