from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm

def export_pdf(path: str, record: dict):
    c = canvas.Canvas(path, pagesize=A4)
    w, h = A4
    x, y = 2*cm, h-2*cm

    def draw(title, text):
        nonlocal y
        c.setFont("Helvetica-Bold", 12); c.drawString(x, y, title); y -= 14
        c.setFont("Helvetica", 11)
        lines = text if isinstance(text, list) else [text]
        for line in lines:
            for chunk in str(line).split("\n"):
                c.drawString(x, y, f"• {chunk}" if title!="Situation" else chunk)
                y -= 14
        y -= 6

    c.setFont("Helvetica-Bold", 16); c.drawString(x, y, "Solace — CBT Summary"); y -= 20
    draw("Situation", record["cbt"]["situation"])
    draw("Automatic Thoughts", record["cbt"]["automatic_thoughts"])
    draw("Emotions", [f'{e["name"]} ({e["intensity"]}%)' for e in record["cbt"]["emotions"]])
    draw("Distortions", record["cbt"]["distortions"])
    draw("Evidence For", record["cbt"]["evidence_for"])
    draw("Evidence Against", record["cbt"]["evidence_against"])
    draw("Balanced Reframe", record["cbt"]["reframe"])
    draw("Action", record["cbt"]["action"])
    draw("Gratitude", record["cbt"]["gratitude"])
    draw("Scores", [f'Wellbeing: {record["scores"]["wellbeing"]}', f'Risk: {record["scores"]["risk"]}'])
    c.showPage(); c.save()
