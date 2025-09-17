from __future__ import annotations
import os
import uuid
import datetime
import tempfile
import logging
import sys
from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from openai import OpenAI
from backend.store.db import connect, insert_session, latest_sessions, get_session
from backend.store.activity import log_activity
from backend.core.llm import generate_cbt
from backend.core.firstaid import empathetic_reply
from backend.analyze.features import token_stats, gratitude_depth
from backend.analyze.scores import compute_scores

from backend.core.llm import generate_cbt
from backend.audio.stt import transcribe_bytes
from backend.analyze.features import token_stats, gratitude_depth
from backend.analyze.scores import compute_scores
from backend.store.db import connect, insert_session, latest_sessions, get_session
from backend.store.pdf import export_pdf
from backend.store.activity import log_activity
from backend.journal.prompts import derive_prompts
from backend.store.activity import log_activity
from backend.store.db import connect, insert_session, latest_sessions, get_session
import json, datetime
from fastapi.responses import JSONResponse
from backend.journal.prompts import derive_prompts, GENERIC

from backend.store.db import connect, insert_session, latest_sessions, get_session, insert_intervention
from backend.store.activity import log_activity
from fastapi.responses import JSONResponse
import datetime, uuid

import uuid, datetime
from fastapi.responses import JSONResponse
from backend.tests.instruments import get_quick5, score_quick5, WHO5_QUESTIONS, PHQ9_QUESTIONS, GAD7_QUESTIONS, score_who5, score_phq9, score_gad7
from backend.store.db import insert_test_answers, insert_test_result
from backend.wellbeing.compute import compute_daily_and_upsert
from backend.store.activity import log_activity

import json
from starlette.responses import Response

import datetime, json
from starlette.responses import Response
from backend.store.db import (
    connect, insert_session, latest_sessions, get_session,
    insert_test_answers, insert_test_result, upsert_wellbeing_daily,
    get_latest_session_wellbeing_for_date, get_tests_for_date
)
from backend.analyze.tests import score_quick5, score_who5, score_phq9, score_gad7
from backend.store.activity import log_activity

from backend.core.coach import generate_reframe_plan
from backend.store.db import insert_coach_plan, mark_coach_action, list_open_coach_actions, get_latest_session_text

import uuid, datetime, json
from backend.core.coach import generate_reframe_plan
from backend.store.db import insert_coach_plan, list_open_coach_actions, get_latest_session_text

from backend.store.activity import log_activity
from starlette.responses import Response

from backend.core.coach import generate_reframe_plan, fallback_plan

import uuid, datetime, json
from backend.analyze.features import gratitude_depth
from backend.store.db import insert_gratitude, get_dashboard_kpis, get_dashboard_series
from backend.store.activity import log_activity
from starlette.responses import Response
from backend.core.firstaid import empathetic_reply
from backend.store.activity import log_activity

from backend.core.firstaid import empathetic_reply
from backend.store.activity import log_activity
from backend.core.llm import generate_cbt
from backend.analyze.features import token_stats, gratitude_depth
from backend.analyze.scores import compute_scores
import uuid, datetime
#from backend.analyze.retrospect import mine_topics


def safe_json(data, status_code: int = 200):
    # Always serialize even if NaN shows up somewhere.
    return Response(
        content=json.dumps(data, ensure_ascii=False, allow_nan=True),
        media_type="application/json",
        status_code=status_code,
    )

