from __future__ import annotations
import sqlite3, json
import datetime, json

# ---- base schema ----
BASE_SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  mode TEXT CHECK(mode IN ('audio','text')) NOT NULL,
  valence INTEGER CHECK(valence BETWEEN -2 AND 2) NOT NULL,
  energy INTEGER CHECK(energy BETWEEN -2 AND 2) NOT NULL,
  transcript TEXT NOT NULL,
  gratitude_cup REAL DEFAULT 0.0,
  wellbeing INTEGER DEFAULT 0,
  risk INTEGER DEFAULT 0,
  needs_json TEXT DEFAULT '[]',
  topics_json TEXT DEFAULT '[]',
  cbt_json TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS baseline (
  id INTEGER PRIMARY KEY CHECK (id=1),
  created_ts TEXT,
  pos_mu REAL, pos_sigma REAL,
  neg_mu REAL, neg_sigma REAL,
  coping_mu REAL, coping_sigma REAL,
  future_mu REAL, future_sigma REAL,
  grat_mu REAL, grat_sigma REAL
);

CREATE TABLE IF NOT EXISTS web_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, domain TEXT, seconds INTEGER,
  state TEXT, nudge TEXT
);
"""

# ---- Phase 0/1 ----
PHASE01_SCHEMA = """
CREATE TABLE IF NOT EXISTS activity_log (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT NOT NULL,
  kind TEXT NOT NULL,
  ref_id TEXT NOT NULL,
  label TEXT,
  meta  TEXT
);
CREATE INDEX IF NOT EXISTS idx_activity_by_date ON activity_log(local_date);
CREATE INDEX IF NOT EXISTS idx_activity_by_kind ON activity_log(kind);

CREATE TABLE IF NOT EXISTS mood_checks (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT NOT NULL,
  mood INTEGER NOT NULL,
  energy INTEGER,
  note TEXT
);
CREATE INDEX IF NOT EXISTS idx_mood_by_date ON mood_checks(local_date);
"""

# ---- Phase 3 ----
INTERACTIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS interactions (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT NOT NULL,
  type TEXT NOT NULL,
  minutes INTEGER NOT NULL,
  stress_before INTEGER,
  stress_after  INTEGER,
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_interactions_date ON interactions(local_date);
"""

# ---- Phase 4–5 (tables only; indexes created after migration) ----
PHASE45_TABLES = """
CREATE TABLE IF NOT EXISTS test_answers (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT,               -- may be added later on migrate
  instrument TEXT NOT NULL,      -- "quick5"
  answers_json TEXT NOT NULL,
  domain_scores_json TEXT,
  total REAL
);

CREATE TABLE IF NOT EXISTS test_results (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT,               -- may be added later on migrate
  instrument TEXT NOT NULL,      -- who5|phq9|gad7
  raw REAL NOT NULL,
  norm REAL NOT NULL,
  severity TEXT,
  details_json TEXT
);

CREATE TABLE IF NOT EXISTS wellbeing_daily (
  local_date TEXT PRIMARY KEY,
  score REAL NOT NULL,
  domains_json TEXT
);
"""

COACH_SCHEMA = """
CREATE TABLE IF NOT EXISTS coach_actions (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT NOT NULL,
  source TEXT DEFAULT 'auto',              -- 'auto' | 'manual'
  ref_session_id TEXT,                     -- optional link to a session
  plan_json TEXT NOT NULL,                 -- full plan payload
  actions_json TEXT NOT NULL,              -- list of actions for quick reads
  status TEXT DEFAULT 'open',              -- 'open' | 'done' | 'skipped' | 'expired'
  done_ts TEXT,                            -- when plan was closed
  notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_coach_by_date ON coach_actions(local_date);
CREATE INDEX IF NOT EXISTS idx_coach_by_status ON coach_actions(status);
"""

GRATITUDE_SCHEMA = """
CREATE TABLE IF NOT EXISTS gratitude_entries (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  local_date TEXT NOT NULL,
  items_json TEXT NOT NULL,     -- ['item1','item2','item3']
  cup REAL DEFAULT 0.0
);
CREATE INDEX IF NOT EXISTS idx_gratitude_date ON gratitude_entries(local_date);
"""



