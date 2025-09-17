from __future__ import annotations
import json, re, uuid, os
from typing import List, Dict, Any
from openai import OpenAI

MODEL_URL  = os.environ.get("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
MODEL_NAME = os.environ.get("MODEL_NAME", "gpt-oss:20b")

PLAN_SCHEMA = {
  "type":"object",
  "properties":{
    "beliefs":{"type":"array","items":{"type":"object","properties":{
      "text":{"type":"string"},
      "pattern":{"type":"string"}
    },"required":["text"]}},
    "reframes":{"type":"array","items":{"type":"string"}},
    "actions":{"type":"array","items":{"type":"object","properties":{
      "id":{"type":"string"},
      "text":{"type":"string"},
      "kind":{"type":"string","enum":["micro","standard"]},
      "minutes":{"type":"integer"},
      "why":{"type":"string"}
    },"required":["id","text","kind","minutes"]}},
    "nudge":{"type":"string"}
  },
  "required":["beliefs","reframes","actions","nudge"]
}

_JSON_FENCE = re.compile(r"\{.*\}\s*$", re.S)

def _extract_json(s: str) -> str:
    s = (s or "").strip().strip("`")
    if s.lower().startswith("json"): s = s[4:].strip()
    m = _JSON_FENCE.search(s)
    return m.group(0) if m else s

def _beliefs_from_text(text: str) -> List[Dict[str,str]]:
    low = (text or "").lower()
    out: List[Dict[str,str]] = []
    if re.search(r"\balways\b|\bnever\b", low):
        out.append({"text":"I always/never → overgeneralizing","pattern":"always/never"})
    if "should" in low:
        out.append({"text":"I should be perfect","pattern":"should"})
    if re.search(r"\bi am\b|\bi'm\b", low):
        out.append({"text":"I am not good enough","pattern":"identity"})
    if not out and low.strip():
        out.append({"text":"I might fail → catastrophizing","pattern":"catastrophizing"})
    return out[:3]

def fallback_plan(text: str, topics: List[str]) -> Dict[str, Any]:
    beliefs = _beliefs_from_text(text)
    if topics:
        beliefs.append({"text": f"This thing about {topics[0]} feels defining","pattern":"topic_anchor"})
        beliefs = beliefs[:3]
    reframes = [
        "One result doesn’t define me; progress comes from small steps.",
        "Past evidence shows I can handle challenges with support.",
        "Perfection isn’t required; done > perfect."
    ][:3]
    actions = [
        {"id": str(uuid.uuid4()), "text":"2-minute box breathing (4-4-4-4)", "kind":"micro", "minutes":2, "why":"physiological downshift"},
        {"id": str(uuid.uuid4()), "text":"Break task into 3 bullets; start first", "kind":"standard", "minutes":10, "why":"behavioral activation"},
        {"id": str(uuid.uuid4()), "text":"Send a 1-line check-in to a supportive person", "kind":"standard", "minutes":3, "why":"social support"}
    ]
    return {
      "beliefs": beliefs or [{"text":"This is difficult but temporary","pattern":"balanced"}],
      "reframes": reframes,
      "actions": actions,
      "nudge":"Pick the micro action in the next hour and mark it done."
    }

def generate_reframe_plan(journal_text: str, sticky_topics: List[str] | None = None,
                          model: str = MODEL_NAME, base_url: str = MODEL_URL) -> Dict[str, Any]:
    sticky_topics = sticky_topics or []
    text = (journal_text or "").strip()
    try:
        client = OpenAI(base_url=base_url.rstrip("/"), api_key="ollama")
        prompt = (
          "You are a brief CBT/NLP coach. Produce STRICT JSON matching this schema:\n"
          + json.dumps(PLAN_SCHEMA)
          + "\nGuidelines:\n"
            "- Extract 1–3 limiting beliefs from the text.\n"
            "- Give 2–3 short reframes.\n"
            "- Propose exactly 2–3 actions: include one 'micro' (≤5 min) and one 'standard' (10–20 min).\n"
            "- Each action must have a UUID 'id' and a short 'why'.\n"
            "- Supportive, practical, non-clinical. No extra commentary.\n\n"
          f"TEXT:\n{text}\n\nSTICKY_TOPICS: {sticky_topics}\n\nJSON:"
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role":"system","content":"Return only JSON."},
                      {"role":"user","content": prompt}],
            temperature=0.3,
            max_tokens=800,
            response_format={"type":"json_object"},
        )
        obj = json.loads(_extract_json(resp.choices[0].message.content or "{}")) or {}
        if not isinstance(obj, dict): raise ValueError("not dict")
        if not obj.get("actions") or not obj.get("beliefs") or not obj.get("reframes"):
            raise ValueError("missing fields")
        return obj
    except Exception:
        return fallback_plan(text, sticky_topics)
