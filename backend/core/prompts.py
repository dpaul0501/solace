from __future__ import annotations
from typing import Dict, Any, List
import re, sqlite3
from datetime import datetime, timedelta

# Pull lightweight “history” signals from DB
def recent_signals(DB, days=7) -> Dict[str, Any]:
    try:
        cur = DB.execute("""
            SELECT ts, cbt_json, valence, energy
            FROM sessions
            WHERE ts >= datetime('now', ?)
            ORDER BY ts DESC
            LIMIT 50
        """, (f'-{days} days',))
        distortions = {}
        last_val = 0
        last_energy = 0
        for ts, cbt_json, v, e in cur.fetchall():
            last_val, last_energy = v, e
            try:
                import json
                cbt = json.loads(cbt_json or "{}")
                for d in (cbt.get("distortions") or []):
                    distortions[d] = distortions.get(d, 0) + 1
            except Exception:
                pass
        top_distortion = max(distortions, key=distortions.get) if distortions else ""
        return {"last_valence": last_val, "last_energy": last_energy, "top_distortion": top_distortion}
    except Exception:
        return {"last_valence":0, "last_energy":0, "top_distortion":""}

# Decide guided next prompt category based on last turn + history
def guided_prompt(DB, last_user_text: str) -> Dict[str,str]:
    low = (last_user_text or "").lower()
    hist = recent_signals(DB)

    # crisis soft-detect hint (we let firstaid handle banners)
    if any(k in low for k in ["panic", "overwhelm", "can't sleep", "insomnia"]):
        return {"prompt": "If you’re up for it, what felt most intense about it, and what—if anything—softened it even a little?"}

    # history-based nudge
    if hist["top_distortion"] == "catastrophizing":
        return {"prompt":"Would you like to try a quick reality-check—what facts point another way, even slightly?"}
    if hist["top_distortion"] == "all-or-nothing":
        return {"prompt":"What might a 5% version look like—something small that still moves things forward?"}

    # measuring (subtle; 1–5 scale)
    if re.search(r"\b(sleep|insomnia|tired)\b", low):
        return {"prompt":"On a quick 1–5, how was sleep last night? (1=very poor, 5=rested enough)"}
    if re.search(r"\b(work|deadline|pressure|stress)\b", low):
        return {"prompt":"On a quick 1–5, how strong did the stress feel today? (1=very light, 5=overwhelming)"}

    # general reflective follow-up
    if re.search(r"\b(sad|down|lonely|blue|hopeless)\b", low):
        return {"prompt":"Thanks for sharing that. What felt most heavy about it—and was there anything small that helped, even briefly?"}
    if re.search(r"\b(anxious|anxiety|worry|panic|nervous)\b", low):
        return {"prompt":"Makes sense your body feels on alert. What’s one tiny step that could make the next hour 5% easier?"}

    # default
    return {"prompt":"What part of this matters most to you right now?"}