# ---------- logging (prints immediately) ----------
logging.basicConfig(
    level=logging.DEBUG,  # change to INFO to reduce noise
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("solace")

# ---------- model config (lock to local Ollama v1) ----------
MODEL_NAME = os.environ.get("MODEL_NAME", "gpt-oss:20b")
MODEL_URL  = os.environ.get("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")  # MUST include /v1
log.info("LLM model=%s base_url=%s", MODEL_NAME, MODEL_URL)

# ---------- app & storage ----------
app = FastAPI(debug=True)
app.mount("/static", StaticFiles(directory="backend/static"), name="static")
templates = Jinja2Templates(directory="backend/templates")
DB = connect("solace.db")

# ---------- pages ----------
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/dashboard", response_class=HTMLResponse)
def dash(request: Request):
    return templates.TemplateResponse("dashboard.html", {"request": request})

@app.get("/interventions", response_class=HTMLResponse)
def interventions(request: Request):
    return templates.TemplateResponse("interventions.html", {"request": request})

# ---------- APIs ----------
from pathlib import Path
import uuid, os

UPLOAD_DIR = Path("backend/static/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

@app.post("/api/transcribe")
async def api_transcribe(file: UploadFile = File(...)):
    # persist audio
    try:
        ext = os.path.splitext(file.filename or "")[1] or ".webm"
        key = f"{uuid.uuid4().hex}{ext}"
        fpath = UPLOAD_DIR / key
        data = await file.read()
        fpath.write_bytes(data)

        # transcribe
        text = transcribe_bytes(data, suffix=ext)

        # return transcript and a URL you can <audio src=...>
        return {"text": text, "audio_url": f"/static/uploads/{key}"}
    except Exception as e:
        log.exception("STT failed")
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/api/analyze_json")
async def api_analyze_soft(payload: dict):
    """
    Back-compat shim. Redirects to /api/journal/quick logic and returns only
    empathetic response + id. Keeps older clients working without exposing JSON.
    """
    # reuse the synchronous logic:
    text    = (payload.get("text") or "").strip()
    valence = int(payload.get("valence", 0))
    energy  = int(payload.get("energy", 0))
    audio   = payload.get("audio_url") or ""
    if not text:
        return JSONResponse({"error":"empty text"}, status_code=400)

    # call the same underlying function as /api/journal/quick
    res = api_journal_quick({"text": text, "valence": valence, "energy": energy, "audio_url": audio})
    # FastAPI returns a Response or dict; normalize
    if isinstance(res, JSONResponse):
        return res
    return res  # dict with {id, ts, reply, quick_replies, crisis}

@app.get("/api/sessions")
def api_sessions():
    rows = latest_sessions(DB, 120)
    return [{"ts": r[0], "wellbeing": r[1], "risk": r[2], "gratitude_cup": r[3]} for r in rows]

@app.get("/api/export_pdf/{sid}")
def api_pdf(sid: str):
    record = get_session(DB, sid)
    if not record:
        return JSONResponse({"error": "not found"}, status_code=404)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        export_pdf(tmp.name, record)
        path = tmp.name
    return FileResponse(path, media_type="application/pdf", filename=f"solace_{sid[:8]}.pdf")

# quick connectivity probe against the same base_url/model the app uses
@app.get("/api/llm_health")
def llm_health():
    try:
        c = OpenAI(base_url=MODEL_URL.rstrip("/"), api_key="ollama")
        models = c.models.list()
        names = [getattr(m, "id", None) or getattr(m, "name", None) for m in getattr(models, "data", [])]
        r = c.chat.completions.create(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": "Return JSON: {\"ok\": true}"}],
            response_format={"type": "json_object"},
            max_tokens=16,
            temperature=0
        )
        return {"ok": True, "models": names, "sample": r.choices[0].message.content}
    except Exception as e:
        log.exception("LLM health failed")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

from backend.analyze.question_sampler import daily_sample
from backend.analyze.journal_prompter import daily_journal_prompts
import uuid, json

@app.get("/api/checkin/questions")
def api_checkin_questions(n: int = 6):
    return daily_sample(n_total=n, per_domain_min=1)

@app.post("/api/checkin/answers")
def api_checkin_answers(payload: dict):
    """
    Body: {
      "answers": [{"qid":"STRESS_1","ans":0..4}, ...],
      "local_date": "YYYY-MM-DD" (optional)
    }
    """
    try:
        answers = payload.get("answers") or []
        if not isinstance(answers, list) or not answers:
            return safe_json({"error": "answers[] required"}, 400)

        # Coerce/clean inputs early
        cleaned = []
        for a in answers:
            qid = (a or {}).get("qid")
            try:
                val = int((a or {}).get("ans", 0))
            except Exception:
                val = 0
            cleaned.append({"qid": str(qid), "ans": max(0, min(val, 4))})

        local_date = payload.get("local_date") or datetime.date.today().isoformat()

        # Score domains (0..100)
        domains = score_quick5(cleaned)  # may contain None values (valid)
        # Normalize/round for response stability
        dom_out = {}
        for k, v in domains.items():
            dom_out[k] = None if v is None else round(float(v), 1)

        vals = [v for v in dom_out.values() if v is not None]
        total = round(sum(vals)/len(vals), 1) if vals else None

        tid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat() + "Z"

        insert_test_answers(DB, {
            "id": tid, "ts": ts, "local_date": local_date,
            "instrument": "quick5",
            "answers": cleaned,
            "domain_scores": dom_out,
            "total": total
        })

        # Activity log (best-effort, never crash request)
        try:
            log_activity(
                DB, "test", tid,
                label=f"Quick-5 {int(total) if total is not None else '-'}",
                meta={"domains": dom_out, "total": total},
                local_date=local_date
            )
        except Exception:
            pass

        # Recompute daily aggregate (best-effort)
        daily = None
        try:
            daily = compute_daily_and_upsert(DB, local_date)
            # Round for display
            if isinstance(daily, dict) and "score" in daily:
                daily["score"] = round(float(daily["score"]), 1)
        except Exception as e:
            daily = {"error": str(e)}

        return safe_json({"id": tid, "domains": dom_out, "total": total, "daily": daily})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)


@app.get("/api/journal/prompts")
def api_journal_prompts(n: int = 6, days: int = 7):
    """
    Returns up to n prompts. If history lookup fails for any reason,
    falls back to generic prompts so the UI never breaks.
    """
    try:
        n = max(1, min(int(n), 12))
        days = max(1, min(int(days), 30))

        try:
            prompts = derive_prompts(DB, days=days, n=n)
            if not prompts:
                # no history yet → return generic set
                prompts = [{"id": str(i), "text": t, "source": "generic"} for i, t in enumerate(GENERIC[:n])]
        except Exception as inner:
            # DB or parsing issue → graceful fallback
            prompts = [{"id": str(i), "text": t, "source": "generic", "note": "fallback"} for i, t in enumerate(GENERIC[:n])]

        return prompts  # FastAPI JSON-encodes lists/dicts automatically
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

from backend.analyze.wellbeing import compute_daily_wellbeing

@app.post("/api/wellbeing/compute")
def api_wellbeing_compute():
    return compute_daily_wellbeing()


@app.post("/api/goals")
def api_goals_create(payload: dict):
    gid = str(uuid.uuid4()); ts = datetime.datetime.utcnow().isoformat()+"Z"
    text = (payload.get("text") or "").strip()
    due  = (payload.get("due") or "")[:10] or None
    if not text: return JSONResponse({"error":"empty"}, status_code=400)
    DB.execute("INSERT INTO goals(id,ts,text,due,status) VALUES (?,?,?,?,?)", (gid, ts, text, due, "open")); DB.commit()
    return {"id": gid, "ts": ts, "text": text, "due": due, "status":"open"}

@app.get("/api/goals")
def api_goals_list():
    rows = DB.execute("SELECT id,ts,text,due,status FROM goals ORDER BY ts DESC").fetchall()
    return [{"id":r[0],"ts":r[1],"text":r[2],"due":r[3],"status":r[4]} for r in rows]

@app.post("/api/goals/{gid}/complete")
def api_goals_complete(gid: str):
    DB.execute("UPDATE goals SET status='done' WHERE id=?", (gid,)); DB.commit()
    return {"ok": True}


from backend.core.llm import coach_plan_from_text

# @app.post("/api/coach/plan")
# def api_coach_plan(payload: dict):
#     """
#     Body (optional):
#       { "text": "...", "use_days": 7, "topics_k": 6, "local_date": "YYYY-MM-DD" }
#     If text omitted, uses latest session in the last N days.
#     Always returns/saves a non-empty plan (LLM → fallback).
#     """
#     try:
#         use_days   = int(payload.get("use_days", 7))
#         topics_k   = int(payload.get("topics_k", 6))
#         local_date = payload.get("local_date") or datetime.date.today().isoformat()
#         ts = datetime.datetime.utcnow().isoformat() + "Z"
#         pid = str(uuid.uuid4())

#         text = (payload.get("text") or "").strip()
#         ref_session_id = None
#         if not text:
#             ref_session_id, text = get_latest_session_text(DB, days=use_days)
#         if not (text and text.strip()):
#             # final safety: stub text to ensure a plan
#             text = "I'm worried I might fail and feel pressure to be perfect."

