from __future__ import annotations
from __future__ import annotations
from typing import Dict, Any
import os
from openai import OpenAI
import os, re
from typing import Dict, Any, List
from openai import OpenAI
import backend.core.firstaid as firstaid_mod

MODEL_URL  = os.environ.get("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
MODEL_NAME = os.environ.get("MODEL_NAME", "gpt-oss:20b")

_CRISIS = [
    "suicide", "kill myself", "end my life", "no reason to live",
    "self harm", "self-harm", "hurt myself", "i want to die"
]

EMO_MAP = {
    "sad":       [r"\bsad\b", r"\bdown\b", r"\blonely\b", r"\bhopeless\b", r"\bblue\b"],
    "anxious":   [r"\banxious\b", r"\banxiety\b", r"\bnervous\b", r"\bworried\b", r"\bpanic\b", r"\boverwhelm"],
    "overwhelmed":[r"\boverwhelm", r"\btoo much\b", r"\bburn(out|ed)\b"],
    "angry":     [r"\bangry\b", r"\bmad\b", r"\birritat", r"\bfrustrat"],
    "tired":     [r"\btired\b", r"\bexhaust", r"\bfatig", r"\bcan\'?t sleep\b", r"\binsomnia\b"],
    "guilty":    [r"\bguilt", r"\bashamed?\b", r"\bshame\b"],
    "stressed":  [r"\bstress", r"\bpressure\b", r"\bdeadline\b"],
}

def _crisis_flag(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in _CRISIS)

def _detect_emotion(text: str) -> str:
    low = (text or "").lower()
    # typo soft-fix: "i am said" → "i am sad"
    low = re.sub(r"\bi am said\b", "i am sad", low)
    for label, pats in EMO_MAP.items():
        for p in pats:
            if re.search(p, low):
                return label
    return "mixed"

def _fallback_reply(text: str) -> Dict[str, Any]:
    emo = _detect_emotion(text)
    stems = {
        "sad":       ("That sounds really heavy, and I’m sorry you’re carrying it.",
                      "What felt most painful about it, and was there anything small that helped even a little?"),
        "anxious":   ("It makes sense your body/brain feels on alert.",
                      "What’s one tiny step that would make the next hour 5% easier?"),
        "overwhelmed":("There’s a lot on your plate.",
                      "If you picked just one small piece to do for five minutes, what would it be?"),
        "angry":     ("It’s valid to feel upset when things feel unfair or stuck.",
                      "What’s one constructive way to move or release some of that energy?"),
        "tired":     ("You’ve been pushing hard; no wonder you feel drained.",
                      "What’s one brief reset you can give yourself in the next 30 minutes?"),
        "guilty":    ("It’s tough sitting with guilt/shame.",
                      "If a friend were in your shoes, what would you say to them?"),
        "stressed":  ("That pressure sounds intense.",
                      "What’s the smallest doable next step, and when might you try it?"),
        "mixed":     ("Thanks for trusting me with this.",
                      "What felt most challenging, and what helped even a little?")
    }
    a, b = stems.get(emo, stems["mixed"])
    reply = f"I hear you. {a}\n{b}"
    quick = [
        "It felt hard because…",
        "One tiny step I can try is…",
        "What helped even a little was…"
    ]
    # small tailoring
    if emo in ("anxious","overwhelmed","stressed"): quick[1] = "Break it into 5 minutes of…"
    if emo == "tired": quick[1] = "A reset I can try is…"
    return {"reply": reply, "quick_replies": quick, "crisis": _crisis_flag(text)}

from backend.core.prompts import guided_prompt

def empathetic_reply(text: str) -> Dict[str, Any]:
    crisis = _crisis_flag(text)
    fb = _fallback_reply(text)  # {reply, quick_replies, crisis}
    try:
        client = OpenAI(base_url=MODEL_URL.rstrip("/"), api_key="ollama")
        fewshot = [
            {"role":"system","content":"Be brief (2–4 sentences), caring, non-clinical. Reflect feelings, normalize, invite one tiny next step. No diagnosis."},
            {"role":"user","content":"I’ve been anxious all week and keep doomscrolling at night."},
            {"role":"assistant","content":"Thanks for sharing—that loop can feel gripping. It makes sense your body’s on alert. If you’re up for it, what’s one tiny step that could make the next hour 5% easier—maybe a 10-minute wind-down away from the phone?"},
        ]
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=fewshot + [{"role":"user","content": text}],
            temperature=0.4, max_tokens=180
        )
        reply = (resp.choices[0].message.content or "").strip()
        if not reply or len(reply) < 12:
            reply = fb["reply"]
    except Exception:
        reply = fb["reply"]

    # guided follow-up (history-aware)
    gp = guided_prompt(DB, text) if 'DB' in globals() else {"prompt": ""}  # DB injected in app context
    return {
        "reply": reply,
        "quick_replies": fb["quick_replies"],
        "crisis": crisis,
        "prompt": gp.get("prompt","")
    }

# backend/core/firstaid.py


MODEL_URL  = os.environ.get("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
MODEL_NAME = os.environ.get("MODEL_NAME", "gpt-oss:20b")

def _fallback_reply(text: str) -> Dict[str, Any]:
    t = (text or "").strip().lower()
    crisis = any(k in t for k in ["suicid", "kill myself", "no reason to live"])
    reply = (
        "Thanks for sharing that. I hear how this has been weighing on you. "
        "It’s okay to feel what you feel—let’s look for one tiny step that could make the next hour 5% easier."
    )
    quick = ["Write one small task", "Step outside for 2 minutes", "A slow breath x 4"]
    return {"reply": reply, "quick_replies": quick, "crisis": crisis}

def empathetic_reply(text: str) -> Dict[str, Any]:
    fb = _fallback_reply(text)
    try:
        client = OpenAI(base_url=MODEL_URL.rstrip("/"), api_key="ollama")
        prompt = (
            "You are a brief, non-clinical first-aid listener. "
            "In 2–4 sentences: reflect feelings, normalize, and invite one tiny next step. "
            "No diagnosis or labels. Keep it gentle and practical.\n\n"
            f"User:\n{text}\n\nAssistant:"
        )
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[{"role":"user","content":prompt}],
            temperature=0.4,
            max_tokens=160,
        )
        msg = (resp.choices[0].message.content or "").strip()
        if not msg or len(msg) < 12:
            return fb
        fb["reply"] = msg
        return fb
    except Exception:
        return fb
