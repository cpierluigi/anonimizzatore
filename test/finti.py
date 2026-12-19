"""Documenti inventati per i test: nessun dato vero."""
import io

CF = "RSSMRA85T10A562S"                  # codice fiscale di esempio, valido nella forma
IBAN = "IT60X0542811101000000123456"     # IBAN di esempio delle guide bancarie


def pdf(*pagine, titolo=None):
    """Ogni pagina e' una lista di (x, y, testo)."""
    import pymupdf
    doc = pymupdf.open()
    for righe in pagine:
        p = doc.new_page(width=595, height=842)
        for x, y, t in righe:
            p.insert_text((x, y), t, fontsize=12)
    if titolo:
        doc.set_metadata({"author": titolo, "title": titolo})
    return doc.tobytes()


def lettera():
    return pdf([(72, 100, "Gentile cliente, il preventivo scade domani."), (72, 130, "Importo totale 250 euro")],
               [(72, 100, "Seconda pagina del documento")], [(72, 100, "Terza pagina del documento")], titolo="Autore Inventato")


def modulo():
    return pdf([(72, 100, "Nome: ______________________________"), (72, 150, "Scuola: ____________________________"),
                (72, 200, "Note: ______________________________")])


def tabella():
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    for r, riga in enumerate([("Articolo", "Pezzi", "Prezzo"), ("Penne", "3", "1.250,50"), ("Quaderni", "10", "12,00")]):
        for c, t in enumerate(riga):
            q = pymupdf.Rect(72 + c * 120, 100 + r * 24, 192 + c * 120, 124 + r * 24)
            p.draw_rect(q, color=(0, 0, 0), width=.8)
            p.insert_text((q.x0 + 5, q.y0 + 16), t, fontsize=11)
    return doc.tobytes()


def foto(w=900, h=600, formato="PNG"):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    for i in range(0, w, 12):
        d.line([(i, 0), (w - i, h)], fill=(i * 7 % 255, i * 3 % 255, 120), width=5)
    b = io.BytesIO()
    img.save(b, formato)
    return b.getvalue()


def firma():
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (400, 160), "white")
    ImageDraw.Draw(img).line([(40, 120), (110, 30), (160, 120), (230, 50), (350, 100)], fill=(10, 20, 120), width=8)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def word():
    import docx
    d = docx.Document()
    d.core_properties.author = "Autore Inventato"
    d.add_paragraph(f"Scrivi a prova.inventata@example.com, codice {CF}.")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def testo(dati):
    import pymupdf
    with pymupdf.open(stream=dati, filetype="pdf") as d:
        return "\n".join(p.get_text() for p in d)