#         # derive sticky topics in last N days
#         end = datetime.date.today()
#         start = end - datetime.timedelta(days=use_days-1)
#         cur = DB.execute(
#             "SELECT ts, transcript, cbt_json FROM sessions WHERE substr(ts,1,10) BETWEEN ? AND ? ORDER BY ts ASC",
#             (start.isoformat(), end.isoformat())
#         )
#         rows = [{"ts": r["ts"], "transcript": r["transcript"], "cbt_json": r["cbt_json"]} for r in cur.fetchall()]
#         topics_summary = mine_topics(rows, k=topics_k) if rows else {"topics":[],"total_sessions":0}
#         n = max(1, topics_summary.get("total_sessions", 1))
#         sticky = []
#         for t in topics_summary.get("topics", []):
#             if t.get("sessions",0) >= 3 or (t.get("sessions",0)/n) >= 0.4:
#                 sticky.append(t.get("term"))
#         sticky = sticky[:3]

#         # LLM → fallback
#         plan = generate_reframe_plan(text, sticky_topics=sticky, model=MODEL_NAME, base_url=MODEL_URL)
#         # final safety: never let it be empty
#         if not plan or not plan.get("actions") or not plan.get("beliefs") or not plan.get("reframes"):
#             plan = fallback_plan(text, sticky)

#         # ensure action ids
#         actions = plan.get("actions") or []
#         for a in actions:
#             if not a.get("id"):
#                 a["id"] = str(uuid.uuid4())

#         # persist
#         insert_coach_plan(DB, {
#             "id": pid, "ts": ts, "local_date": local_date,
#             "source": ("manual" if payload.get("text") else "auto"),
#             "ref_session_id": ref_session_id,
#             "plan": plan, "actions": actions
#         })

#         # activity (best-effort)
#         try:
#             log_activity(DB, "coach_plan", pid, label="Reframe plan created",
#                          meta={"sticky": sticky, "actions": [a.get("text") for a in actions]},
#                          local_date=local_date)
#         except Exception:
#             pass

#         return safe_json({"id": pid, "ref_session_id": ref_session_id, "sticky": sticky, "plan": plan})
#     except Exception as e:
#         return safe_json({"error": str(e)}, 500)


@app.post("/api/coach/check")
def api_coach_check(payload: dict):
    # mark completed by id or set of ids
    ids = payload.get("ids") or []
    for cid in ids:
        DB.execute("UPDATE coach_actions SET completed=1 WHERE id=?", (cid,))
    DB.commit()
    return {"ok": True}

@app.post("/api/mood")
def api_mood(payload: dict):
    """
    Body:
    {
      "mood": 1..10,
      "energy": 1..10 (optional),
      "note": "string" (optional),
      "local_date": "YYYY-MM-DD" (optional; defaults to today on server)
    }
    Returns: {"id": "<mood_id>", "activity_id": "<activity_id>"}
    """
    try:
        mood = int(payload.get("mood") or 0)
        if mood < 1 or mood > 10:
            return JSONResponse({"error": "mood must be 1..10"}, status_code=400)
        energy = payload.get("energy")
        energy = int(energy) if energy not in (None, "") else None
        note = (payload.get("note") or "").strip()
        d = (payload.get("local_date") or datetime.date.today().isoformat())

        mid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        DB.execute(
            "INSERT INTO mood_checks(id, ts, local_date, mood, energy, note) VALUES (?,?,?,?,?,?)",
            (mid, ts, d, mood, energy, note)
        )
        DB.commit()

        aid = log_activity(
            DB,
            kind="mood",
            ref_id=mid,
            label=f"Mood {mood}/10" + (f", energy {energy}/10" if energy is not None else ""),
            meta={"mood": mood, **({"energy": energy} if energy is not None else {}), **({"note": note} if note else {})},
            local_date=d
        )
        return {"id": mid, "activity_id": aid}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/api/health")
def api_health():
    try:
        DB.execute("SELECT 1")
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@app.get("/api/activity/today")
def api_activity_today():
    d = datetime.date.today().isoformat()
    rows = DB.execute(
        "SELECT ts, kind, ref_id, label, meta FROM activity_log WHERE local_date=? ORDER BY ts DESC",
        (d,)
    ).fetchall()
    out = []
    for ts, kind, ref_id, label, meta in rows:
        out.append({"ts": ts, "kind": kind, "ref_id": ref_id, "label": label, "meta": meta})
    return out


@app.get("/api/journal/prompts")
def api_journal_prompts(n: int = 6, days: int = 7):
    try:
        n = max(1, min(int(n), 12))
        days = max(1, min(int(days), 30))
        return derive_prompts(DB, days=days, n=n)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


from backend.journal.prompts import derive_prompts

@app.get("/api/journal/prompts")
def api_journal_prompts(n: int = 6, days: int = 7):
    try:
        n = max(1, min(int(n), 12))
        days = max(1, min(int(days), 30))
        prompts = derive_prompts(DB, days=days, n=n)
        # Return a plain list; FastAPI will JSON-encode it.
        return prompts
    except Exception as e:
        # Guaranteed JSON error so jq won’t choke
        return JSONResponse({"error": str(e)}, status_code=500)



