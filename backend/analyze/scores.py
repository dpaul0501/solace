from __future__ import annotations
import sqlite3

def z(x, mu, sigma): return (x - mu) / (sigma if sigma else 1e-6)
def clamp(v, lo, hi): return max(lo, min(hi, v))

def get_baseline(conn: sqlite3.Connection):
    row = conn.execute("""
        SELECT pos_mu,pos_sigma,neg_mu,neg_sigma,coping_mu,coping_sigma,future_mu,future_sigma,grat_mu,grat_sigma
        FROM baseline WHERE id=1
    """).fetchone()
    if not row:
        return (0.01,0.01, 0.01,0.01, 0.01,0.01, 0.01,0.01, 2.5,0.5)
    return row

def compute_scores(conn: sqlite3.Connection, pos_r, neg_r, cop_r, fut_r, rum, grat_cup):
    (pos_mu,pos_sigma,neg_mu,neg_sigma,coping_mu,coping_sigma,future_mu,future_sigma,grat_mu,grat_sigma) = get_baseline(conn)
    wellbeing = clamp(int(50 + 10*z(pos_r,pos_mu,pos_sigma) + 8*z(cop_r,coping_mu,coping_sigma) + 6*z(fut_r,future_mu,future_sigma) + 6*z(grat_cup,grat_mu,grat_sigma)), 0, 100)
    risk = clamp(int(50 + 15*z(neg_r,neg_mu,neg_sigma) + 10*rum), 0, 100)
    return risk, wellbeing