def _has_col(conn: sqlite3.Connection, table: str, col: str) -> bool:
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    return col in cols

def _ensure_col(conn: sqlite3.Connection, table: str, col: str, decl: str, default_sql: str = None):
    if not _has_col(conn, table, col):
        # cannot use parameters in ALTER TABLE default; embed literal carefully
        if default_sql is not None:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl} DEFAULT {default_sql}")
        else:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        conn.commit()

def _create_index_safe(conn: sqlite3.Connection, sql: str):
    try:
        conn.execute(sql)
        conn.commit()
    except sqlite3.OperationalError:
        # likely column missing in older table; ignore after migration path
        pass


def insert_gratitude(conn, rec: dict):
    """
    rec = {id, ts, local_date, items: list[str], cup: float}
    """
    conn.execute(
        "INSERT OR REPLACE INTO gratitude_entries (id, ts, local_date, items_json, cup) VALUES (?, ?, ?, ?, ?)",
        (rec["id"], rec["ts"], rec["local_date"], json.dumps(rec.get("items") or []), float(rec.get("cup") or 0.0))
    )
    conn.commit()

import datetime

def get_dashboard_kpis(conn, days: int = 7):
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days-1)
    s, e = start.isoformat(), end.isoformat()

    # sessions (avg wellbeing/risk/cup and count)
    cur = conn.execute(
        "SELECT substr(ts,1,10) AS day, wellbeing, risk, gratitude_cup "
        "FROM sessions "
        "WHERE substr(ts,1,10) BETWEEN ? AND ?",
        (s, e)
    )
    sess = cur.fetchall()
    if sess:
        n = len(sess)
        avg_wb = sum((r["wellbeing"] or 0) for r in sess) / n
        avg_rk = sum((r["risk"] or 0) for r in sess) / n
        journals = n
        avg_cup_sess = sum((r["gratitude_cup"] or 0.0) for r in sess) / n
    else:
        avg_wb = avg_rk = avg_cup_sess = 0.0
        journals = 0

    # explicit gratitude entries (avg cup)
    cur = conn.execute(
        "SELECT avg(cup) AS avg_cup FROM gratitude_entries "
        "WHERE local_date BETWEEN ? AND ?",
        (s, e)
    )
    row = cur.fetchone()
    avg_cup_grat = (row["avg_cup"] if row and row["avg_cup"] is not None else 0.0)

    # streak: consecutive days with at least one session, counting back from today
    streak = 0
    for i in range(0, 365):
        d = (end - datetime.timedelta(days=i)).isoformat()
        cur = conn.execute(
            "SELECT 1 FROM sessions WHERE substr(ts,1,10)=? LIMIT 1", (d,)
        )
        if cur.fetchone():
            streak += 1
        else:
            break

    return {
        "range": {"start": s, "end": e},
        "avg_wellbeing": round(avg_wb, 1),
        "avg_risk": round(avg_rk, 1),
        "journals": journals,
        "avg_gratitude_cup": round((avg_cup_sess + avg_cup_grat) / 2.0, 2),
        "streak_days": streak
    }


def get_dashboard_series(conn, days: int = 30):
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days-1)
    s, e = start.isoformat(), end.isoformat()

    dates = [(start + datetime.timedelta(days=i)).isoformat() for i in range(days)]
    out = {d: {"wellbeing": [], "risk": [], "cup": [], "mood": [], "interventions": 0} for d in dates}

    # sessions → daily aggregates
    cur = conn.execute(
        "SELECT substr(ts,1,10) AS day, wellbeing, risk, gratitude_cup "
        "FROM sessions "
        "WHERE substr(ts,1,10) BETWEEN ? AND ?",
        (s, e)
    )
    for r in cur.fetchall():
        d = r["day"]
        if d in out:
            if r["wellbeing"] is not None: out[d]["wellbeing"].append(r["wellbeing"])
            if r["risk"] is not None: out[d]["risk"].append(r["risk"])
            if r["gratitude_cup"] is not None: out[d]["cup"].append(r["gratitude_cup"])

    # moods → average per date
    cur = conn.execute(
        "SELECT local_date AS day, mood "
        "FROM mood_checks "
        "WHERE local_date BETWEEN ? AND ?",
        (s, e)
    )
    for r in cur.fetchall():
        d = r["day"]
        if d in out:
            out[d]["mood"].append(r["mood"])

    # interventions → count per day
    cur = conn.execute(
        "SELECT local_date AS day, COUNT(*) AS c "
        "FROM interactions "
        "WHERE local_date BETWEEN ? AND ? "
        "GROUP BY local_date",
        (s, e)
    )
    for r in cur.fetchall():
        d = r["day"]
        if d in out:
            out[d]["interventions"] = r["c"] or 0

    # collapse to daily means
    def avg(lst): return round(sum(lst)/len(lst), 1) if lst else None
    series = []
    for d in dates:
        v = out[d]
        series.append({
            "date": d,
            "wellbeing": avg(v["wellbeing"]),
            "risk": avg(v["risk"]),
            "gratitude_cup": avg(v["cup"]),
            "mood": avg(v["mood"]),
            "interventions": v["interventions"]
        })

    return {"range": {"start": s, "end": e}, "days": series}

