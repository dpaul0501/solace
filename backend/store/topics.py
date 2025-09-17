from __future__ import annotations
import re, collections, datetime
from sqlite3 import Connection

STOP = set(("the a an and or but i you we they he she it my your our is are was were to of in on at for from with as by about into over after before this that these those have has had do did doing not no yes very just really".split()))

def _norm(s: str) -> list[str]:
    toks = re.findall(r"[a-zA-Z][a-zA-Z\-']{1,}", (s or "").lower())
    return [t for t in toks if t not in STOP and len(t) > 2]

def top_topics(conn: Connection, days: int = 14, k: int = 10):
    end = datetime.date.today()
    start = end - datetime.timedelta(days=days-1)
    s, e = start.isoformat(), end.isoformat()

    cur = conn.execute(
        "SELECT transcript, cbt_json FROM sessions WHERE substr(ts,1,10) BETWEEN ? AND ?",
        (s, e)
    )
    bag = collections.Counter()
    for r in cur.fetchall():
        txt = (r["transcript"] or "")
        bag.update(_norm(txt))
        # boost CBT distortions/emotions words if present
        try:
            import json
            cbt = json.loads(r["cbt_json"] or "{}")
            for d in cbt.get("distortions", []):
                bag[d.lower().replace(" ", "_")] += 3
            for eobj in cbt.get("emotions", []):
                nm = (eobj.get("name") or "").lower().replace(" ", "_")
                if nm: bag[nm] += 2
        except Exception:
            pass

    pairs = bag.most_common(k)
    total = sum(c for _, c in pairs) or 1
    topics = [{"term": t, "count": c, "weight": round(100.0 * c/total, 1)} for t, c in pairs]
    return {"range": {"start": s, "end": e}, "topics": topics}
