import sqlite3, datetime, random, json, os

def get_conn():
    return sqlite3.connect(os.environ.get("SOLACE_DB","solace.db"))

DOMAINS = ["stress","mood","sleep","anxiety","depression"]

def _today():
    return datetime.date.today().isoformat()

def daily_sample(n_total=6, per_domain_min=1):
    """Stratified daily sample with no immediate repeats from last 3 days."""
    con = get_conn(); cur = con.cursor()
    d = _today()
    # recent asks (3 days)
    cur.execute("SELECT qid FROM question_ask WHERE d >= date(?, '-3 day')", (d,))
    recent = {row[0] for row in cur.fetchall()}

    # pull active bank
    cur.execute("SELECT id,domain,text,reverse,scale_max FROM question_bank WHERE active=1")
    bank = cur.fetchall()
    by_dom = {dom: [] for dom in DOMAINS}
    for q in bank:
        (qid, dom, text, rev, maxs) = q
        if dom in by_dom and qid not in recent:
            by_dom[dom].append(q)

    # ensure minimum per domain, then fill remainder
    picked = []
    rnd = random.Random(d)  # deterministic per day
    for dom in DOMAINS:
        rnd.shuffle(by_dom[dom])
        picked.extend(by_dom[dom][:per_domain_min])

    # fill remaining
    remaining_pool = [q for dom in DOMAINS for q in by_dom[dom] if q not in picked]
    rnd.shuffle(remaining_pool)
    need = max(0, n_total - len(picked))
    picked.extend(remaining_pool[:need])

    # record asks
    for q in picked:
        cur.execute("INSERT INTO question_ask(d,qid) VALUES (?,?)", (d, q[0]))
    con.commit(); con.close()

    return [{"id": q[0], "domain": q[1], "text": q[2], "reverse": q[3], "scale_max": q[4]} for q in picked]
