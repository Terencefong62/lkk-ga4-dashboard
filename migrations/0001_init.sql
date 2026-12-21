-- Dashboard API store for local, preview, and production D1 databases.

CREATE TABLE IF NOT EXISTS properties (
  host TEXT PRIMARY KEY,
  label TEXT NOT NULL,
  property_id TEXT NOT NULL,
  region TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS overview_daily (
  host TEXT NOT NULL,
  date TEXT NOT NULL,
  sessions INTEGER NOT NULL DEFAULT 0,
  users INTEGER NOT NULL DEFAULT 0,
  views INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (host, date)
);

CREATE TABLE IF NOT EXISTS traffic_daily (
  host TEXT NOT NULL,
  date TEXT NOT NULL,
  source TEXT NOT NULL,
  medium TEXT NOT NULL,
  sessions INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (host, date, source, medium)
);

CREATE TABLE IF NOT EXISTS content_pages (
  host TEXT NOT NULL,
  kind TEXT NOT NULL,
  path TEXT NOT NULL,
  title TEXT NOT NULL,
  views INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (host, kind, path)
);

CREATE TABLE IF NOT EXISTS insights (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  host TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  body TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_status (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  environment TEXT NOT NULL,
  last_success_at TEXT,
  last_attempt_at TEXT,
  status TEXT NOT NULL,
  detail TEXT
);
