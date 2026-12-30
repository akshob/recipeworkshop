CREATE TABLE submissions (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT NOT NULL,
  ingredients TEXT NOT NULL,
  steps TEXT NOT NULL,
  contact TEXT,
  credit TEXT,
  permission INTEGER NOT NULL CHECK (permission = 1),
  received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE telemetry_daily (
  day TEXT NOT NULL,
  platform TEXT NOT NULL CHECK (platform IN ('ios', 'android')),
  name TEXT NOT NULL,
  value TEXT NOT NULL,
  count INTEGER NOT NULL CHECK (count > 0),
  PRIMARY KEY (day, platform, name, value)
) STRICT;
