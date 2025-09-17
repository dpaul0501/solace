import sqlite3, os, datetime, random, json

def get_conn():
    return sqlite3.connect(os.environ.get("SOLACE_DB","solace.db"))

GENERIC = [
  "What felt heavy today—and what helped, even a little?",
  "One thing I handled better than last time was…",
  "A small thing I’m grateful for right now is…",
  "A thought that kept looping today was…",
  "One first step I can take tomorrow is…"
]

INDIRECT = [
  "If a friend felt like you today, what would you suggest they try?",
  "What would ‘5% better’ look like for the next hour?",
  "Which moment today felt most ‘like you’, and why?",
  "What tiny boundary could protect your energy tomorrow?"
]

def last_week_patterns(k=3):
    con = get_conn(); cur = con.cursor()
    cur.execute("SELECT distortions, emotions FROM sessions WHERE ts >= datetime('now','-7 day')")
    dist = {}
    emo = {}
    for row in cur.fetchall():
        dcsv = (row[0] or "")
        for d in [x.strip() for x in dcsv.split(",") if x.strip()]:
            dist[d] = dist.get(d,0)+1
        # emotions JSON
        try:
            ej = json.loads(row[1] or "[]")
            for e in ej:
                name = e.get("name","").lower()
                emo[name] = emo.get(name,0)+1
        except:
            pass
    top_d = sorted(dist, key=dist.get, reverse=True)[:k]
    top_e = sorted(emo, key=emo.get, reverse=True)[:k]
    return top_d, top_e

def daily_journal_prompts(n=3):
    rnd = random.Random(datetime.date.today().isoformat())
    top_d, top_e = last_week_patterns()
    personalized = []
    if top_d:
        personalized.append(f"Recently you mentioned {top_d[0]}. What evidence challenges that thinking today?")
    if top_e:
        personalized.append(f"You often felt {top_e[0]}. What helped soften it, even briefly?")
    pool = personalized + rnd.sample(GENERIC, k=min(len(GENERIC), 2)) + rnd.sample(INDIRECT, k=1)
    return pool[:n]
