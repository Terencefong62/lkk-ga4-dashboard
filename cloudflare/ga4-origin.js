const HOST_PROPERTY = {
  "usa.lkk.com": "398685110",
  "hk.lkk.com": "377253102",
  "ca.lkk.com": "370921236",
  "au.lkk.com": "370583564",
  "nz.lkk.com": "370583564",
  "malaysia.lkk.com": "367098012",
  "sg.lkk.com": "367881323",
  "tw.lkk.com": "372928120",
  "jp.lkk.com": "359271345",
  "kr.lkk.com": "365539943",
  "in.lkk.com": "364795029",
  "vn.lkk.com": "368579958",
  "id.lkk.com": "365064368",
  "ph.lkk.com": "367186392",
  "csa.lkk.com": "365051596",
  "eu.lkk.com": "365568280",
};

const RECIPE_DETAIL = /\/recipes?\/[^/?#]+/i;
const PRODUCT_LISTING = /\/products(?:\/saucetype(?:\/[^/?#]*)?)?$/i;
const PRODUCT_DETAIL = /\/products\/(?!saucetype(?:\/|$)|attributestags(?:\/|$))[^/?#]+$/i;
const RECIPE_LISTING = /\/recipes?$/i;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

let cachedToken = { email: "", value: "", exp: 0 };

export function ga4Ready(env) {
  return Boolean(String(env.GA4_SERVICE_ACCOUNT_JSON || "").trim());
}

function parseServiceAccount(raw) {
  const text = String(raw || "").trim();
  if (!text) throw new Error("GA4_SERVICE_ACCOUNT_JSON is not set");
  let info;
  try {
    info = JSON.parse(text);
  } catch (err) {
    throw new Error("GA4_SERVICE_ACCOUNT_JSON is not valid JSON");
  }
  if (!info || info.type !== "service_account" || !info.client_email || !info.private_key) {
    throw new Error("GA4_SERVICE_ACCOUNT_JSON is not a Google service account key");
  }
  return info;
}

function toBase64Url(bytes) {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function pemToPkcs8(pem) {
  const b64 = String(pem || "")
    .replace(/-----BEGIN PRIVATE KEY-----/g, "")
    .replace(/-----END PRIVATE KEY-----/g, "")
    .replace(/\s+/g, "");
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}

async function googleAccessToken(info) {
  const now = Math.floor(Date.now() / 1000);
  if (cachedToken.email === info.client_email && cachedToken.value && cachedToken.exp - 60 > now) {
    return cachedToken.value;
  }
  const header = toBase64Url(new TextEncoder().encode(JSON.stringify({ alg: "RS256", typ: "JWT" })));
  const claim = toBase64Url(new TextEncoder().encode(JSON.stringify({
    iss: info.client_email,
    scope: "https://www.googleapis.com/auth/analytics.readonly",
    aud: "https://oauth2.googleapis.com/token",
    iat: now,
    exp: now + 3600,
  })));
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemToPkcs8(info.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = new Uint8Array(await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5",
    key,
    new TextEncoder().encode(header + "." + claim),
  ));
  const assertion = header + "." + claim + "." + toBase64Url(signature);
  const response = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer",
      assertion,
    }),
  });
  if (!response.ok) throw new Error("Google sign-in failed with status " + response.status);
  const data = await response.json();
  const token = String(data.access_token || "").trim();
  if (!token) throw new Error("Google sign-in returned no access token");
  cachedToken = {
    email: info.client_email,
    value: token,
    exp: now + Number(data.expires_in || 3600),
  };
  return token;
}

function referrerPath(url) {
  const text = String(url || "").trim();
  if (!text || text === "(not set)") return "";
  try {
    const path = text.includes("://") ? new URL(text).pathname : text;
    return path.split("?", 1)[0].replace(/\/+$/, "");
  } catch (err) {
    return text.split("?", 1)[0].replace(/\/+$/, "");
  }
}

export function referrerKey(url) {
  const text = String(url || "").trim();
  if (!text || text === "(not set)") return "(not set)";
  if (!text.includes("://")) {
    const path = text.split("?", 1)[0].replace(/\/+$/, "");
    return path || "/";
  }
  try {
    const parsed = new URL(text);
    const host = String(parsed.hostname || "").toLowerCase();
    const path = (parsed.pathname || "/").split("?", 1)[0].replace(/\/+$/, "") || "/";
    if (host.endsWith("lkk.com") || host.endsWith("leekumkee.com")) return path;
    if (!host) return path;
    return path === "/" ? host : host + path;
  } catch (err) {
    return text.split("?", 1)[0];
  }
}

export function referrerClass(url, kind) {
  const path = referrerPath(url);
  if (!path) return "other";
  if (kind === "recipe") {
    if (PRODUCT_DETAIL.test(path)) return "product";
    if (RECIPE_LISTING.test(path)) return "listing";
    return "other";
  }
  if (RECIPE_DETAIL.test(path)) return "recipe";
  if (PRODUCT_LISTING.test(path)) return "listing";
  return "other";
}

function validDate(value) {
  if (!ISO_DATE.test(value)) return false;
  const date = new Date(value + "T00:00:00Z");
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

export function parseOriginOtherRequest(payload) {
  const host = String(payload?.host || "").trim().toLowerCase();
  const path = String(payload?.path || "").trim();
  const kind = String(payload?.kind || "").trim();
  const start = String(payload?.start || "").trim();
  const end = String(payload?.end || "").trim();
  if (!HOST_PROPERTY[host]) throw new Error("Unknown market");
  if (!path.startsWith("/") || path.startsWith("//") || path.length > 300) throw new Error("Invalid page path");
  if (kind !== "product" && kind !== "recipe") throw new Error("Invalid page type");
  if (!validDate(start) || !validDate(end) || start > end) throw new Error("Invalid date range");
  const days = (Date.parse(end + "T00:00:00Z") - Date.parse(start + "T00:00:00Z")) / 86400000;
  if (days > 400) throw new Error("Date range is too long");
  return { host, path, kind, start, end, propertyId: HOST_PROPERTY[host] };
}

async function runReport(token, propertyId, body) {
  const rows = [];
  let offset = 0;
  for (let page = 0; page < 5; page += 1) {
    const response = await fetch(
      "https://analyticsdata.googleapis.com/v1beta/properties/" + propertyId + ":runReport",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ ...body, limit: 10000, offset }),
      },
    );
    if (!response.ok) throw new Error("GA4 request failed with status " + response.status);
    const data = await response.json();
    const batch = Array.isArray(data.rows) ? data.rows : [];
    rows.push(...batch);
    if (batch.length < 10000) break;
    offset += batch.length;
  }
  return rows;
}