def connect(db_path="solace.db"):
    conn = sqlite3.connect(
        db_path,
        check_same_thread=False,
        detect_types=sqlite3.PARSE_DECLTYPES | sqlite3.PARSE_COLNAMES
    )
    conn.row_factory = sqlite3.Row

    # 1) Create/ensure base tables
    conn.executescript(BASE_SCHEMA)
    conn.executescript(PHASE01_SCHEMA)
    conn.executescript(INTERACTIONS_SCHEMA)
    conn.executescript(PHASE45_TABLES)  # just tables; columns may be added below
    conn.commit()

    

    # 2) Migrations (add missing columns to existing tables)

    # sessions → prompt_ids (Phase 2)
    # sessions → audio_url (optional)
    _ensure_col(conn, "sessions", "audio_url", "TEXT", default_sql="''")
    _ensure_col(conn, "sessions", "prompt_ids", "TEXT", default_sql="''")

    # test_answers → Phase 4 columns
    _ensure_col(conn, "test_answers", "local_date", "TEXT",  default_sql="''")
    _ensure_col(conn, "test_answers", "instrument", "TEXT",  default_sql="'quick5'")
    _ensure_col(conn, "test_answers", "answers_json", "TEXT", default_sql="'[]'")
    _ensure_col(conn, "test_answers", "domain_scores_json", "TEXT", default_sql="'{}'")
    _ensure_col(conn, "test_answers", "total", "REAL", default_sql="NULL")

    # backfill test_answers
    conn.execute(
        "UPDATE test_answers "
        "SET local_date = COALESCE(NULLIF(local_date,''), substr(ts,1,10))"
    )
    conn.execute(
        "UPDATE test_answers "
        "SET instrument = 'quick5' "
        "WHERE instrument IS NULL OR instrument=''"
    )
    conn.execute(
        "UPDATE test_answers "
        "SET answers_json = '[]' "
        "WHERE answers_json IS NULL OR answers_json=''"
    )
    conn.execute(
        "UPDATE test_answers "
        "SET domain_scores_json = '{}' "
        "WHERE domain_scores_json IS NULL OR domain_scores_json=''"
    )

    conn.executescript(COACH_SCHEMA)
    conn.executescript(GRATITUDE_SCHEMA)

    conn.commit()
    # --- migrate coach_actions (drop stale shape, recreate fresh) ---
    def _table_exists(conn, name: str) -> bool:
        return bool(conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone())

    if _table_exists(conn, "coach_actions"):
        # if any required column is missing, drop the table (no data yet in dev)
        required = ["local_date", "plan_json", "actions_json", "status"]
        missing = [c for c in required if not _has_col(conn, "coach_actions", c)]
        if missing:
            conn.execute("DROP TABLE coach_actions")
            conn.commit()



    # test_results → ensure local_date (already created in PHASE45_TABLES, but migrate legacy)
    _ensure_col(conn, "test_results", "local_date", "TEXT", default_sql="''")
    conn.execute(
        "UPDATE test_results "
        "SET local_date = COALESCE(NULLIF(local_date,''), substr(ts,1,10))"
    )

   
    conn.commit()

    # 3) Indexes (safe to re-run)
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_test_answers_date ON test_answers(local_date)")
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_test_results_date ON test_results(local_date)")
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_activity_by_date ON activity_log(local_date)")
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_activity_by_kind ON activity_log(kind)")
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_mood_by_date ON mood_checks(local_date)")
    _create_index_safe(conn, "CREATE INDEX IF NOT EXISTS idx_interactions_date ON interactions(local_date)")


    if _has_col(conn, "test_answers", "d"):
        # ensure local_date is filled
        conn.execute(
            "UPDATE test_answers "
            "SET local_date = COALESCE(NULLIF(local_date,''), substr(ts,1,10))"
        )
        # set d = local_date (fallback to ts-derived date)
        conn.execute(
            "UPDATE test_answers "
            "SET d = COALESCE(NULLIF(d,''), local_date, substr(ts,1,10))"
        )
    conn.commit()

    if _has_col(conn, "test_answers", "qid"):
        conn.execute(
            "UPDATE test_answers "
            "SET qid = COALESCE(NULLIF(qid,''), 'BULK')"
        )
    if _has_col(conn, "test_answers", "ans"):
        conn.execute(
            "UPDATE test_answers "
            "SET ans = COALESCE(ans, 0)"
        )
    conn.commit()
    return conn


