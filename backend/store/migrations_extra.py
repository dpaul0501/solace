# backend/store/migrations_extra.py
import sqlite3, json, os
DB_PATH = os.environ.get("SOLACE_DB", "solace.db")
con = sqlite3.connect(DB_PATH)
cur = con.cursor()

cur.execute("""CREATE TABLE IF NOT EXISTS question_bank(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  domain TEXT NOT NULL,         -- stress|mood|sleep|anxiety|depression|custom
  text TEXT NOT NULL,
  reverse INTEGER DEFAULT 0,    -- 1 if reverse-scored
  scale_max INTEGER DEFAULT 3,  -- 0..scale_max (e.g., 0..3 or 0..4)
  active INTEGER DEFAULT 1
);""")

cur.execute("""CREATE TABLE IF NOT EXISTS question_ask(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  d TEXT NOT NULL,              -- YYYY-MM-DD (local)
  qid INTEGER NOT NULL
);""")

cur.execute("""CREATE TABLE IF NOT EXISTS test_answers(
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  d TEXT NOT NULL,              -- YYYY-MM-DD
  qid INTEGER NOT NULL,
  domain TEXT NOT NULL,
  ans INTEGER NOT NULL
);""")

cur.execute("""CREATE TABLE IF NOT EXISTS wellbeing_daily(
  d TEXT PRIMARY KEY,
  score INTEGER NOT NULL,       -- 0..100
  domains TEXT                  -- JSON: {"stress":..,"mood":..}
);""")

cur.execute("""CREATE TABLE IF NOT EXISTS goals(
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  text TEXT NOT NULL,
  due TEXT,                     -- optional ISO date
  status TEXT DEFAULT 'open',   -- open|done|skip
  audio_path TEXT               -- optional local file path
);""")

cur.execute("""CREATE TABLE IF NOT EXISTS coach_actions(
  id TEXT PRIMARY KEY,
  d TEXT NOT NULL,
  belief TEXT NOT NULL,
  action TEXT NOT NULL,
  source_session_id TEXT,
  completed INTEGER DEFAULT 0   -- 0/1
);""")

con.commit()
con.close()
print("OK: extra tables ready.")