@app.post("/api/analyze_json")
async def api_analyze(payload: dict):
    try:
        text = (payload.get("text") or "").strip()
        if not text:
            return JSONResponse({"error": "empty text"}, status_code=400)

        prompt_ids = payload.get("prompt_ids") or []
        if not isinstance(prompt_ids, list):
            prompt_ids = []
        prompt_ids_csv = ",".join([str(x) for x in prompt_ids])

        valence = int(payload.get("valence", 0))
        energy  = int(payload.get("energy", 0))

        # 1) LLM → CBT JSON (generate_cbt already has safe fallback)
        cbt = generate_cbt(
            text,
            model=os.environ.get("MODEL_NAME", "gpt-oss:20b"),
            base_url=os.environ.get("MODEL_BASE_URL", "http://127.0.0.1:11434/v1"),
        )

        # 2) features + scores
        pos_r, neg_r, cop_r, fut_r, rum = token_stats(text)
        gdepth = gratitude_depth(cbt.get("gratitude", []))
        risk, wellbeing = compute_scores(DB, pos_r, neg_r, cop_r, fut_r, rum, gdepth)

        # 3) store session
        sid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat()+"Z"
        sess = {
            "id": sid, "ts": ts,
            "mode": "text",
            "valence": valence,
            "energy": energy,
            "transcript": text,
            "needs": [], "topics": [],
            "gratitude": {"items": cbt.get("gratitude", []), "cup": gdepth},
            "cbt": cbt,
            "scores": {"risk": risk, "wellbeing": wellbeing},
            "prompt_ids_csv": prompt_ids_csv,
        }
        insert_session(DB, sess)

        # 4) log activity (best-effort)
        try:
            log_activity(
                DB, "journal", sid,
                label=f"Journal {sid[:6]}",
                meta={"risk": risk, "wellbeing": wellbeing, "prompts": prompt_ids}
            )
        except Exception:
            pass

        # 5) return payload for UI
        return {
            "id": sid, "ts": ts,
            "cbt": cbt,
            "scores": {"risk": risk, "wellbeing": wellbeing},
            "gratitude": {"cup": gdepth},
            "nudges": {
                "reframe": (cbt.get("distortions") or [])[:2],
                "intervention": "breathing" if risk > 60 else None,
                "measure": True if wellbeing < 45 else False
            }
        }
    except Exception as e:
        # SEE THE ERROR CLEARLY IN JSON
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/api/interventions/log")
def api_intervention_log(payload: dict):
    """
    Body:
    {
      "type": "breathing" | "walk" | "box_breath" | "body_scan" | "custom",
      "minutes": 1..120,
      "stress_before": 0..100 (optional),
      "stress_after":  0..100 (optional),
      "notes": "string" (optional),
      "local_date": "YYYY-MM-DD" (optional; defaults to today)
    }
    Returns: {"id": ..., "activity_id": ..., "delta": <before-after or null>}
    """
    try:
        itype = (payload.get("type") or "").strip().lower()
        if not itype:
            return JSONResponse({"error": "type is required"}, status_code=400)

        try:
            minutes = int(payload.get("minutes", 0))
        except Exception:
            return JSONResponse({"error": "minutes must be an integer"}, status_code=400)

        if minutes < 1 or minutes > 120:
            return JSONResponse({"error": "minutes must be 1..120"}, status_code=400)

        # optional stress scores
        sb = payload.get("stress_before")
        sa = payload.get("stress_after")
        if sb is not None:
            sb = int(sb)
            if sb < 0 or sb > 100:
                return JSONResponse({"error": "stress_before must be 0..100"}, status_code=400)
        if sa is not None:
            sa = int(sa)
            if sa < 0 or sa > 100:
                return JSONResponse({"error": "stress_after must be 0..100"}, status_code=400)

        notes = (payload.get("notes") or "").strip()
        local_date = payload.get("local_date") or datetime.date.today().isoformat()

        iid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        rec = {
            "id": iid,
            "ts": ts,
            "local_date": local_date,
            "type": itype,
            "minutes": minutes,
            "stress_before": sb,
            "stress_after": sa,
            "notes": notes
        }
        insert_intervention(DB, rec)

        # compute delta if we have both scores
        delta = None
        if sb is not None and sa is not None:
            delta = sb - sa

        # activity timeline (best-effort)
        meta = {"type": itype, "minutes": minutes}
        if sb is not None: meta["before"] = sb
        if sa is not None: meta["after"] = sa
        if delta is not None: meta["delta"] = delta
        try:
            aid = log_activity(
                DB, "intervention", iid,
                label=f"{itype} {minutes}m",
                meta=meta,
                local_date=local_date
            )
        except Exception:
            aid = None  # non-fatal

        # (optional) side-effect: recompute wellbeing if that endpoint/module exists
        try:
            # lazy import to avoid Phase 5 dependency; ignore if missing
            from backend.wellbeing.compute import compute_daily_and_upsert
            compute_daily_and_upsert(DB, local_date)
        except Exception:
            pass

        return {"id": iid, "activity_id": aid, "delta": delta}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.get("/api/checkin/questions")