# ---------- session helpers ----------
def insert_session(conn, s):
    conn.execute("""INSERT OR REPLACE INTO sessions
        (id, ts, mode, valence, energy, transcript, gratitude_cup, wellbeing, risk, needs_json, topics_json, cbt_json, audio_url)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (s["id"], s["ts"], s["mode"], s["valence"], s["energy"], s["transcript"],
         float(s["gratitude"]["cup"]), int(s["scores"]["wellbeing"]), int(s["scores"]["risk"]),
         json.dumps(s.get("needs",[])), json.dumps(s.get("topics",[])), json.dumps(s["cbt"]),
         s.get("audio_url",""))
    ); conn.commit()


def latest_sessions(conn, limit=60):
    cur = conn.execute(
        "SELECT ts, wellbeing, risk, gratitude_cup FROM sessions ORDER BY ts ASC LIMIT ?",
        (limit,)
    )
    return cur.fetchall()

def get_session(conn, sid: str):
    cur = conn.execute(
        "SELECT cbt_json, wellbeing, risk FROM sessions WHERE id=?",
        (sid,)
    )
    row = cur.fetchone()
    if not row:
        return None
    cbt = json.loads(row["cbt_json"] if isinstance(row, sqlite3.Row) else row[0])
    wellbeing = row["wellbeing"] if isinstance(row, sqlite3.Row) else row[1]
    risk = row["risk"] if isinstance(row, sqlite3.Row) else row[2]
    return {"cbt": cbt, "scores": {"wellbeing": wellbeing, "risk": risk}}

# ---------- Phase 3 ----------
def insert_intervention(conn, rec: dict):
    conn.execute(
        """INSERT INTO interactions
           (id, ts, local_date, type, minutes, stress_before, stress_after, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            rec["id"], rec["ts"], rec["local_date"], rec["type"], rec["minutes"],
            rec.get("stress_before"), rec.get("stress_after"), rec.get("notes", "")
        )
    )
    conn.commit()

def insert_coach_plan(conn, rec: dict):
    """
    rec = {
      "id","ts","local_date","source","ref_session_id",
      "plan": dict, "actions": list[dict]
    }
    """
    conn.execute(
        """INSERT INTO coach_actions
           (id, ts, local_date, source, ref_session_id, plan_json, actions_json, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'open')""",
        (rec["id"], rec["ts"], rec["local_date"], rec.get("source","auto"),
         rec.get("ref_session_id"),
         json.dumps(rec["plan"]), json.dumps(rec.get("actions") or []))
    )
    conn.commit()

def mark_coach_action(conn, action_id: str, status: str, notes: str = None):
    # We keep status on the plan row (simple); for per-action status you can extend later.
    ts = datetime.datetime.utcnow().isoformat() + "Z"
    conn.execute(
        "UPDATE coach_actions SET status=?, done_ts=?, notes=COALESCE(notes,'') || ? WHERE id=?",
        (status, ts, (("\n"+notes) if notes else ""), action_id)
    )
    conn.commit()

