"""Documenti inventati per i test: nessun dato vero."""
import io
import zipfile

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


def carattere_raro():
    """Una scritta verde con un carattere ridotto alle sue lettere e un nome che Windows non ha."""
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    tw = pymupdf.TextWriter(p.rect)
    tw.append((72, 100), "Attestato di prova", font=pymupdf.Font("helv"), fontsize=20)
    tw.write_text(p, color=(0, 133 / 255, 124 / 255))
    doc.subset_fonts()
    for x in range(1, doc.xref_length()):
        for k in ("BaseFont", "FontName"):
            if doc.xref_get_key(x, k)[0] == "name":
                doc.xref_set_key(x, k, "/ABCDEF+Inventato-Regular")
    return doc.tobytes()


def lettera():
    return pdf([(72, 100, "Gentile cliente, il preventivo scade domani."), (72, 130, "Importo totale 250 euro")],
               [(72, 100, "Seconda pagina del documento")], [(72, 100, "Terza pagina del documento")], titolo="Autore Inventato")


def protetto(password="", divieti=True):
    """Con password di apertura, oppure che si apre da solo ma non lascia fare niente (solo password dei permessi)."""
    import pymupdf
    with pymupdf.open(stream=lettera(), filetype="pdf") as d:
        return d.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw="capo", permissions=0 if divieti else -1)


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


def attestato():
    import pymupdf
    doc = pymupdf.open()
    p = doc.new_page(width=842, height=595)
    p.insert_text((250, 120), "ATTESTATO DI PARTECIPAZIONE", fontsize=22)
    return doc.tobytes()


def excel(righe, nascoste=()):
    """Un .xlsx come quelli di Excel: stringhe condivise, date e zeri davanti sono numeri con un formato.
    Le celle sono testi oppure (numero, stile): 1 = data, 2 = 00000, 3 = euro, 4 = percentuale."""
    condivise, corpo = [], ""
    for r, riga in enumerate(righe, 1):
        corpo += f'<row r="{r}"' + (' hidden="1"' if r - 1 in nascoste else "") + ">"
        for c, v in enumerate(riga):
            if v in ("", None):
                continue
            dove = f'r="{chr(65 + c)}{r}"'
            if isinstance(v, tuple):
                corpo += f'<c {dove} s="{v[1]}"><v>{v[0]}</v></c>'
            else:
                condivise.append(v)
                corpo += f'<c {dove} t="s"><v>{len(condivise) - 1}</v></c>'
        corpo += "</row>"
    M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    parti = {
        "xl/workbook.xml": f'<workbook {M} xmlns:r="{R}"><sheets><sheet name="Alunni" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{R}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f"<worksheet {M}><sheetData>{corpo}</sheetData></worksheet>",
        "xl/sharedStrings.xml": f"<sst {M}>" + "".join(f"<si><r><t>{v[:2]}</t></r><r><t>{v[2:]}</t></r></si>" for v in condivise) + "</sst>",
        "xl/styles.xml": f'<styleSheet {M}><numFmts><numFmt numFmtId="164" formatCode="00000"/><numFmt numFmtId="165" formatCode="#,##0.00\\ &quot;€&quot;"/></numFmts>'
                         '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/><xf numFmtId="9"/></cellXfs></styleSheet>'}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, testo in parti.items():
            z.writestr(nome, testo)
    return b.getvalue()


def alunni():
    return excel([("Classe inventata",), ("Cognome", "Nome", "Nato il", "CAP"), ("Rossi", "Maria", (39000, 1), (184, 2)),
                  ("Șerban", "Łukasz", (39001.5, 1), (20100, 2)), ("Nascosto", "Aldo", (39002, 1), (100, 2)), ("D’Amico", "Zoë", (39003, 1), (90100, 2))], nascoste=[4])


def scansione(righe, giro=0):
    """Una pagina fotografata (solo pixel). Restituisce il PDF e, per ogni parola, dov'e' davvero: {parola: (x0, x1)} in punti."""
    import pymupdf
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (1654, 2339), "white")
    d, f, dove = ImageDraw.Draw(img), ImageFont.truetype("arial.ttf", 34), {}
    for i, riga in enumerate(righe):
        d.text((150, 200 + i * 70), riga, font=f, fill=(20, 20, 20))
        for j, w in enumerate(riga.split()):
            prima = " ".join(riga.split()[:j]) + (" " if j else "")
            a = 150 + d.textlength(prima, font=f)
            q = d.textbbox((a, 0), w, font=f)
            dove[w] = (q[0] * 595 / 1654, q[2] * 595 / 1654)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=85)
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_image(p.rect, stream=b.getvalue(), keep_proportion=False)
    p.set_rotation(giro)
    return doc.tobytes(), dove


