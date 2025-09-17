# backend/tests/instruments.py
from __future__ import annotations
import random
from typing import List, Dict

# ---------- Quick-5 bank (1 per domain) ----------
QUICK5_BANK = [
    {"qid":"STRESS_1","domain":"stress","text":"I felt under pressure today.","scale":"0..4 (0=Not at all, 4=Nearly all day)"},
    {"qid":"MOOD_1","domain":"mood","text":"I felt hopeful about the future.","scale":"0..4 (reverse)"},
    {"qid":"SLEEP_1","domain":"sleep","text":"My sleep felt restful.","scale":"0..4 (reverse)"},
    {"qid":"ANX_1","domain":"anxiety","text":"I felt nervous or on edge.","scale":"0..4"},
    {"qid":"DEP_1","domain":"depression","text":"I felt down or had little interest.","scale":"0..4"},
    # (You can add more items per domain and randomize)
]

# domains for normalization to 0..100
DOMAINS = ["stress","mood","sleep","anxiety","depression"]

def get_quick5(n: int = 5) -> List[Dict]:
    # for now: return 1 per domain (keeps it stable)
    out = []
    seen = set()
    for row in QUICK5_BANK:
        if row["domain"] in seen: continue
        out.append(row); seen.add(row["domain"])
        if len(out) >= n: break
    # if fewer than n, fill with random extra
    if len(out) < n:
        pool = [r for r in QUICK5_BANK if r["qid"] not in [x["qid"] for x in out]]
        random.shuffle(pool)
        out.extend(pool[:(n - len(out))])
    return out[:n]

def score_quick5(answers: List[Dict]) -> Dict[str, float]:
    """
    answers: [{"qid":"STRESS_1","ans":0..4}, ...]
    Normalize each domain to 0..100 where 100=better wellbeing:
      - stress/anxiety/depression are symptom ↑ → invert: 100 - (ans/4*100)
      - mood/sleep are positive ↑ → direct: (ans/4*100)
    Returns {"stress":..,"mood":..,"sleep":..,"anxiety":..,"depression":..}
    """
    domain_vals: Dict[str, list] = {d: [] for d in DOMAINS}
    for a in answers:
        qid = a.get("qid"); val = int(a.get("ans", 0))
        row = next((r for r in QUICK5_BANK if r["qid"] == qid), None)
        if not row: continue
        domain = row["domain"]
        # handle reversals (marked in scale)
        is_reverse = "reverse" in (row.get("scale") or "").lower()
        v = max(0, min(val, 4)) / 4.0 * 100.0
        if domain in ("stress","anxiety","depression") and not is_reverse:
            v = 100.0 - v  # invert symptoms
        if is_reverse and domain in ("mood","sleep"):
            v = 100.0 - v  # reverse-scored positives
        domain_vals[domain].append(v)

    out = {}
    for d in DOMAINS:
        vals = domain_vals[d]
        out[d] = sum(vals)/len(vals) if vals else None
    return out

# ---------- Full instruments ----------

WHO5_QUESTIONS = [
    # scored 0..5 each, total*4 gives 0..100 wellbeing
    "I have felt cheerful and in good spirits.",
    "I have felt calm and relaxed.",
    "I have felt active and vigorous.",
    "I woke up feeling fresh and rested.",
    "My daily life has been filled with things that interest me.",
]

PHQ9_QUESTIONS = [
    # scored 0..3 each (0=not at all .. 3=nearly every day), sum 0..27
    "Little interest or pleasure in doing things.",
    "Feeling down, depressed, or hopeless.",
    "Trouble falling or staying asleep, or sleeping too much.",
    "Feeling tired or having little energy.",
    "Poor appetite or overeating.",
    "Feeling bad about yourself — or that you are a failure.",
    "Trouble concentrating on things.",
    "Moving/speaking slowly or being fidgety or restless.",
    "Thoughts that you would be better off dead, or of hurting yourself.",
]

GAD7_QUESTIONS = [
    # scored 0..3 each, sum 0..21
    "Feeling nervous, anxious, or on edge.",
    "Not being able to stop or control worrying.",
    "Worrying too much about different things.",
    "Trouble relaxing.",
    "Being so restless that it is hard to sit still.",
    "Becoming easily annoyed or irritable.",
    "Feeling afraid as if something awful might happen.",
]

def score_who5(ans: list) -> dict:
    # ans: list of 5 ints 0..5 → total 0..25 → *4 to 0..100 wellbeing
    vals = [max(0, min(int(x), 5)) for x in ans]
    raw = sum(vals)
    norm = (raw / 25.0) * 100.0
    # WHO-5 low wellbeing often flagged if raw<13 → norm<52
    severity = "low" if raw < 13 else "normal"
    return {"raw": raw, "norm": norm, "severity": severity}

def score_phq9(ans: list) -> dict:
    # sum 0..27 → higher = worse; normalize to symptoms 0..100 then invert to wellbeing
    vals = [max(0, min(int(x), 3)) for x in ans]
    raw = sum(vals)
    symptom_norm = (raw / 27.0) * 100.0
    wellbeing_norm = 100.0 - symptom_norm
    if raw <= 4: sev = "none"
    elif raw <= 9: sev = "mild"
    elif raw <= 14: sev = "moderate"
    elif raw <= 19: sev = "moderately severe"
    else: sev = "severe"
    return {"raw": raw, "norm": wellbeing_norm, "severity": sev, "symptom_norm": symptom_norm}

def score_gad7(ans: list) -> dict:
    # sum 0..21 → higher = worse; normalize to symptoms 0..100 then invert to wellbeing
    vals = [max(0, min(int(x), 3)) for x in ans]
    raw = sum(vals)
    symptom_norm = (raw / 21.0) * 100.0
    wellbeing_norm = 100.0 - symptom_norm
    if raw <= 4: sev = "none"
    elif raw <= 9: sev = "mild"
    elif raw <= 14: sev = "moderate"
    else: sev = "severe"
    return {"raw": raw, "norm": wellbeing_norm, "severity": sev, "symptom_norm": symptom_norm}