def api_checkin_questions(n: int = 5):
    try:
        n = max(1, min(int(n), 10))
        return {"instrument": "quick5", "items": get_quick5(n)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/api/checkin/answers")
def api_checkin_answers(payload: dict):
    """
    Body: {
      "answers": [{"qid":"STRESS_1","ans":0..4}, ...],
      "local_date": "YYYY-MM-DD" (optional)
    }
    """
    try:
        answers = payload.get("answers") or []
        if not isinstance(answers, list) or not answers:
            return JSONResponse({"error": "answers[] required"}, status_code=400)
        local_date = payload.get("local_date") or datetime.date.today().isoformat()

        domains = score_quick5(answers)  # 0..100 per domain
        total_vals = [v for v in domains.values() if v is not None]
        total = (sum(total_vals)/len(total_vals)) if total_vals else None

        tid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        insert_test_answers(DB, {
            "id": tid, "ts": ts, "local_date": local_date,
            "instrument": "quick5",
            "answers": answers,
            "domain_scores": domains,
            "total": total
        })

        # log activity
        log_activity(DB, "test", tid, label=f"Quick-5 {int(total) if total is not None else '-'}", meta={"domains": domains}, local_date=local_date)

        # recompute daily
        res = compute_daily_and_upsert(DB, local_date)
        return {"id": tid, "domains": domains, "total": total, "daily": res}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@app.post("/api/tests/{instrument}")
def api_tests(instrument: str, payload: dict):
    """
    WHO-5 / PHQ-9 / GAD-7 scorer.
    Body:
      {"answers":[...], "local_date":"YYYY-MM-DD"}
    """
    try:
        inst = instrument.lower().strip()
        answers = payload.get("answers") or []
        local_date = payload.get("local_date") or datetime.date.today().isoformat()
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        tid = str(uuid.uuid4())

        # score
        if inst == "who5":
            scored = score_who5(answers)
        elif inst == "phq9":
            scored = score_phq9(answers)
        elif inst == "gad7":
            scored = score_gad7(answers)
        else:
            return safe_json({"error": f"unknown instrument '{instrument}'"}, 400)

        # persist
        insert_test_result(DB, {
            "id": tid, "ts": ts, "local_date": local_date,
            "instrument": inst,
            "raw": scored["raw"],
            "norm": float(scored["norm"]),
            "severity": scored.get("severity"),
            "details": scored.get("details") or {}
        })

        # activity log (best effort)
        try:
            label = f"{inst.upper()} norm={scored['norm']}"
            log_activity(DB, "test", tid, label=label,
                         meta={"instrument": inst, **scored},
                         local_date=local_date)
        except Exception:
            pass

        # daily aggregate (always define 'daily')
        daily = None
        try:
            daily = compute_daily_and_upsert(DB, local_date)
            if isinstance(daily, dict) and daily.get("score") is not None:
                daily["score"] = round(float(daily["score"]), 1)
        except Exception as e:
            daily = {"error": str(e)}

        return safe_json({"id": tid, "instrument": inst, "scored": scored, "daily": daily})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

@app.post("/api/tests/{instrument}")
def api_full_test(instrument: str, payload: dict):
    """
    instrument: who5 | phq9 | gad7
    Body: {
      "answers": [ints],
      "local_date": "YYYY-MM-DD" (optional)
    }
    """
    try:
        inst = instrument.lower().strip()
        ans = payload.get("answers") or []
        local_date = payload.get("local_date") or datetime.date.today().isoformat()

        if inst == "who5":
            if len(ans) != 5:
                return JSONResponse({"error": "WHO-5 requires 5 answers (0..5)"}, status_code=400)
            scored = score_who5(ans)  # {"raw","norm","severity"}
            label = f"WHO-5 {int(scored['norm'])}"

        elif inst == "phq9":
            if len(ans) != 9:
                return JSONResponse({"error": "PHQ-9 requires 9 answers (0..3)"}, status_code=400)
            scored = score_phq9(ans)  # {"raw","norm","severity","symptom_norm"}
            label = f"PHQ-9 {scored['severity']}"

        elif inst == "gad7":
            if len(ans) != 7:
                return JSONResponse({"error": "GAD-7 requires 7 answers (0..3)"}, status_code=400)
            scored = score_gad7(ans)  # {"raw","norm","severity","symptom_norm"}
            label = f"GAD-7 {scored['severity']}"

        else:
            return JSONResponse({"error": "unknown instrument"}, status_code=400)

        tid = str(uuid.uuid4())
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        insert_test_result(DB, {
            "id": tid, "ts": ts, "local_date": local_date,
            "instrument": inst,
            "raw": scored["raw"],
            "norm": scored["norm"],       # already in wellbeing space 0..100
            "severity": scored.get("severity"),
            "details": scored
        })

        # activity
        log_activity(DB, "test", tid, label=label, meta=scored, local_date=local_date)

        # recompute daily
        res = compute_daily_and_upsert(DB, local_date)

        # Return also questions for convenience (optional)
        qmap = {
            "who5": WHO5_QUESTIONS,
            "phq9": PHQ9_QUESTIONS,
            "gad7": GAD7_QUESTIONS
        }
        return safe_json({"id": tid, "instrument": inst, "scored": scored, "daily": daily, "questions": qmap.get(inst)})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
from backend.store.topics import top_topics


import datetime, json
from starlette.responses import Response

def safe_json(data, status_code: int = 200):
    return Response(json.dumps(data, ensure_ascii=False, allow_nan=True), media_type="application/json", status_code=status_code)

# @app.get("/api/dashboard/kpis")
# def api_dashboard_kpis():
#     """KPIs for the header: today’s score, 7d avg, streak of days with any activity."""
#     try:
#         # Today
#         today = datetime.date.today().isoformat()
#         cur = DB.execute("SELECT score FROM wellbeing_daily WHERE local_date=?",(today,))
#         row = cur.fetchone()
#         today_score = float(row["score"]) if row else None

#         # 7-day average
#         seven_ago = (datetime.date.today() - datetime.timedelta(days=6)).isoformat()
#         cur = DB.execute(
#             "SELECT score FROM wellbeing_daily WHERE local_date BETWEEN ? AND ? ORDER BY local_date ASC",
#             (seven_ago, today),
#         )
#         scores = [float(r["score"]) for r in cur.fetchall()]
#         avg7 = round(sum(scores)/len(scores), 1) if scores else None

#         # Streak = consecutive days with any activity (mood, session, test, interaction)
#         cur = DB.execute("""
#             WITH days(d) AS (
#               SELECT DISTINCT local_date FROM activity_log
#               UNION SELECT DISTINCT substr(ts,1,10) FROM sessions
#               UNION SELECT DISTINCT local_date FROM test_answers
#               UNION SELECT DISTINCT local_date FROM mood_checks
#               UNION SELECT DISTINCT local_date FROM interactions
#             )
#             SELECT d FROM days
#             WHERE d <= ?
#             ORDER BY d DESC
#         """, (today,))
#         days = [r["d"] for r in cur.fetchall()]
#         # count consecutive days from today backwards
#         streak = 0
#         cursor = datetime.date.today()
#         dayset = set(days)
#         while cursor.isoformat() in dayset:
#             streak += 1
#             cursor -= datetime.timedelta(days=1)

#         return safe_json({"today": today, "today_score": today_score, "avg7": avg7, "streak_days": streak})
#     except Exception as e:
#         return safe_json({"error": str(e)}, 500)

# @app.get("/api/dashboard/series")
# def api_dashboard_series(days: int = 30):
#     """Timeseries for charts: wellbeing_daily and Quick-5 domains."""
#     try:
#         start = (datetime.date.today() - datetime.timedelta(days=days-1)).isoformat()
#         end = datetime.date.today().isoformat()

#         # Wellbeing daily line
#         cur = DB.execute(
#             "SELECT local_date, score FROM wellbeing_daily WHERE local_date BETWEEN ? AND ? ORDER BY local_date ASC",
#             (start, end)
#         )
#         wb_dates, wb_scores = [], []
#         for r in cur.fetchall():
#             wb_dates.append(r["local_date"])
#             wb_scores.append(float(r["score"]))

#         # Quick-5 domain series (latest per day)
#         cur = DB.execute("""
#             SELECT local_date, domain_scores_json
#             FROM test_answers
#             WHERE instrument='quick5' AND local_date BETWEEN ? AND ?
#             ORDER BY ts ASC
#         """, (start, end))
#         domains_by_day = {}
#         for r in cur.fetchall():
#             d = r["local_date"]
#             ds = json.loads(r["domain_scores_json"] or "{}")
#             domains_by_day[d] = ds  # last one of the day wins

#         domain_keys = ["stress","mood","sleep","anxiety","depression"]
#         domain_series = {k: [] for k in domain_keys}
#         axis_dates = sorted(set(wb_dates) | set(domains_by_day.keys()))
#         for d in axis_dates:
#             ds = domains_by_day.get(d, {})
#             for k in domain_keys:
#                 v = ds.get(k)
#                 domain_series[k].append(None if v is None else float(v))

#         return safe_json({
#             "range": {"start": start, "end": end},
#             "wellbeing": {"dates": wb_dates, "scores": wb_scores},
#             "quick5": {"dates": axis_dates, "domains": domain_series}
#         })
#     except Exception as e:
#         return safe_json({"error": str(e)}, 500)


def compute_daily_and_upsert(conn, local_date: str):
    """
    Combine tests (WHO-5, PHQ-9, GAD-7, Quick-5 average) and latest session wellbeing.
    If both present: 70% tests + 30% session; else whichever is present.
    Saves to wellbeing_daily and returns a dict.
    """
    # tests
    tests = get_tests_for_date(conn, local_date)  # {'who5': float|None, 'phq9': float|None, 'gad7': float|None, 'quick5': {domains}|None}
    test_components = []

    if isinstance(tests.get("who5"), (int, float)):
        test_components.append(float(tests["who5"]))
    if isinstance(tests.get("phq9"), (int, float)):
        test_components.append(float(tests["phq9"]))
    if isinstance(tests.get("gad7"), (int, float)):
        test_components.append(float(tests["gad7"]))
    q5 = tests.get("quick5") or {}
    if isinstance(q5, dict) and q5:
        vals = [float(v) for v in q5.values() if v is not None]
        if vals:
            test_components.append(sum(vals)/len(vals))

    tests_score = (sum(test_components)/len(test_components)) if test_components else None

    # session
    sess_score = get_latest_session_wellbeing_for_date(conn, local_date)
    if sess_score is not None:
        sess_score = float(sess_score)

    # blend
    if tests_score is not None and sess_score is not None:
        final = 0.7 * tests_score + 0.3 * sess_score
    elif tests_score is not None:
        final = tests_score
    elif sess_score is not None:
        final = sess_score
    else:
        final = None

    # domains to store (latest Quick-5 domains if available)
    domains = q5 if isinstance(q5, dict) else {}

    if final is not None:
        upsert_wellbeing_daily(conn, local_date, float(final), domains)

    return {
        "date": local_date,
        "score": None if final is None else float(final),
        "domains": domains,
        "components": {
            "tests": None if tests_score is None else float(tests_score),
            "session": None if sess_score is None else float(sess_score),
        }
    }

@app.post("/api/tests/{instrument}")
def api_tests(instrument: str, payload: dict):
    """
    Body formats:
      WHO-5: {"answers":[a1..a5], "local_date":"YYYY-MM-DD"}
      PHQ-9: {"answers":[a1..a9], "local_date":"YYYY-MM-DD"}
      GAD-7: {"answers":[a1..a7], "local_date":"YYYY-MM-DD"}
    All item scales are standard (0..5 for WHO-5; 0..3 for PHQ-9/GAD-7).
    """
    try:
        inst = instrument.lower().strip()
        answers = payload.get("answers") or []
        local_date = payload.get("local_date") or datetime.date.today().isoformat()
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        tid = str(uuid.uuid4())

        if inst == "who5":
            scored = score_who5(answers)
        elif inst == "phq9":
            scored = score_phq9(answers)
        elif inst == "gad7":
            scored = score_gad7(answers)
        else:
            return safe_json({"error": f"unknown instrument '{instrument}'"}, 400)

        # persist result
        insert_test_result(DB, {
            "id": tid, "ts": ts, "local_date": local_date,
            "instrument": inst,
            "raw": scored["raw"],
            "norm": float(scored["norm"]),
            "severity": scored.get("severity"),
            "details": scored.get("details") or {}
        })

        # activity log (best effort)
        try:
            label = f"{inst.upper()} norm={scored['norm']}"
            log_activity(DB, "test", tid, label=label, meta={"instrument": inst, **scored}, local_date=local_date)
        except Exception:
            pass

        # recompute daily
        try:
            daily = compute_daily_and_upsert(DB, local_date)
            if isinstance(daily, dict) and daily.get("score") is not None:
                daily["score"] = round(float(daily["score"]), 1)
        except Exception as e:
            daily = {"error": str(e)}

        return safe_json({"id": tid, "instrument": inst, "scored": scored, "daily": daily})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

# --- Retrospect (topics/patterns) ---
@app.get("/api/retrospect/topics")
def api_retrospect_topics(days: int = 14, k: int = 12):
    try:
        # date-only filter so ISO 'T/Z' don’t break comparisons
        rows = DB.execute(
            """
            SELECT ts, transcript, cbt_json
            FROM sessions
            WHERE substr(ts,1,10) >= date('now', ?)
            ORDER BY ts ASC
            """,
            (f"-{int(days)} days",),
        ).fetchall()

        # convert sqlite3.Row -> dict
        data = [{"ts": r["ts"], "transcript": r["transcript"], "cbt_json": r["cbt_json"]} for r in rows] if rows else []

        # build topics
        from backend.analyze.retrospect import top_terms
        items = top_terms(data, k=int(k)) if data else []

        # nice metadata for the header
        win_start = DB.execute("SELECT date('now', ?) AS d", (f"-{int(days)} days",)).fetchone()["d"]
        win_end = DB.execute("SELECT date('now') AS d").fetchone()["d"]

        return {"window": {"start": win_start, "end": win_end}, "items": items}

    except Exception as e:
        # Never 500 the UI; surface empty with an error string
        return {"window": None, "items": [], "error": str(e)}


@app.post("/api/coach/plan")
def api_coach_plan(payload: dict):
    """
    Body (optional):
      { "text": "...", "use_days": 7, "topics_k": 6, "local_date": "YYYY-MM-DD" }
    If text omitted, uses latest session transcript within use_days.
    """
    try:
        use_days   = int(payload.get("use_days", 7))
        topics_k   = int(payload.get("topics_k", 6))
        local_date = payload.get("local_date") or datetime.date.today().isoformat()
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        pid = str(uuid.uuid4())

        text = (payload.get("text") or "").strip()
        ref_session_id = None
        if not text:
            ref_session_id, text = get_latest_session_text(DB, days=use_days)
        if not (text and text.strip()):
            return safe_json({"error":"no text available (provide body.text or create a journal first)"}, 400)

        # derive sticky topics (last N days)
        end = datetime.date.today()
        start = end - datetime.timedelta(days=use_days-1)
        cur = DB.execute(
            "SELECT ts, transcript, cbt_json FROM sessions WHERE substr(ts,1,10) BETWEEN ? AND ? ORDER BY ts ASC",
            (start.isoformat(), end.isoformat())
        )
        rows = [{"ts": r["ts"], "transcript": r["transcript"], "cbt_json": r["cbt_json"]} for r in cur.fetchall()]
        topics_summary = summarize_topics(rows, k=topics_k) if rows else {"topics":[],"total_sessions":0}
        n = max(1, topics_summary.get("total_sessions", 1))
        sticky = []
        for t in topics_summary.get("topics", []):
            if t.get("sessions",0) >= 3 or (t.get("sessions",0)/n) >= 0.4:
                sticky.append(t.get("term"))
        sticky = sticky[:3]

        # plan (LLM → fallback)
        plan = generate_reframe_plan(text, sticky_topics=sticky, model=MODEL_NAME, base_url=MODEL_URL)

        # normalize action ids
        actions = plan.get("actions") or []
        for a in actions:
            if not a.get("id"):
                a["id"] = str(uuid.uuid4())

        # persist
        insert_coach_plan(DB, {
            "id": pid, "ts": ts, "local_date": local_date,
            "source": ("manual" if payload.get("text") else "auto"),
            "ref_session_id": ref_session_id,
            "plan": plan, "actions": actions
        })

        # activity (best effort)
        try:
            log_activity(DB, "coach_plan", pid, label="Reframe plan created",
                         meta={"sticky": sticky, "actions": [a.get("text") for a in actions]},
                         local_date=local_date)
        except Exception:
            pass

        return safe_json({"id": pid, "ref_session_id": ref_session_id, "sticky": sticky, "plan": plan})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

@app.get("/api/coach/open")
def api_coach_open(days: int = 14):
    try:
        rows = list_open_coach_actions(DB, days=int(days))
        return safe_json({"open": rows})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)
    