def disegni(giro=0):
    """Due pagine piene di cose: d0 fondo colorato, d1 riquadro, d2 linea dentro, d3 cerchio dentro, d4 linea lunga, d5 e d6 immagini
    sovrapposte, d7 e d8 dentro un modulo grafico usato anche a pagina 2; poi una scritta girata e un'annotazione."""
    import pymupdf as m
    d = m.open()
    p = d.new_page(width=400, height=300)
    p.draw_rect(p.rect, color=None, fill=(1, 1, .93))
    p.draw_rect((50, 50, 200, 150), color=(0, 0, 0), fill=(.9, .9, 1))
    p.draw_line((60, 100), (190, 100), color=(1, 0, 0), width=2)
    p.draw_circle((125, 75), 15, color=(0, .5, 0))
    p.draw_line((30, 125), (380, 125), color=(0, 0, 1))
    p.insert_text((70, 140), "Testo sopra (il) disegno")
    p.insert_text((300, 200), "Girata", rotate=90)
    for k, r in ((90, (250, 20, 300, 53)), (160, (260, 25, 320, 65))):
        px = m.Pixmap(m.csRGB, (0, 0, 30, 20))
        px.clear_with(k)
        p.insert_image(r, pixmap=px, keep_proportion=False)
    with m.open() as f:
        q = f.new_page(width=100, height=100)
        q.draw_rect((10, 10, 50, 50), fill=(1, 0, 0))
        q.draw_rect((60, 60, 90, 90), fill=(0, 1, 0))
        p.show_pdf_page(m.Rect(220, 180, 280, 240), f, 0)
        d.new_page(width=400, height=300).show_pdf_page(m.Rect(220, 180, 280, 240), f, 0)
    p = d[0]
    p.add_rect_annot((320, 220, 370, 260))
    p.set_rotation(giro)
    return d.tobytes()


def verbale():
    """Due paragrafi, un riquadro col testo, un link, una scritta girata, un campo e il numero di pagina in fondo."""
    import pymupdf
    d = pymupdf.open()
    p = d.new_page()
    testo = "Il consiglio inventato si riunisce alle ore nove per discutere il calendario delle prove e la scelta dei libri. Tutti approvano la proposta e fissano la data del prossimo incontro."
    p.insert_textbox((60, 85, 535, 150), testo, fontsize=11, fontname="tiro")
    p.insert_textbox((60, 150, 535, 215), testo.replace("Il consiglio", "La commissione"), fontsize=11, fontname="tiro")
    p.draw_rect((60, 225, 300, 265), color=(0, .4, .7), fill=(.9, .95, 1))
    p.insert_text((70, 250), "Riquadro con testo", fontsize=12)
    p.insert_text((60, 300), "Visita il sito", fontsize=12)
    p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(60, 288, 205, 304), "uri": "https://example.com/scuola"})
    p.insert_text((500, 330), "Girata", fontsize=12, rotate=90)
    w = pymupdf.Widget()
    w.field_name, w.field_type, w.rect, w.field_value = "nome", pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.Rect(60, 330, 250, 350), "Inventato"
    p.add_widget(w)
    p.insert_text((280, 820), "Pagina 1", fontsize=9)
    return d.tobytes()


def paragrafi():
    """Una lettera impaginata: titolo, giustificato con un grassetto in mezzo, elenco puntato, testo a sinistra, indirizzo stretto."""
    import pymupdf as m
    d = m.open()
    p = d.new_page(width=595, height=842)
    lungo = ("Con la presente si comunica che il corso di informatica comincia lunedì prossimo e che <b>la frequenza è obbligatoria</b> "
             "per tutti gli iscritti, salvo diversa indicazione della segreteria, che resta aperta ogni mattina per le informazioni.")
    p.insert_htmlbox(m.Rect(60, 60, 530, 100), "<h2 style='font-family:sans-serif'>Avviso agli studenti</h2>")
    p.insert_htmlbox(m.Rect(60, 110, 530, 220), f"<p style='font-family:sans-serif;font-size:11px;text-align:justify'>{lungo}</p>")
    p.insert_htmlbox(m.Rect(60, 230, 530, 330), "<ul style='font-family:sans-serif;font-size:11px'><li>Portare un documento di identità valido e la ricevuta del pagamento, "
                     "che si ritira allo sportello del primo piano nelle ore di apertura.</li><li>Voce corta</li></ul>")
    p.insert_htmlbox(m.Rect(60, 340, 530, 440), f"<p style='font-family:serif;font-size:12px'>{lungo.replace('<b>', '').replace('</b>', '')}</p>")
    for i, t in enumerate(("Istituto Inventato", "Via dei Test 12", "00100 Roma")):
        p.insert_text((400, 500 + i * 14), t, fontsize=11)
    return d.tobytes()
