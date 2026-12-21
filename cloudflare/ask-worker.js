const ALLOWED_ORIGINS = new Set([
  "https://terencefong62.github.io",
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

function corsHeaders(request) {
  const origin = request.headers.get("Origin") || "";
  const headers = {
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    Vary: "Origin",
  };
  if (ALLOWED_ORIGINS.has(origin)) {
    headers["Access-Control-Allow-Origin"] = origin;
  }
  return headers;
}

function jsonResponse(request, status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...corsHeaders(request),
    },
  });
}

function openaiReady(env) {
  return Boolean(String(env.OPENAI_API_KEY || "").trim());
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
  const path = url.pathname.replace(/\/$/, "") || "/";

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: corsHeaders(request) });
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

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname.replace(/\/$/, "") || "/";
    if (path === "/ask" || path === "/ask/health") {
      return handleAsk(request, env);
    }
    if (env.ASSETS) return env.ASSETS.fetch(request);
    return new Response("Not found", { status: 404 });
  },
};
