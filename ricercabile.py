"""PDF ricercabile: sopra la foto di una pagina mette le parole lette, invisibili. Il foglio si vede identico,
ma si puo' cercare, selezionare e copiare il testo. Legge documenti._ocr (PP-OCRv6, con Tesseract di riserva)."""


def da_leggere(p):
    """Una pagina fotografata senza testo, nemmeno invisibile."""
    import documenti
    return documenti._serve_ocr(p)


def leggi(p):
    """[[[parola, x0, y0, x1, y1], …], …]: una lista per riga, coordinate del foglio non ruotato."""
    import documenti
    if not documenti._ocr_pronto():
        raise ValueError("Il lettore delle scansioni non è installato: chiudi il programma e riaprilo con internet acceso.")
    righe, chiave = [], None
    for w in documenti._ocr(p)[1]:
        if (w[5], w[6]) != chiave:
            righe.append([])
            chiave = (w[5], w[6])
        righe[-1].append([w[4], *(round(float(v), 2) for v in w[:4])])
    return righe


def scrivi(doc, letto):
    """Aggiunge le parole alle pagine. Restituisce quante sono."""
    import pymupdf
    import oggetti
    normale, tutto = pymupdf.Font("helv"), None
    risorse, primi, quante = {}, doc.xref_length(), 0

    def carattere(p, font, nome):
        """Lo stesso carattere, una volta sola nel file, disponibile in questa pagina."""
        if nome not in risorse:
            risorse[nome] = p.insert_font(fontname=nome, fontbuffer=font.buffer)
        elif not any(f[4] == nome for f in p.get_fonts()):
            x, dove = oggetti._Risorse(doc, p.xref).posto or (p.xref, "Resources/")
            t, v = doc.xref_get_key(x, dove + "Font")
            if t == "xref":
                doc.xref_set_key(int(v.split()[0]), nome, f"{risorse[nome]} 0 R")
            else:
                doc.xref_set_key(x, dove + "Font/" + nome, f"{risorse[nome]} 0 R")

    for n, righe in sorted(letto.items()):
        if not 0 <= n < len(doc) or not righe:
            continue
        p = doc[n]
        if not da_leggere(p):                                # gia' fatta: niente testo doppio
            continue
        giro = p.rotation
        p.set_rotation(0)                                    # nelle pagine girate MuPDF non conta i margini tagliati
        al_pdf = ~p.transformation_matrix
        p.set_rotation(giro)
        al_pdf = p.derotation_matrix * al_pdf
        comandi = [b"BT 3 Tr"]
        for riga, giro in zip(righe, _versi(righe, p.rotation_matrix)):
            dritta = pymupdf.Matrix(giro)
            parole = []
            for w, *q in riga:
                r = pymupdf.Rect(*map(float, q)) * p.rotation_matrix * dritta
                r.normalize()
                w = "".join(c for c in str(w) if c.isprintable())
                if w and r.width > 0 and r.height > 0:
                    parole.append((w, r))
            for i, (w, r) in enumerate(parole):
                dim = max(2, .72 * min(q.height for _, q in parole))
                font, nome, fine = normale, "AnonTesto", r.x1
                if not all(normale.has_glyph(ord(c)) for c in w):
                    tutto = tutto or pymupdf.Font("cjk")
                    font, nome = tutto, "AnonTutto"
                if i + 1 < len(parole):
                    w += " "                                 # lo spazio arriva fino alla parola dopo
                    fine = max(r.x1, parole[i + 1][1].x0) if parole[i + 1][1].x0 - r.x1 < 1.5 * dim else r.x1 + .25 * dim
                largo = font.text_length(w, 1)
                if largo <= 0:
                    continue
                carattere(p, font, nome)
                m = pymupdf.Matrix((fine - r.x0) / largo, 0, 0, -dim, r.x0, (r.y0 + r.y1) / 2 + .35 * dim) * ~dritta * al_pdf
                lettere = "".join(f"{font.has_glyph(ord(c)):04x}" for c in w)
                comandi.append(f"/{nome} 1 Tf {m.a:.4f} {m.b:.4f} {m.c:.4f} {m.d:.4f} {m.e:.2f} {m.f:.2f} Tm <{lettere}> Tj".encode())
                quante += 1
        if len(comandi) > 1:
            x = doc.get_new_xref()
            doc.update_object(x, "<<>>")
            doc.update_stream(x, b"q\n" + p.read_contents() + b"\n" + b"Q\n" * (1 + _aperte(p)) + b"\n".join(comandi) + b"\nET\n")
            p.set_contents(x)
    if quante:
        import modifica
        modifica._spazi_veri(doc, primi)
        if tutto:
            doc.subset_fonts()
    return quante


def _versi(righe, al_foglio):
    """Di quanto girare il foglio (gradi) perche' ogni riga si legga dritta. Le righe di una parola sola seguono le altre."""
    import pymupdf
    versi = []
    for riga in righe:
        q = [pymupdf.Rect(*map(float, r)) * al_foglio for _, *r in riga]
        x, y = [(r.x0 + r.x1) / 2 for r in q], [(r.y0 + r.y1) / 2 for r in q]
        dx, dy = x[-1] - x[0], y[-1] - y[0]
        if len(q) < 2 or max(abs(dx), abs(dy)) < 1:
            versi.append(None)
        elif abs(dx) >= abs(dy):
            versi.append(0 if dx > 0 else 180)
        else:
            versi.append(None if dy == 0 else -90 if dy > 0 else 90)
    noti = [v for v in versi if v is not None]
    solito = max(set(noti), key=noti.count) if noti else 0
    return [solito if v is None else v for v in versi]


def _aperte(p):
    """Quante volte la pagina salva lo stato senza rimetterlo a posto."""
    import oggetti
    n = 0
    for op, *_ in oggetti._comandi(p.read_contents()):
        n = n + 1 if op == b"q" else max(0, n - 1) if op == b"Q" else n
    return n