@app.post("/api/gratitude")
def api_gratitude(payload: dict):
    """
    Body: { "items": ["...","...","..."], "local_date": "YYYY-MM-DD" }
    - Computes 'cup' via gratitude_depth
    - Saves to gratitude_entries + activity_log
    """
    try:
        items = payload.get("items") or []
        if not isinstance(items, list) or not items:
            return safe_json({"error":"items[] required"}, 400)
        local_date = payload.get("local_date") or datetime.date.today().isoformat()
        ts = datetime.datetime.utcnow().isoformat() + "Z"
        gid = str(uuid.uuid4())

        cup = float(gratitude_depth(items))
        insert_gratitude(DB, {
            "id": gid, "ts": ts, "local_date": local_date, "items": items, "cup": cup
        })

        try:
            log_activity(DB, kind="gratitude", ref_id=gid, label="gratitude-3",
                         meta={"items": items, "cup": cup}, local_date=local_date)
        except Exception:
            pass

        return safe_json({"id": gid, "cup": cup, "local_date": local_date})
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

@app.get("/api/dashboard/kpis")
def api_dashboard_kpis(days: int = 7):
    try:
        kpis = get_dashboard_kpis(DB, days=int(days))
        return safe_json(kpis)
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

@app.get("/api/dashboard/series")
def api_dashboard_series(days: int = 30):
    try:
        data = get_dashboard_series(DB, days=int(days))
        return safe_json(data)
    except Exception as e:
        return safe_json({"error": str(e)}, 500)