def list_open_coach_actions(conn, days: int = 14):
    start = (datetime.date.today() - datetime.timedelta(days=days-1)).isoformat()
    cur = conn.execute(
        "SELECT id, ts, local_date, plan_json, actions_json FROM coach_actions "
        "WHERE status='open' AND local_date >= ? ORDER BY ts DESC",
        (start,)
    )
    rows = []
    for r in cur.fetchall():
        rows.append({
            "id": r["id"],
            "ts": r["ts"],
            "local_date": r["local_date"],
            "plan": json.loads(r["plan_json"] or "{}"),
            "actions": json.loads(r["actions_json"] or "[]"),
        })
    return rows

def get_latest_session_text(conn, days: int = 7):
    start = (datetime.date.today() - datetime.timedelta(days=days-1)).isoformat()
    cur = conn.execute(
        "SELECT id, ts, transcript FROM sessions WHERE substr(ts,1,10) >= ? ORDER BY ts DESC LIMIT 1",
        (start,)
    )
    r = cur.fetchone()
    if not r:
        return None, None
    return r["id"], r["transcript"]



# ---------- Phase 4–5 ----------
def insert_test_answers(conn, rec: dict):
    """
    Insert quick-5 answers.
    Handles legacy columns on older DBs: 'd', 'qid', 'ans' (NOT NULL).
    """
    has_d   = _has_col(conn, "test_answers", "d")
    has_qid = _has_col(conn, "test_answers", "qid")
    has_ans = _has_col(conn, "test_answers", "ans")

    cols = ["id","ts","local_date","instrument","answers_json","domain_scores_json","total"]
    vals = [
        rec["id"], rec["ts"], rec["local_date"], rec["instrument"],
        json.dumps(rec["answers"]),
        json.dumps(rec.get("domain_scores") or {}),
        rec.get("total"),
    ]
    if has_d:
        cols.append("d");   vals.append(rec["local_date"])  # keep legacy date col in sync
    if has_qid:
        cols.append("qid"); vals.append("BULK")             # placeholder for bulk multi-item row
    if has_ans:
        cols.append("ans"); vals.append(0)                  # placeholder score

    placeholders = ",".join(["?"] * len(cols))
    sql = f"INSERT INTO test_answers ({','.join(cols)}) VALUES ({placeholders})"
    conn.execute(sql, tuple(vals))
    conn.commit()



def insert_test_result(conn, rec: dict):
    conn.execute(
        """INSERT INTO test_results
           (id, ts, local_date, instrument, raw, norm, severity, details_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (rec["id"], rec["ts"], rec["local_date"], rec["instrument"],
         float(rec["raw"]), float(rec["norm"]), rec.get("severity"),
         json.dumps(rec.get("details") or {}))
    )
    conn.commit()

def upsert_wellbeing_daily(conn, local_date: str, score: float, domains: dict):
    conn.execute(
        """INSERT INTO wellbeing_daily(local_date, score, domains_json)
           VALUES (?, ?, ?)
           ON CONFLICT(local_date) DO UPDATE SET score=excluded.score, domains_json=excluded.domains_json
        """,
        (local_date, float(score), json.dumps(domains or {}))
    )
    conn.commit()

def get_latest_session_wellbeing_for_date(conn, local_date: str):
    cur = conn.execute(
        "SELECT wellbeing FROM sessions WHERE substr(ts,1,10)=? ORDER BY ts DESC LIMIT 1",
        (local_date,)
    )
    row = cur.fetchone()
    return (row["wellbeing"] if row and isinstance(row, sqlite3.Row) else (row[0] if row else None))

def get_tests_for_date(conn, local_date: str):
    out = {"who5": None, "phq9": None, "gad7": None, "quick5": None}
    cur = conn.execute(
        "SELECT instrument, norm FROM test_results WHERE local_date=?",
        (local_date,)
    )
    for inst, norm in cur.fetchall():
        out[inst] = float(norm)
    cur = conn.execute(
        "SELECT domain_scores_json FROM test_answers WHERE local_date=? AND instrument='quick5' ORDER BY ts DESC LIMIT 1",
        (local_date,)
    )
    r = cur.fetchone()
    if r:
        ds = json.loads(r["domain_scores_json"] if isinstance(r, sqlite3.Row) else r[0])
        out["quick5"] = ds
    return out
