# backend/analyze/retrospect.py
from __future__ import annotations
import re, json, math
from collections import Counter, defaultdict
from typing import List, Dict, Any

_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]+")
LOWER = lambda s: (s or "").lower()

# Distortion aliases → canonical
DISTORTION_MAP = {
    "all-or-nothing thinking": "all-or-nothing",
    "all or nothing": "all-or-nothing",
    "black-and-white": "all-or-nothing",
    "catastrophizing": "catastrophizing",
    "mind reading": "mind_reading",
    "mind-reading": "mind_reading",
    "overgeneralization": "overgeneralization",
    "fortune telling": "fortune_telling",
    "should statements": "shoulds",
    "should": "shoulds",
    "labeling": "labeling",
    "personalization": "personalization",
    "magnification": "magnification",
    "minimization": "minimization",
}

# Simple life-domain themes (extend as needed)
THEME_KEYS = {
    "work": ["work", "deadline", "boss", "meeting", "project", "email", "career"],
    "sleep": ["sleep", "insomnia", "tired", "awake", "restless"],
    "anxiety": ["anxiety", "anxious", "panic"],
    "depression": ["depressed", "depression", "sadness", "hopeless"],
    "relationships": ["relationship", "partner", "family", "friend", "friends", "lonely"],
    "health": ["health", "sick", "illness", "pain", "doctor"],
    "money": ["money", "rent", "bills", "debt", "finance"],
    "study": ["study", "exam", "assignment", "university", "school"],
}

# Quick reframes (CBT/NLP-flavored) for distortions & themes
REFRAME_BANK = {
    "catastrophizing": [
        "What’s the most likely outcome, not the worst-case?",
        "If this were a friend, what would you tell them about how capable they are?"
    ],
    "all-or-nothing": [
        "Progress counts even when it isn’t perfect.",
        "Aim for ‘good enough’—done today beats perfect later."
    ],
    "mind_reading": [
        "Do I have direct evidence for what others think?",
        "I can check assumptions by asking or waiting for facts."
    ],
    "overgeneralization": [
        "One event isn’t a life pattern.",
        "Collect 3 examples that went differently."
    ],
    "shoulds": [
        "Trade ‘should’ for ‘could’—what’s a helpful next step?",
        "Values-driven choices beat rigid rules."
    ],
    "work": [
        "One small step breaks inertia. What’s a 10-minute task?",
        "Batch similar tasks to calm the mental clutter."
    ],
    "sleep": [
        "Try a short wind-down (dim lights, no screens) 30 min before bed.",
        "If awake >20 min, reset: light stretch, then back to bed."
    ],
    "relationships": [
        "Name a feeling + a need (“I felt ___; I’d love ___”).",
        "Choose one caring micro-gesture today."
    ],
    "anxiety": [
        "Try 2 minutes of box breathing (4-4-4-4).",
        "Narrow focus: one small, concrete action now."
    ],
    "depression": [
        "Schedule a 5-minute activity you usually enjoy.",
        "Reach out to one supportive person with a short hello."
    ],
    "money": [
        "List the next two bills and one simple step for each.",
        "Chunk a longer task into a 10-minute budgeting pass."
    ],
}

BELIEF_PATTERNS = [
    (re.compile(r"\balways\b|\bnever\b"), "overgeneralization"),
    (re.compile(r"\bshould(n't)?\b"), "shoulds"),
    (re.compile(r"\bi am\b|\bi'm\b"), "identity"),
    (re.compile(r"\bi can'?t\b"), "helplessness"),
]

def _sentences(text: str) -> List[str]:
    t = (text or "").strip()
    # Simple sentence split—good enough for short journals
    parts = re.split(r"(?<=[\.\!\?])\s+", t)
    return [p.strip() for p in parts if p.strip()]

def _evidence_for_term(text: str, term: str, max_items=4) -> List[str]:
    out: List[str] = []
    tt = (term or "").replace("_", " ")
    for s in _sentences(text):
        if tt.lower() in s.lower():
            out.append(s)
            if len(out) >= max_items: break
    return out

def _belief_hits(text: str) -> List[str]:
    low = LOWER(text)
    hits = []
    for rx, name in BELIEF_PATTERNS:
        if rx.search(low):
            hits.append(name)
    return list(dict.fromkeys(hits))  # uniq, keep order

def _tokenize(text: str) -> List[str]:
    return [w.group(0).lower() for w in _WORD.finditer(text or "")]

def _score_severity(cbt: dict) -> float:
    """
    Severity proxy: average emotion intensity (0..100) if present.
    """
    try:
        em = cbt.get("emotions") or []
        vals = [float(e.get("intensity", 0)) for e in em if isinstance(e, dict)]
        return sum(vals)/len(vals) if vals else 0.0
    except Exception:
        return 0.0