@app.get("/journal", response_class=HTMLResponse)
def journal_page(request: Request):
    return templates.TemplateResponse("journal.html", {"request": request})



@app.get("/retrospect", response_class=HTMLResponse)
def retrospect_page(request: Request):
    return templates.TemplateResponse("retrospect.html", {"request": request})

from backend.store.activity import log_activity
from backend.core.llm import generate_cbt
from backend.analyze.features import token_stats, gratitude_depth
from backend.analyze.scores import compute_scores
import uuid, datetime

@app.post("/api/journal/quick")
def api_journal_quick(payload: dict):
    text = (payload.get("text") or "").strip()
    if not text:
        return JSONResponse({"error":"empty"}, status_code=400)

    # Analyze to feed the dashboard (JSON not shown to user)
    cbt = generate_cbt(text, model=MODEL_NAME, base_url=MODEL_URL)
    pos_r, neg_r, cop_r, fut_r, rum = token_stats(text)
    gcup = gratitude_depth(cbt.get("gratitude", []))
    risk, wb = compute_scores(DB, pos_r, neg_r, cop_r, fut_r, rum, gcup)

    import uuid, datetime
    sid = str(uuid.uuid4())
    ts  = datetime.datetime.utcnow().isoformat() + "Z"

    sess = {
        "id": sid, "ts": ts,
        "mode": ("audio" if payload.get("audio_url") else "text"),
        "valence": int(payload.get("valence", 0)),
        "energy": int(payload.get("energy", 0)),
        "transcript": text,
        "needs": [], "topics": [],
        "gratitude": {"items": cbt.get("gratitude", []), "cup": gcup},
        "cbt": cbt,
        "scores": {"risk": risk, "wellbeing": wb}
    }
    insert_session(DB, sess)
    log_activity(DB, kind="journal.quick", ref_id=sid, label="quick", meta={"risk":risk,"wb":wb})

    em = empathetic_reply(text)  # short supportive text
    return {
        "id": sid, "ts": ts,
        "reply": em.get("reply", "Saved. I’m here with you."),
        "quick_replies": em.get("quick_replies", []),
        "crisis": bool(em.get("crisis")),
        "scores": {"risk": risk, "wellbeing": wb}
    }


from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
# templates already defined as: templates = Jinja2Templates(directory="backend/templates")

@app.get("/firstaid", response_class=HTMLResponse)
def firstaid_page(request: Request):
    return templates.TemplateResponse("firstaid.html", {"request": request})


# ---- JOURNAL CHAT (in-memory) ----
from backend.core.firstaid import empathetic_reply
from backend.store.activity import log_activity

CHAT = {}  # {sid: {"turns":[{"role":"user"/"assistant","text":...}] }}

@app.post("/api/journal/chat/start")
def api_journal_chat_start():
    sid = str(uuid.uuid4())
    CHAT[sid] = {"turns": []}
    opener = {
        "reply": "I’m here with you. What’s on your mind right now?",
        "quick_replies": ["It felt hard because…","One tiny step I can try is…","What helped even a little was…"],
        "crisis": False
    }
    CHAT[sid]["turns"].append({"role":"assistant", "text": opener["reply"]})
    log_activity(DB, kind="journal.chat.start", ref_id=sid, label="chat-start", meta={})
    return {"session_id": sid, "assistant": opener}


