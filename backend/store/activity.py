# backend/store/activity.py
import uuid, datetime, json
from typing import Optional, Dict, Any

def log_activity(
    DB,
    kind: str,
    ref_id: str,
    label: str = "",
    meta: Optional[Dict[str, Any]] = None,
    local_date: Optional[str] = None,
):
    """
    Insert a single row in activity_log and return the activity id.
    - DB: sqlite3.Connection
    - kind: mood|journal|intervention|test|reframe|gratitude|crisis
    - ref_id: feature table id
    - label: short human label (e.g., "Mood 6/10", "Breathing 2m")
    - meta: small JSON (e.g., {"mood":6,"energy":5} or {"delta":15})
    - local_date: YYYY-MM-DD (if None, uses today's local date on server)
    """
    aid = str(uuid.uuid4())
    ts = datetime.datetime.utcnow().isoformat() + "Z"
    d = local_date or datetime.date.today().isoformat()
    DB.execute(
        "INSERT INTO activity_log(id, ts, local_date, kind, ref_id, label, meta) VALUES (?,?,?,?,?,?,?)",
        (aid, ts, d, kind, ref_id, label, json.dumps(meta or {}))
    )
    DB.commit()
    return aid
