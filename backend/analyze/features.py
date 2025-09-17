from __future__ import annotations
import re, json
from pathlib import Path

LEX = json.loads((Path(__file__).resolve().parents[1] / "packs" / "lexicons.json").read_text())
POS, NEG, COP, FUT = map(set, (LEX["positive"], LEX["negative"], LEX["coping"], LEX["future"]))

def token_stats(text: str):
    words = re.findall(r"[a-z']+", text.lower())
    total = max(len(words), 1)
    pos = sum(w in POS for w in words) / total
    neg = sum(w in NEG for w in words) / total
    coping = sum(w in COP for w in words) / total
    future = sum(w in FUT for w in words) / total
    bigrams = list(zip(words, words[1:]))
    uniq = len(set(bigrams)) or 1
    rumination = (len(bigrams) - uniq) / len(bigrams) if bigrams else 0
    return pos, neg, coping, future, rumination

def gratitude_depth(items):
    specs = sum(len(i.split()) >= 4 for i in items) / 3 * 2.0   # 0..2
    other = sum(any(k in i.lower() for k in ["you","she","he","they","team","friend","colleague"]) for i in items) / 3 * 2.0  # 0..2
    novelty = 1.0  # assume new for PoC
    return min(5.0, specs + other + novelty)
