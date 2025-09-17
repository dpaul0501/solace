from __future__ import annotations
import json
import re
from pathlib import Path
from jsonschema import validate, ValidationError
from openai import OpenAI

# ---- schema ----
CBT_SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas" / "cbt_record.json").read_text()
)

def build_cbt_prompt(journal_text: str) -> str:
    # concise, JSON-only instruction
    return (
        "You are a CBT coach.\n"
        "Respond with ONLY ONE JSON object that matches this schema (no extra text, no code fences):\n"
        + json.dumps(CBT_SCHEMA)
        + "\n\nJOURNAL:\n" + journal_text + "\n\nJSON:"
    )

def _extract_json(text: str) -> str:
    # tolerate ```json ... ``` wrappers
    t = (text or "").strip().strip("`")
    if t.lower().startswith("json"):
        t = t[4:].strip()
    m = re.search(r"\{.*\}", t, re.S)
    return m.group(0) if m else t

def call_local_chat_json(prompt: str, model: str, base_url_v1: str) -> dict:
    """
    Use Ollama's /v1 Chat Completions via OpenAI SDK (local, no cloud).
    Try strict JSON; fallback to parse raw text if not supported.
    """
    client = OpenAI(base_url=base_url_v1.rstrip("/"), api_key="ollama")

    # Try strict JSON mode (supported on recent Ollama builds)
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a CBT coach. Output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=1024,
            response_format={"type": "json_object"},
        )
        txt = resp.choices[0].message.content or ""
        return json.loads(_extract_json(txt))
    except Exception:
        # Fallback: plain text and parse { ... }
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a CBT coach. Output strict JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=1024,
        )
        txt = (resp.choices[0].message.content or "").strip()
        return json.loads(_extract_json(txt))

def rule_based_cbt(text: str) -> dict:
    low = (text or "").lower()
    safety = "self-harm" if any(k in low for k in ["suicid", "kill myself", "no reason to live"]) else "none"
    sents = [s.strip() for s in (text or "").split(".") if s.strip()]
    return {
        "situation": (text or "").strip()[:280],
        "automatic_thoughts": sents[:3] or ["It feels difficult right now."],
        "emotions": [{"name": "anxiety", "intensity": 85 if safety != "none" else 65}],
        "distortions": ["catastrophizing"] if any(x in low for x in ["always", "never", "fail", "ruined"]) else ["all-or-nothing"],
        "evidence_for": ["It feels tough."],
        "evidence_against": ["I have handled similar situations before.", "Support is available."],
        "reframe": "This is difficult but temporary; one small step can help.",
        "action": "Do a 5-minute step, then 2-minute breathing.",
        "gratitude": ["Someone who helped", "A small win", "Something pleasant today"],
        "safety_flag": safety
    }

def validate_or_fix(obj: dict) -> dict:
    try:
        validate(instance=obj, schema=CBT_SCHEMA)
        return obj
    except ValidationError:
        # Salvage with a safe default
        return rule_based_cbt(obj.get("situation", ""))

def generate_cbt(journal_text: str,
                 model: str = "gpt-oss:20b",
                 base_url: str = "http://127.0.0.1:11434/v1") -> dict:
    prompt = build_cbt_prompt(journal_text)
    try:
        out = call_local_chat_json(prompt, model=model, base_url_v1=base_url)
        return validate_or_fix(out)
    except Exception as e:
        print("[LLM] Falling back to rule-based due to:", repr(e), flush=True)
        return validate_or_fix(rule_based_cbt(journal_text))


def coach_plan_from_text(journal_text: str, model: str, base_url: str) -> dict:
    """
    Produce a tiny plan: beliefs (2–3), actions (2–3), one micro (<=5 min).
    """
    client = OpenAI(base_url=base_url.rstrip("/"), api_key="ollama")
    prompt = (
      "From the journal below, extract 2-3 unhelpful beliefs and reframe each.\n"
      "Then propose 2-3 concrete actions for the next 24h (one must be <=5 min).\n"
      "Return JSON with keys: beliefs:[{old,new}], actions:[string], micro:string.\n\n"
      f"JOURNAL:\n{journal_text}\n\nJSON only."
    )
    r = client.chat.completions.create(
        model=model,
        messages=[{"role":"system","content":"You are a concise CBT/NLP coach returning strict JSON."},
                  {"role":"user","content":prompt}],
        response_format={"type":"json_object"},
        temperature=0.3,
        max_tokens=600
    )
    import json, re
    txt = (r.choices[0].message.content or "").strip("`")
    m = re.search(r"\{.*\}", txt, re.S)
    return json.loads(m.group(0)) if m else {"beliefs":[],"actions":[],"micro":""}