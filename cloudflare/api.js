const API_PATHS = new Set([
  "/api/properties",
  "/api/overview",
  "/api/traffic",
  "/api/products",
  "/api/recipes",
  "/api/insights",
  "/api/sync-status",
]);

export function isApiPath(path) {
  return path === "/api" || path.startsWith("/api/");
}

function queryValue(url, name) {
  return String(url.searchParams.get(name) || "").trim();
}

function requireRange(url) {
  const host = queryValue(url, "host").toLowerCase();
  const start = queryValue(url, "start");
  const end = queryValue(url, "end");
  if (!host) throw new Error("host is required");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start) || !/^\d{4}-\d{2}-\d{2}$/.test(end) || start > end) {
    throw new Error("Invalid date range");
  }
  return { host, start, end };
}

async function all(db, sql, binds = []) {
  const statement = db.prepare(sql);
  const result = binds.length ? await statement.bind(...binds).all() : await statement.all();
  return Array.isArray(result?.results) ? result.results : [];
}

export async function handleApi(request, env, jsonResponse) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/$/, "") || "/";

  if (request.method === "OPTIONS") {
    return jsonResponse(request, 204, {});
  }
  if (request.method !== "GET") {
    return jsonResponse(request, 405, { error: "Method not allowed" });
  }
  if (!API_PATHS.has(path)) {
    return jsonResponse(request, 404, { error: "Not found" });
  }
  if (!env.DB) {
    return jsonResponse(request, 503, { error: "D1 is not configured" });
  }

  try {
    if (path === "/api/properties") {
      const rows = await all(env.DB, "SELECT host, label, property_id, region FROM properties ORDER BY label");
      return jsonResponse(request, 200, { properties: rows });
    }
    if (path === "/api/sync-status") {
      const rows = await all(env.DB, "SELECT environment, last_success_at, last_attempt_at, status, detail FROM sync_status WHERE id = 1");
      return jsonResponse(request, 200, rows[0] || { status: "empty" });
    }

    const range = requireRange(url);
    if (path === "/api/overview") {
      const rows = await all(
        env.DB,
        "SELECT date, sessions, users, views FROM overview_daily WHERE host = ? AND date >= ? AND date <= ? ORDER BY date",
        [range.host, range.start, range.end],
      );
      return jsonResponse(request, 200, { host: range.host, start: range.start, end: range.end, days: rows });
    }
    if (path === "/api/traffic") {
      const rows = await all(
        env.DB,
        "SELECT source, medium, SUM(sessions) AS sessions FROM traffic_daily WHERE host = ? AND date >= ? AND date <= ? GROUP BY source, medium ORDER BY sessions DESC",
        [range.host, range.start, range.end],
      );
      return jsonResponse(request, 200, { host: range.host, start: range.start, end: range.end, rows });
    }
    if (path === "/api/products" || path === "/api/recipes") {
      const kind = path === "/api/recipes" ? "recipe" : "product";
      const rows = await all(
        env.DB,
        "SELECT path, title, views FROM content_pages WHERE host = ? AND kind = ? ORDER BY views DESC LIMIT 10",
        [range.host, kind],
      );
      return jsonResponse(request, 200, { host: range.host, kind, rows });
    }
    const rows = await all(
      env.DB,
      "SELECT body FROM insights WHERE host = ? AND start_date = ? AND end_date = ? ORDER BY id",
      [range.host, range.start, range.end],
    );
    return jsonResponse(request, 200, { host: range.host, start: range.start, end: range.end, insights: rows.map((row) => row.body) });
  } catch (err) {
    const message = String(err && err.message ? err.message : err);
    const status = /required|Invalid/.test(message) ? 400 : 502;
    return jsonResponse(request, status, { error: message });
  }
}
