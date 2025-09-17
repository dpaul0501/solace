# backend/analyze/tests.py
from __future__ import annotations
from typing import List, Dict, Any

# ---- WHO-5 ----
# 5 items, each 0..5 (At no time=0 ... All of the time=5)
# Raw: 0..25; Norm: raw*4 -> 0..100 (higher = better well-being)
def score_who5(items: List[int]) -> Dict[str, Any]:
    vals = [(int(x) if x is not None else 0) for x in items][:5]
    raw = sum(min(max(v, 0), 5) for v in vals)
    norm = round(raw * 4.0, 1)
    # Simple interpretation (optional)
    # < 50 => poor well-being; consider further evaluation
    severity = "low" if norm < 50 else "ok"
    return {"raw": raw, "norm": norm, "severity": severity, "details": {"items": vals}}

# ---- PHQ-9 ----
# 9 items, each 0..3; Raw: 0..27 (higher = worse). Norm invert to 0..100 (higher = better).
def score_phq9(items: List[int]) -> Dict[str, Any]:
    vals = [(int(x) if x is not None else 0) for x in items][:9]
    raw = sum(min(max(v, 0), 3) for v in vals)
    # invert to "well-being style" (100 good, 0 bad)
    norm = round(100.0 - (raw / 27.0) * 100.0, 1)
    # PHQ-9 severity (clinical screening guidance)
    if raw <= 4: sev = "minimal"
    elif raw <= 9: sev = "mild"
    elif raw <= 14: sev = "moderate"
    elif raw <= 19: sev = "moderately-severe"
    else: sev = "severe"
    return {"raw": raw, "norm": norm, "severity": sev, "details": {"items": vals}}

# ---- GAD-7 ----
# 7 items, each 0..3; Raw: 0..21 (higher = worse). Norm invert 0..100.
def score_gad7(items: List[int]) -> Dict[str, Any]:
    vals = [(int(x) if x is not None else 0) for x in items][:7]
    raw = sum(min(max(v, 0), 3) for v in vals)
    norm = round(100.0 - (raw / 21.0) * 100.0, 1)
    if raw <= 4: sev = "minimal"
    elif raw <= 9: sev = "mild"
    elif raw <= 14: sev = "moderate"
    else: sev = "severe"
    return {"raw": raw, "norm": norm, "severity": sev, "details": {"items": vals}}

# ---- Quick-5 domains (already used) ----
# answers = [{"qid":"STRESS_1","ans":0..4}, ...]  (0=good .. 4=bad)
# Normalize each domain to 0..100 (higher = better). Feel free to tweak weights later.
def score_quick5(answers: List[dict]) -> Dict[str, float]:
    # Map qid prefix -> domain
    dom_map = {
        "STRESS": "stress",
        "MOOD": "mood",
        "SLEEP": "sleep",
        "ANX": "anxiety",
        "DEP": "depression",
    }
    out = {"stress": None, "mood": None, "sleep": None, "anxiety": None, "depression": None}
    for a in answers or []:
        qid = str(a.get("qid","")).upper()
        ans = int(a.get("ans", 0))
        ans = max(0, min(ans, 4))
        for key, dom in dom_map.items():
            if qid.startswith(key):
                # invert 0..4 (bad) to 100..0 (good)
                out[dom] = round((4 - ans) * 25.0, 1)
                break
    return out
