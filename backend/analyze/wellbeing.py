import sqlite3, os, json, datetime

def get_conn(): return sqlite3.connect(os.environ.get("SOLACE_DB","solace.db"))

def _today(): return datetime.date.today().isoformat()

def compute_domains_for_day(d=None):
    d = d or _today()
    con = get_conn(); cur = con.cursor()
    # answers → domain means (reverse handled later by normalized storage)
    cur.execute("SELECT domain, ans FROM test_answers WHERE d=?", (d,))
    buckets = {}
    counts = {}
    for dom, ans in cur.fetchall():
        buckets[dom] = buckets.get(dom,0) + int(ans)
        counts[dom] = counts.get(dom,0) + 1
    dom_scores = {}
    for dom, s in buckets.items():
        avg = s / max(1, counts[dom])
        # normalize per domain to 0..100 (assume answers 0..3)
        dom_scores[dom] = int(round((avg / 3.0) * 100))
    return dom_scores

def compute_daily_wellbeing(d=None):
    d = d or _today()
    con = get_conn(); cur = con.cursor()

    dom = compute_domains_for_day(d)

    # blend with session risk/wellbeing if present (simple average)
    cur.execute("""SELECT AVG(wellbeing), AVG(risk) FROM (
        SELECT wellbeing, risk FROM (
            SELECT s.ts, s.scores_wellbeing as wellbeing, s.scores_risk as risk
            FROM (
                SELECT datetime(ts) as ts,
                       json_extract(scores,'$.wellbeing') as scores_wellbeing,
                       json_extract(scores,'$.risk') as scores_risk
                FROM sessions WHERE substr(ts,1,10)=?
            ) s
        )
    )""", (d,))
    row = cur.fetchone() or (None,None)
    sess_wb = row[0] if row and row[0] is not None else None

    # overall = 70% test domains avg + 30% session wellbeing (if exists)
    if dom:
        dom_avg = sum(dom.values())/len(dom)
        overall = 0.7*dom_avg + 0.3*(sess_wb if sess_wb is not None else dom_avg)
    else:
        overall = sess_wb if sess_wb is not None else 50

    overall = int(round(overall))
    cur.execute("INSERT OR REPLACE INTO wellbeing_daily(d, score, domains) VALUES (?,?,?)",
                (d, overall, json.dumps(dom)))
    con.commit(); con.close()
    return {"d": d, "score": overall, "domains": dom}
