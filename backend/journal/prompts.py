# backend/journal/prompts.py
from __future__ import annotations
import json, collections, sqlite3, hashlib, datetime as dt

GENERIC = [
    "What went a tiny bit better than you expected today?",
    "Name one small step you could take tomorrow.",
    "What felt supportive (or could be) in the last day?",
    "If today was 5% better, what made it so?",
    "What’s one thing you handled despite doubts?",
    "What can future-you thank present-you for?"
]

def _hash_id(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]

def _recent_rows(conn: sqlite3.Connection, days: int = 7):
    # Compute cutoff in UTC; sessions.ts is ISO with 'Z'
    cutoff = (dt.datetime.utcnow() - dt.timedelta(days=days)).isoformat() + "Z"
    cur = conn.execute(
        "SELECT cbt_json FROM sessions WHERE ts >= ? ORDER BY ts DESC",
        (cutoff,)
    )
    out = []
    rows = cur.fetchall()
    for r in rows:
        # support tuple or sqlite3.Row
        cbt_text = r["cbt_json"] if (hasattr(r, "keys") and "cbt_json" in r.keys()) else r[0]
        if not cbt_text:
            continue
        try:
            out.append(json.loads(cbt_text))
        except Exception:
            # skip malformed JSON; keep endpoint healthy
            continue
    return out

def _top_distortion(rows):
    bag = collections.Counter()
    for obj in rows:
        for d in (obj.get("distortions") or []):
            name = (d or "").strip().lower()
            if name: bag[name] += 1
    return bag.most_common(1)[0][0] if bag else None

def _top_emotion(rows):
    bag = collections.Counter()
    for obj in rows:
        for e in (obj.get("emotions") or []):
            name = ((e or {}).get("name") or "").strip().lower()
            if name: bag[name] += 1
    return bag.most_common(1)[0][0] if bag else None

def derive_prompts(conn: sqlite3.Connection, days: int = 7, n: int = 6):
    rows = _recent_rows(conn, days=days)
    picks = []

    d = _top_distortion(rows)
    if d:
        txt = f"What evidence today challenges the {d} pattern?"
        picks.append({"id": _hash_id(txt), "text": txt, "source": "history"})

    e = _top_emotion(rows)
    if e:
        txt = f"When {e} showed up, what softened it (even briefly)?"
        picks.append({"id": _hash_id(txt), "text": txt, "source": "history"})

    # Fill up to n with generics
    for g in GENERIC:
        if len(picks) >= n: break
        picks.append({"id": _hash_id(g), "text": g, "source": "generic"})

    return picks[:n]