export async function topOtherPages(env, query) {
  const info = parseServiceAccount(env.GA4_SERVICE_ACCOUNT_JSON);
  const token = await googleAccessToken(info);
  const rows = await runReport(token, query.propertyId, {
    dateRanges: [{ startDate: query.start, endDate: query.end }],
    dimensions: [{ name: "pageReferrer" }],
    metrics: [{ name: "screenPageViews" }],
    dimensionFilter: {
      andGroup: {
        expressions: [
          {
            filter: {
              fieldName: "hostName",
              stringFilter: { matchType: "EXACT", value: query.host, caseSensitive: false },
            },
          },
          {
            filter: {
              fieldName: "pagePath",
              stringFilter: { matchType: "EXACT", value: query.path, caseSensitive: false },
            },
          },
        ],
      },
    },
  });
  const totals = new Map();
  let otherTotal = 0;
  for (const row of rows) {
    const referrer = row?.dimensionValues?.[0]?.value || "";
    const views = Number(row?.metricValues?.[0]?.value || 0);
    if (!(views > 0) || referrerClass(referrer, query.kind) !== "other") continue;
    const key = referrerKey(referrer);
    totals.set(key, (totals.get(key) || 0) + views);
    otherTotal += views;
  }
  const pages = [...totals.entries()]
    .map(([ref, views]) => ({ ref, views }))
    .sort((a, b) => b.views - a.views || a.ref.localeCompare(b.ref))
    .slice(0, 5);
  return { pages, otherTotal };
}
