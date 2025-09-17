# backend/wellbeing/compute.py
from __future__ import annotations
from typing import Dict, Any
from backend.store.db import get_latest_session_wellbeing_for_date, get_tests_for_date, upsert_wellbeing_daily

def compute_daily_and_upsert(DB, local_date: str) -> Dict[str, Any]:
    """
    Combine tests (70%) + session wellbeing (30%) → daily score.
    Tests preference:
      - If WHO-5 available → wellbeing component = who5.norm
      - Else derive average of Quick-5 domains (if present)
      - PHQ-9 and GAD-7 are also converted to wellbeing_norm and can be averaged in
    """
    tests = get_tests_for_date(DB, local_date)  # {"who5":norm, "phq9":norm, "gad7":norm, "quick5":{dom:..}}
    session_wb = get_latest_session_wellbeing_for_date(DB, local_date)

    # build a tests wellbeing composite
    parts = []
    domains = {}

    # WHO-5 direct wellbeing 0..100
    if tests["who5"] is not None:
        parts.append(float(tests["who5"]))

    # PHQ-9 and GAD-7 are already converted to wellbeing_norm in the scoring
    if tests["phq9"] is not None:
        parts.append(float(tests["phq9"]))
    if tests["gad7"] is not None:
        parts.append(float(tests["gad7"]))

    # Quick-5 contributes per-domain
    q5 = tests["quick5"]
    if isinstance(q5, dict) and q5:
        # store domains (even if WHO/PHQ/GAD exist)
        for k, v in q5.items():
            if v is not None:
                domains[k] = float(v)
        # also contribute to overall tests composite
        qvals = [float(v) for v in q5.values() if v is not None]
        if qvals:
            parts.append(sum(qvals)/len(qvals))

    if parts:
        tests_score = sum(parts)/len(parts)
    else:
        tests_score = None

    # Combine with session wellbeing (if present)
    if tests_score is None and session_wb is None:
        daily = 50.0  # neutral fallback
    elif tests_score is None:
        daily = float(session_wb)
    elif session_wb is None:
        daily = float(tests_score)
    else:
        daily = 0.7 * float(tests_score) + 0.3 * float(session_wb)

    upsert_wellbeing_daily(DB, local_date, daily, domains)
    return {"date": local_date, "score": daily, "domains": domains, "components": {"tests": tests_score, "session": session_wb}}
