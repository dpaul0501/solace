# backend/store/load_questions.py
import json, sqlite3, os
DB_PATH = os.environ.get("SOLACE_DB", "solace.db")
con = sqlite3.connect(DB_PATH); cur = con.cursor()
items = json.load(open("backend/data/question_bank.json"))
for it in items:
    cur.execute("INSERT INTO question_bank(domain,text,reverse,scale_max,active) VALUES (?,?,?,?,1)",
                (it["domain"], it["text"], int(it.get("reverse",0)), int(it.get("scale_max",3))))
con.commit(); con.close()
print("OK: question bank loaded.")
