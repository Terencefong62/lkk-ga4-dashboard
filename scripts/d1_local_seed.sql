-- Local test data only. Do not apply this file to preview or production databases.

INSERT OR REPLACE INTO properties (host, label, property_id, region) VALUES
  ('hk.lkk.com', 'Hong Kong', '377253102', 'APAC'),
  ('usa.lkk.com', 'United States', '398685110', 'Americas');

INSERT OR REPLACE INTO overview_daily (host, date, sessions, users, views) VALUES
  ('hk.lkk.com', '2026-12-19', 1200, 900, 2400),
  ('hk.lkk.com', '2026-12-20', 1100, 860, 2210),
  ('usa.lkk.com', '2026-12-19', 3400, 2500, 6100),
  ('usa.lkk.com', '2026-12-20', 3550, 2610, 6400);

INSERT OR REPLACE INTO traffic_daily (host, date, source, medium, sessions) VALUES
  ('hk.lkk.com', '2026-12-20', 'google', 'organic', 480),
  ('hk.lkk.com', '2026-12-20', '(direct)', '(none)', 310),
  ('usa.lkk.com', '2026-12-20', 'google', 'organic', 1500);

INSERT OR REPLACE INTO content_pages (host, kind, path, title, views) VALUES
  ('hk.lkk.com', 'product', '/products/oyster-sauce', 'Oyster Sauce', 420),
  ('hk.lkk.com', 'recipe', '/recipes/swiss-chicken-wings', 'Swiss Chicken Wings', 260),
  ('usa.lkk.com', 'product', '/products/oyster-sauce', 'Oyster Sauce', 880);

INSERT OR REPLACE INTO insights (host, start_date, end_date, body) VALUES
  ('hk.lkk.com', '2026-12-14', '2026-12-20', 'Local seed insight for Hong Kong.');

INSERT OR REPLACE INTO sync_status (id, environment, last_success_at, last_attempt_at, status, detail) VALUES
  (1, 'local', '2026-12-21T00:00:00Z', '2026-12-21T00:00:00Z', 'seeded', 'Local test data only. Production sync is disabled.');