def top_terms(data: List[Dict[str, Any]], k: int = 12) -> List[Dict[str, Any]]:
    """
    data: [{"ts":..., "transcript": str, "cbt": dict}, ...]
    Returns list of topics with: rank, term, count, weight(0..100), type,
                                 evidence[], reframes[], severity(0..100), sticky(0..1), beliefs[]
    """
    # 1) Counters and session coverage
    word_counter = Counter()
    theme_counter = Counter()
    distort_counter = Counter()
    sessions_with_term = defaultdict(set)  # term -> set(session_index)
    severity_acc = defaultdict(float)      # term -> sum severity
    severity_n   = defaultdict(int)

    total_sessions = len(data) or 1

    # Build counters
    for idx, row in enumerate(data):
        text = row.get("transcript") or ""
        cbt  = row.get("cbt") or {}
        tokens = set(_tokenize(text))

        # themes by keyword
        for theme, keys in THEME_KEYS.items():
            if any(k in tokens for k in keys):
                theme_counter[theme] += 1
                sessions_with_term[theme].add(idx)

        # distortions from CBT
        for d in (cbt.get("distortions") or []):
            can = DISTORTION_MAP.get(d.lower().strip(), d.lower().strip())
            if can:
                distort_counter[can] += 1
                sessions_with_term[can].add(idx)

        # fallback: top generic words (lightweight)
        for w in tokens:
            if len(w) < 3:  # skip very short
                continue
            if w in set().union(*THEME_KEYS.values()):
                continue
            if w in DISTORTION_MAP.values():
                continue
            word_counter[w] += 1
            sessions_with_term[w].add(idx)

        sev = _score_severity(cbt)
        # attribute severity to all matched terms in this session
        for tset in (theme_counter, distort_counter, word_counter):
            # not efficient to walk counters; attribute later based on sessions
            pass
        # We'll compute severity later via sessions_with_term

        # store per-session severity for reuse
        row["_severity"] = sev

    # 2) Combine into one ranking list
    items: List[Dict[str, Any]] = []

    def push(term: str, ttype: str, count: int):
        if count <= 0: return
        # sticky = coverage across sessions
        covered = len(sessions_with_term.get(term, set()))
        sticky = covered / total_sessions

        # aggregate severity for this term
        sev_sum, sev_n = 0.0, 0
        for si in sessions_with_term.get(term, set()):
            ssev = float(data[si].get("_severity", 0.0))
            sev_sum += ssev; sev_n += 1
        severity = (sev_sum / sev_n) if sev_n else 0.0

        # reframe candidates
        rkey = term if term in REFRAME_BANK else (ttype if ttype in REFRAME_BANK else None)
        reframes = list(REFRAME_BANK.get(rkey, []))[:3] if rkey else []

        items.append({
            "term": term,
            "type": ttype,
            "count": int(count),
            "sticky": round(sticky, 3),
            "severity": round(severity, 1),
            "reframes": reframes,  # more added below
        })

    for t, c in theme_counter.items():
        push(t, "theme", c)
    for d, c in distort_counter.items():
        push(d, "distortion", c)
    # a smaller slice of generic words (noise-controlled)
    for w, c in word_counter.most_common(50):
        push(w, "word", c)

    if not items:
        return []

    # 3) Normalize weights (0..100) by max count and add evidence & belief tags
    max_count = max(x["count"] for x in items) or 1
    # Build term -> evidence + beliefs
    term_evidence: Dict[str, List[str]] = defaultdict(list)
    term_beliefs: Dict[str, List[str]] = defaultdict(list)

    for idx, row in enumerate(data):
        text = row.get("transcript") or ""
        cbt  = row.get("cbt") or {}
        low  = LOWER(text)

        # beliefs present in this session
        beliefs_here = _belief_hits(text)

        for it in items:
            term = it["term"]
            # evidence: sentence hits OR CBT evidence fields containing term
            ev = _evidence_for_term(text, term, max_items=2)
            if not ev:
                # look into CBT evidence fields
                for fld in ("evidence_for", "evidence_against", "gratitude"):
                    arr = cbt.get(fld) or []
                    if isinstance(arr, list):
                        for s in arr:
                            if term.replace("_"," ") in LOWER(str(s)):
                                ev.append(str(s))
                                if len(ev) >= 2: break
                    if len(ev) >= 2: break
            term_evidence[term].extend(ev)

            # beliefs that co-occur—tag as limiting patterns
            if beliefs_here:
                term_beliefs[term].extend(beliefs_here)

    # finalize items
    for i, it in enumerate(items, start=1):
        it["weight"] = round(100.0 * (it["count"] / max_count), 0)
        # cap lists
        it["evidence"] = term_evidence.get(it["term"], [])[:5]
        # expand reframes with generic CBT cues when limiting beliefs are present
        beliefs = list(dict.fromkeys(term_beliefs.get(it["term"], [])))[:3]
        it["beliefs"] = beliefs
        if beliefs:
            it["reframes"] = (it.get("reframes") or []) + [
                "Name the belief → ask: ‘What evidence supports vs. challenges it?’",
                "Try a 10-minute action that would slightly disconfirm the belief."
            ]
        # rank placeholder; final sort below
        it["rank"] = 0

    # 4) Sort by a composite: (sticky, severity, count)
    items.sort(key=lambda x: (x["sticky"], x["severity"], x["count"]), reverse=True)
    for idx, it in enumerate(items, start=1):
        it["rank"] = idx

    # 5) Return top-k
    return items[:max(1, int(k))]
