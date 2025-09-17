# backend/store/migrations_p01.py
import sqlite3, os

DB_PATH = os.environ.get("SOLACE_DB", "solace.db")
con = sqlite3.connect(DB_PATH)
cur = con.cursor()

# Unified timeline for everything the user does
cur.execute("""
CREATE TABLE IF NOT EXISTS activity_log(
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,           -- UTC ISO (e.g., 2025-09-09T10:11:12Z)
  local_date TEXT NOT NULL,   -- YYYY-MM-DD (client's local date)
  kind TEXT NOT NULL,         -- mood|journal|intervention|test|reframe|gratitude|crisis
  ref_id TEXT NOT NULL,       -- points to a row in the feature table
  label TEXT,
  meta  TEXT                  -- JSON: small blob (mood, deltas, scores)
);
""")
cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_by_date ON activity_log(local_date)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_activity_by_kind ON activity_log(kind)")

# Quick “How are you today?”
cur.execute("""
CREATE TABLE IF NOT EXISTS mood_checks(
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,           -- UTC ISO
  local_date TEXT NOT NULL,   -- YYYY-MM-DD
  mood INTEGER NOT NULL,      -- 1..10
  energy INTEGER,             -- optional 1..10
  note TEXT
);
""")
cur.execute("CREATE INDEX IF NOT EXISTS idx_mood_by_date ON mood_checks(local_date)")

con.commit()
con.close()
print("OK: Phase 0 tables ready.")