@app.post("/api/journal/chat/turn")
def api_journal_chat_turn(payload: dict):
    sid = (payload.get("session_id") or "").strip()
    text = (payload.get("text") or "").strip()
    if not sid or sid not in CHAT: 
        return JSONResponse({"error":"no session"}, status_code=400)
    if not text:
        return JSONResponse({"error":"empty"}, status_code=400)

    CHAT[sid]["turns"].append({"role":"user", "text": text})
    out = empathetic_reply(text)  # now includes "prompt"
    CHAT[sid]["turns"].append({"role":"assistant", "text": out.get("reply","I’m here with you.")})

    return {"assistant": {
        "reply": out.get("reply","I’m here with you."),
        "quick_replies": out.get("quick_replies", []),
        "crisis": bool(out.get("crisis")),
        "prompt": out.get("prompt","")
    }}



@app.post("/api/journal/chat/end")
def api_journal_chat_end(payload: dict):
    sid   = (payload.get("session_id") or "").strip()
    save  = bool(payload.get("save", True))
    if not sid or sid not in CHAT:
        return JSONResponse({"error":"no session"}, status_code=400)

    turns = CHAT.pop(sid)["turns"]
    if not save:
        log_activity(DB, kind="journal.chat.discard", ref_id=sid, label="discard", meta={"turns": len(turns)})
        return {"ok": True, "saved": False}

    # Build a transcript (user focus)
    user_lines = [t["text"] for t in turns if t.get("role") == "user"]
    transcript = "\n".join(user_lines).strip() or "(empty)"

    # Analyze -> so Dashboard updates, but DO NOT return the JSON to UI
    try:
        cbt = generate_cbt(transcript, model=MODEL_NAME, base_url=MODEL_URL)
    except Exception:
        cbt = {"gratitude": [], "safety_flag": "none"}

    pos_r, neg_r, cop_r, fut_r, rum = token_stats(transcript)
    gcup = gratitude_depth(cbt.get("gratitude", []))
    try:
        risk, wb = compute_scores(DB, pos_r, neg_r, cop_r, fut_r, rum, gcup)
    except Exception:
        risk, wb = 0, 0

    ts = datetime.datetime.utcnow().isoformat() + "Z"
    sess = {
        "id": sid, "ts": ts,
        "mode": "text",          # chat is text for now
        "valence": 0, "energy": 0,
        "transcript": transcript,
        "needs": [], "topics": [],
        "gratitude": {"items": cbt.get("gratitude", []), "cup": gcup},
        "cbt": cbt,
        "scores": {"risk": risk, "wellbeing": wb}
    }
    insert_session(DB, sess)
    log_activity(DB, kind="journal.chat.save", ref_id=sid, label="chat-save", meta={"turns": len(turns), "wb": wb, "risk": risk})

    return {"ok": True, "saved": True, "id": sid, "ts": ts}


@app.get("/retrospect", response_class=HTMLResponse)
def retrospect_page(request: Request):
    return templates.TemplateResponse("retrospect.html", {"request": request})

# --- Retrospect (topics/patterns) ---
from backend.analyze.retrospect import top_terms  # uses the shim we added

@app.get("/api/retrospect/topics")
def api_retrospect_topics(days: int = 14, k: int = 12):
    """
    Returns:
      {
        "window": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
        "items": [{"term","count","weight","type"}, ...]
      }
    """
    try:
        days = max(1, min(int(days), 60))
        k    = max(1, min(int(k), 30))

        # Use DATE-only comparison so 'T/Z' in ts never break filtering
        cur = DB.execute(
            """
            SELECT ts, transcript, cbt_json
            FROM sessions
            WHERE substr(ts,1,10) BETWEEN date('now', ?) AND date('now')
            ORDER BY ts ASC
            """,
            (f'-{days-1} days',)
        )
        rows = cur.fetchall() or []

        data = []
        for r in rows:
            # r is sqlite3.Row; parse CBT safely
            cj = r["cbt_json"]
            try:
                cbt = json.loads(cj) if isinstance(cj, (str, bytes)) else (cj or {})
            except Exception:
                cbt = {}
            data.append({"ts": r["ts"], "transcript": r["transcript"], "cbt": cbt})

        items = top_terms(data, k=k) if data else []

        win_start = DB.execute("SELECT date('now', ?) AS d", (f'-{days-1} days',)).fetchone()["d"]
        win_end   = DB.execute("SELECT date('now') AS d").fetchone()["d"]

        return safe_json({"window": {"start": win_start, "end": win_end}, "items": items})
    except Exception as e:
        return safe_json({"window": None, "items": [], "error": str(e)}, 500)


# in backend/app.py
import json, datetime
from backend.analyze.retrospect import top_terms

@app.get("/api/retrospect/topics")
def api_retrospect_topics(days: int = 14, k: int = 12):
    try:
        days = max(1, min(int(days), 60))
        k    = max(1, min(int(k), 30))

        rows = DB.execute(
            """
            SELECT ts, transcript, cbt_json
            FROM sessions
            WHERE substr(ts,1,10) BETWEEN date('now', ?) AND date('now')
            ORDER BY ts ASC
            """,
            (f'-{days-1} days',)
        ).fetchall()

        data = []
        for r in rows or []:
            cj = r["cbt_json"]
            try:
                cbt = json.loads(cj) if isinstance(cj, (str, bytes)) else (cj or {})
            except Exception:
                cbt = {}
            data.append({"ts": r["ts"], "transcript": r["transcript"], "cbt": cbt})

        topics = top_terms(data, k=k) if data else []

        win_start = DB.execute("SELECT date('now', ?) AS d", (f'-{days-1} days',)).fetchone()["d"]
        win_end   = DB.execute("SELECT date('now') AS d").fetchone()["d"]

        return {"window": {"start": win_start, "end": win_end}, "topics": topics}
    except Exception as e:
        return {"window": None, "topics": [], "error": str(e)}

from fastapi.responses import HTMLResponse

@app.get("/admin/safety", response_class=HTMLResponse)
def admin_safety_page(request: Request):
    return templates.TemplateResponse("admin_safety.html", {"request": request})

# optional: run directly (python backend/app.py)
if __name__ == "__main__":
    import uvicorn
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    uvicorn.run("backend.app:app", host="127.0.0.1", port=8000, reload=True, log_level="debug")
