"""«Modifica PDF»: pagine aggiunte (bianche o da un altro PDF) e girate, link, segnalibri, proprieta' e password.

Le pagine nuove vanno sempre IN FONDO al PDF di partenza: cosi' i numeri di quelle vecchie, usati dalla pagina web e
dalle modifiche gia' fatte, non cambiano mai. In che posto stanno davvero lo dice l'elenco «ordine».
Una pagina girata e' una pagina nuova, con le sue modifiche gia' dentro, che prende il posto della vecchia.
"""
import re
import secrets
import time


def raddrizza(p):
    """Toglie la rotazione lasciando la pagina uguale; restituisce la pagina, che puo' essere stata riletta.
    PyMuPDF non tiene conto del ritaglio: i margini nascosti tornerebbero visibili. Lo tolgo e lo rimetto girato."""
    if not p.rotation:
        return p
    import pymupdf
    doc, xref, giro = p.parent, p.xref, p.rotation
    campi = [a[0] for a in p.annot_xrefs() if a[0] and a[1] == pymupdf.PDF_ANNOT_WIDGET]
    if campi:                                            # i campi li giro io: PyMuPDF ne ridisegna il testo, piccolo e storto
        _sopra(p, via=campi)
        p = doc.reload_page(p)
    foglio, ritaglio = p.mediabox, _riquadro(doc, xref)
    if ritaglio is None or all(abs(x - y) < .01 for x, y in zip(ritaglio, foglio)):
        _gira_campi(doc, xref, campi, giro, ~p.remove_rotation())
        return doc.reload_page(p) if campi else p
    doc.xref_set_key(xref, "CropBox", _numeri(foglio))
    p = doc.reload_page(p)
    verso = ~p.remove_rotation()                         # restituisce l'inverso del giro dato al contenuto
    _gira_campi(doc, xref, campi, giro, verso)
    q = (ritaglio & foglio) * verso
    doc.xref_set_key(xref, "CropBox", _numeri(q))
    return doc.reload_page(p)


def _gira_campi(doc, pagina, campi, giro, verso):
    """Rimette i campi del modulo nella pagina raddrizzata: stesso aspetto e stesso valore, nel posto nuovo."""
    import pymupdf
    if not campi:
        return
    ruota_ = {90: (0, -1, 1, 0), 180: (-1, 0, 0, -1), 270: (0, 1, -1, 0)}[giro]
    trova = lambda v: [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", v or "")]
    for x in campi:
        r = trova(doc.xref_get_key(x, "Rect")[1])
        if len(r) == 4:
            doc.xref_set_key(x, "Rect", _numeri((pymupdf.Rect(r).normalize() * verso).normalize()))
        t, v = doc.xref_get_key(x, "MK")                 # MK/R: quanto e' girato il campo, per chi lo compilera'
        if t == "xref":                                  # potrebbe essere in comune con altri campi
            t, v = "dict", doc.xref_object(int(v.split()[0]), compressed=True)
        doc.xref_set_key(x, "MK", v if t == "dict" else "<<>>")
        t, v = doc.xref_get_key(x, "MK/R")
        doc.xref_set_key(x, "MK/R", str((int(float(v) if t in ("int", "real") else 0) - giro) % 360))
        t, v = doc.xref_get_key(x, "AP")
        testo = doc.xref_object(int(v.split()[0]), compressed=True) if t == "xref" else v if t == "dict" else ""

        def copia(m):
            vecchio = int(m[1])
            if not doc.xref_is_stream(vecchio):          # l'elenco degli aspetti di una casella, scritto a parte
                return re.sub(r"(\d+) 0 R", copia, doc.xref_object(vecchio, compressed=True)) if doc.xref_object(vecchio, compressed=True).startswith("<<") else m[0]
            nuovo = doc.get_new_xref()
            doc.update_object(nuovo, "<<>>")
            doc.xref_copy(vecchio, nuovo)
            a = trova(doc.xref_get_key(vecchio, "Matrix")[1])
            a = pymupdf.Matrix(*a) if len(a) == 6 else pymupdf.Matrix(1, 1)
            doc.xref_set_key(nuovo, "Matrix", "[" + " ".join(f"{k:.5f}" for k in a * pymupdf.Matrix(*ruota_, 0, 0)) + "]")
            return f"{nuovo} 0 R"
        if testo:
            doc.xref_set_key(x, "AP", re.sub(r"(\d+) 0 R", copia, testo))
    elenco = doc.xref_get_key(pagina, "Annots")[1]
    doc.xref_set_key(pagina, "Annots", (elenco[:-1] if elenco.startswith("[") else "[") + "".join(f" {x} 0 R" for x in campi) + "]")


def _numeri(r):
    return f"[{r.x0:.4f} {r.y0:.4f} {r.x1:.4f} {r.y1:.4f}]"


def _riquadro(doc, xref):
    """Il ritaglio com'e' scritto nel file (PyMuPDF lo darebbe capovolto), anche se lo eredita da un nodo superiore."""
    import pymupdf
    for _ in range(50):
        tipo, v = doc.xref_get_key(xref, "CropBox")
        if tipo == "xref":
            v = doc.xref_object(int(v.split()[0]))
        numeri = re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", v) if tipo in ("array", "xref") else []
        if len(numeri) == 4:
            return pymupdf.Rect(*map(float, numeri)).normalize()
        tipo, v = doc.xref_get_key(xref, "Parent")
        if tipo != "xref":
            return None
        xref = int(v.split()[0])


def _salva(modifica, id_, doc, quante):
    """Il nuovo PDF di partenza, con le ultime pagine descritte per la pagina web."""
    import salva_pdf
    primo = len(doc) - quante
    if len(doc) > 3 * modifica.MAX_PAGINE:
        raise ValueError("Troppe pagine aggiunte: salva il PDF e riaprilo.")
    dati = salva_pdf.salva(doc, garbage=1)               # garbage=1: i numeri degli oggetti, usati dalle modifiche, non cambiano
    doc = salva_pdf.apri(dati, "documento.pdf")
    carico = modifica.file_caricati[id_]
    pagine, pezzi = [], []
    for n in range(primo, len(doc)):
        pagina, suoi = modifica.descrivi(doc, n)
        pagine.append(pagina)
        pezzi += suoi
    carico["pezzi"] = carico.get("pezzi", []) + pezzi
    carico.update(pdf=dati, cambiato=True, caricato=time.time())
    return {"primo": primo, "pagine": pagine, "aspetto": modifica.aspetto(carico["pezzi"])}


def bianca(modifica, id_, pagina):
    """Una pagina vuota, grande come quella indicata."""
    doc = modifica._apri(id_)
    r = modifica._pagina(doc, pagina).rect
    doc = modifica._apri(id_)
    doc.new_page(-1, width=r.width, height=r.height)
    return _salva(modifica, id_, doc, 1)


def altro_pdf(modifica, id_, nome, dati):
    import salva_pdf
    if not nome.lower().endswith(".pdf"):
        raise ValueError(f"«{nome}»: serve un PDF.")
    doc = modifica._apri(id_)
    altro = salva_pdf.apri(dati, nome)
    quante = len(altro)
    if quante > modifica.MAX_PAGINE:
        raise ValueError(f"«{nome}» ha {quante} pagine: qui il massimo è {modifica.MAX_PAGINE}. Dividilo prima con «Pagine».")
    doc.insert_pdf(altro)
    return _salva(modifica, id_, doc, quante)


def ruota(modifica, id_, r):
    """Le pagine indicate girate di 90 gradi (o 180, o 270), con dentro le loro modifiche."""
    import pymupdf
    pagine = [int(modifica._num(n, -1, 1e6, -1)) for n in r.get("pagine") or []]
    giro = int(modifica._num(r.get("giro"), -270, 270, 90))
    doc = modifica._apri(id_)
    if not pagine or giro % 90 or not all(0 <= n < len(doc) for n in pagine):
        raise ValueError("Scegli le pagine da girare.")
    for n in pagine:
        mie = {"oggetti": [c for c in r.get("oggetti") or [] if isinstance(c, dict) and c.get("pagina") == n and not c.get("ripeti")],
               "ritagli": {k: v for k, v in (r.get("ritagli") or {}).items() if str(k) == str(n)}, "immagini": r.get("immagini") or {}}
        if mie["oggetti"] or mie["ritagli"]:
            # i link verso altre pagine si perdono, copiando una pagina sola: li rimetto
            prima = modifica._pagina(modifica._apri(id_), n)
            ritaglio = mie["ritagli"].get(str(n)) or (0, 0)
            cambiati = {c.get("originale") for c in mie["oggetti"] if c.get("tipo") == "link"}
            interni = [x for x in prima.get_links() if x["kind"] == pymupdf.LINK_GOTO and x["xref"] not in cambiati]
            interni += [{"from": pymupdf.Rect(c["rect"]), "page": int(c["vaiA"])} for c in mie["oggetti"]
                        if c.get("tipo") == "link" and not c.get("via") and c.get("vaiA") is not None and 0 <= int(c["vaiA"]) < len(doc)]
            interni = [x for x in interni if x["page"] != n]      # chi porta alla pagina stessa c'e' gia'
            fatto = modifica._costruisci(id_, {**mie, "ordine": [n], "aggiunte": True})[0]
            doc.insert_pdf(fatto, join_duplicates=1)     # i campi dei moduli tengono il loro nome
            nuova = doc[-1]
            for x in interni:
                q = pymupdf.Rect(x["from"]) - (ritaglio[0], ritaglio[1], ritaglio[0], ritaglio[1])
                if q.intersects(nuova.rect):
                    nuova.insert_link({"kind": pymupdf.LINK_GOTO, "page": x["page"], "from": q, "to": pymupdf.Point(0, 0)})
        else:
            modulo = doc.xref_get_key(doc.pdf_catalog(), "AcroForm")
            doc.fullcopy_page(n)
            _rimetti_campi(doc, *modulo)
        nuova = doc[-1]
        nuova.set_rotation((nuova.rotation + giro) % 360)
    return _salva(modifica, id_, doc, len(pagine))


# ---------------------------------------------------------------- quando si crea il PDF

def _tieni(doc, ordine):
    """doc.select, ma i campi dei moduli restano compilabili: PyMuPDF li lascerebbe disegnati e basta."""
    modulo = doc.xref_get_key(doc.pdf_catalog(), "AcroForm")
    doc.select(ordine)
    _rimetti_campi(doc, *modulo)


def _rimetti_campi(doc, tipo, modulo):
    """Riscrive l'elenco dei campi del modulo guardando quelli che ci sono davvero nelle pagine."""
    import pymupdf
    if tipo not in ("xref", "dict"):
        return
    radice = doc.pdf_catalog()
    figli, campi = {}, []
    for p in doc:
        for x in [a[0] for a in p.annot_xrefs() if a[0] and a[1] == pymupdf.PDF_ANNOT_WIDGET]:
            visti = set()
            while x not in visti:
                visti.add(x)
                t, v = doc.xref_get_key(x, "Parent")
                if t != "xref":
                    if x not in campi:
                        campi.append(x)
                    break
                padre = int(v.split()[0])
                if x not in figli.setdefault(padre, []):
                    figli[padre].append(x)
                x = padre
    if not campi:
        return
    elenco = lambda v: "[" + " ".join(f"{x} 0 R" for x in v) + "]"
    for padre, suoi in figli.items():
        prima = [int(x) for x in re.findall(r"(\d+) 0 R", doc.xref_get_key(padre, "Kids")[1] or "")]
        doc.xref_set_key(padre, "Kids", elenco(sorted(suoi, key=lambda x: prima.index(x) if x in prima else len(prima))))
    doc.xref_set_key(radice, "AcroForm", modulo)
    doc.xref_set_key(*((int(modulo.split()[0]), "Fields") if tipo == "xref" else (radice, "AcroForm/Fields")), elenco(campi))


def scegli_pagine(doc, ordine, viene):
    """Tiene solo le pagine dell'ordine. viene = {pagina girata: pagina di prima}: link e segnalibri le seguono."""
    ordine, dove = list(ordine), {}
    for n in ordine:
        prima, visti = n, set()
        while prima is not None and prima not in visti:
            visti.add(prima)
            prima = (viene or {}).get(str(prima))
            prima = int(prima) if isinstance(prima, (int, float)) else None
            if prima is not None and prima not in ordine:
                dove.setdefault(prima, n)
    if not dove:
        _tieni(doc, ordine)
        return
    for n in ordine:
        p = doc[n]
        for x in p.get_links():
            if x["kind"] == 1 and x.get("page") in dove:
                x["page"] = dove[x["page"]]
                p.update_link(x)
    posti, indice = {n: i for i, n in enumerate(ordine)}, []
    for livello, titolo, pagina, meta in doc.get_toc(False):
        n = dove.get(pagina - 1, pagina - 1)
        if pagina > 0 and n not in posti:
            continue
        livello = min(livello, indice[-1][0] + 1 if indice else 1)
        indice.append([livello, titolo, posti[n] + 1 if pagina > 0 else -1] + ([meta] if pagina < 1 else []))
    _tieni(doc, ordine)
    doc.set_toc(indice)


def indirizzo(t):
    """L'indirizzo di un link, completo; None se non e' un sito, un'email o un telefono."""
    t = str(t or "").strip()
    if len(t) > 2000 or re.search(r"[\s<>\"\x00-\x1f]", t):
        return None
    if re.fullmatch(r"[^@/:]+@[^@/:]+\.[^@/:.]+", t):
        return "mailto:" + t
    if re.match(r"(?i)(https?://|mailto:|tel:)[^/]", t):
        return t
    return "https://" + t if re.match(r"(?i)[\w-]+(\.[\w-]+)+(:\d+)?([/?#].*)?$", t) else None


def link_presenti(p):
    """I link gia' nella pagina: x = numero interno, rect, e dove portano (url, vaiA oppure altro, che si puo' solo spostare o togliere)."""
    out = []
    for x in p.get_links():
        r = x["from"]
        if not x.get("xref") or r.is_empty or not r.intersects(p.rect):
            continue
        voce = {"x": x["xref"], "rect": [round(v, 2) for v in r]}
        if x["kind"] == 2 and x.get("uri"):
            voce["url"] = x["uri"]
        elif x["kind"] in (1, 4) and isinstance(x.get("page"), int) and x["page"] >= 0:
            voce["vaiA"] = x["page"]
        else:
            voce["altro"] = str(x.get("file") or x.get("name") or x.get("nameddest") or "un punto del documento")[:200]
        out.append(voce)
    return out


def _sopra(p, via=(), metti=()):
    """Toglie o rimette i link nell'elenco di quello che sta sopra la pagina."""
    doc = p.parent
    tipo, v = doc.xref_get_key(p.xref, "Annots")
    if tipo == "xref":
        v = doc.xref_object(int(v.split()[0]), compressed=True)
    v = v.strip() if tipo in ("xref", "array") else "[]"
    for x in via:
        v = re.sub(rf"(?<!\d){x} 0 R", "", v)
    doc.xref_set_key(p.xref, "Annots", v[:-1] + "".join(f" {x} 0 R" for x in metti) + "]")


def _numeri_link(p):
    import pymupdf
    return [a[0] for a in p.annot_xrefs() if a[0] and a[1] == pymupdf.PDF_ANNOT_LINK]


def zone_link(p):
    """[(numero interno, riquadro)] letti dal file: dopo una modifica l'elenco di PyMuPDF sarebbe ancora quello vecchio."""
    import pymupdf
    out = []
    for x in _numeri_link(p):
        q = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)", p.parent.xref_get_key(x, "Rect")[1] or "")]
        if len(q) == 4:
            out.append((x, (pymupdf.Rect(q).normalize() * p.transformation_matrix).normalize()))
    return out


def ferma_link(p, togli):
    """Esegue «togli» sulla pagina: PyMuPDF cancellerebbe anche i link che tocca."""
    prima = _numeri_link(p)
    togli()
    ora = _numeri_link(p)
    if persi := [x for x in prima if x not in ora]:
        _sopra(p, metti=persi)


def togli_link(p, quali):
    """Toglie i link il cui riquadro soddisfa «quali»."""
    if via := [x for x, r in zone_link(p) if quali(r)]:
        _sopra(p, via=via)


def _sposta_link(p, x, r):
    p.parent.xref_set_key(x, "Rect", _numeri((r * ~p.transformation_matrix).normalize()))
    p.parent.xref_set_key(x, "QuadPoints", "null")


def metti_link(modifica, doc, link, posti):
    """I link nuovi, e quelli del documento cambiati («originale» = numero interno; «nuovo» se portano da un'altra parte)."""
    import pymupdf
    for c in link:
        n = c["pagina"]
        if not 0 <= n < len(doc):
            continue
        p, r = modifica._pagina(doc, n), modifica._rettangolo(c)
        if c.get("originale") is not None:
            x = c["originale"] if c["originale"] in _numeri_link(p) else None
            if x and (c.get("via") or c.get("nuovo")):
                _sopra(p, via=[x])
            elif x:
                _sposta_link(p, x, r)
            if c.get("via") or not c.get("nuovo"):
                continue
        if c.get("vaiA") is not None:
            meta = posti.get(int(modifica._num(c["vaiA"], -1, 1e6, -1)))
            if meta is not None:                         # la pagina a cui portava puo' essere stata tolta
                p.insert_link({"kind": pymupdf.LINK_GOTO, "page": meta, "from": r, "to": pymupdf.Point(0, 0)})
        elif (dove := indirizzo(c.get("url"))) is not None:
            p.insert_link({"kind": pymupdf.LINK_URI, "uri": dove, "from": r})
        else:
            raise ValueError(f"Pagina {n + 1}: l'indirizzo del link non è valido. Scrivilo così: https://www.esempio.it")


def forma(modifica, p, c):
    """Riquadri, ellissi, linee e frecce (stessa freccia di disegnoLinea in modifica.html)."""
    spesso, colore = modifica._num(c.get("spessore"), 0, 30, 1), modifica._colore(c.get("colore"))
    if c["tipo"] != "linea":
        r = modifica._rettangolo(c)
        pieno = modifica._colore(c.get("riempi"), None)
        if spesso or pieno:
            (p.draw_rect if c["tipo"] == "riquadro" else p.draw_oval)(r, color=colore if spesso else None, fill=pieno, width=spesso)
        return
    import pymupdf
    # una linea orizzontale o verticale ha il rettangolo schiacciato: _rettangolo lo rifiuterebbe
    r = pymupdf.Rect(*(modifica._num(v, -1e5, 1e5, 0) for v in (list(c.get("rect") or []) + [0] * 4)[:4]))
    a, b = (pymupdf.Point(r.x0 + modifica._num(x, 0, 1, 0) * r.width, r.y0 + modifica._num(y, 0, 1, 0) * r.height) for x, y in c["punti"][:2])
    spesso, punta = max(.1, spesso), int(modifica._num(c.get("punta"), 0, 2, 0))
    lungo = abs(b - a)
    if lungo < .1:
        return
    verso = (b - a) / lungo
    testa = min(max(7, 4.5 * spesso), lungo * (.45 if punta == 2 else .9))
    largo, s = pymupdf.Point(-verso.y, verso.x) * (testa * .42), p.new_shape()
    da = a + verso * (testa * .8) if punta == 2 else a
    fino = b - verso * (testa * .8) if punta else b
    s.draw_line(da, fino)
    s.finish(color=colore, width=spesso, lineCap=0 if punta else 1, closePath=False)
    for cima, segno in ((b, -1), (a, 1))[:punta]:
        base = cima + verso * (testa * segno)
        s.draw_polyline([cima, base + largo, base - largo])
        s.finish(color=None, fill=colore, width=0, closePath=True)
    s.commit()


def segno(modifica, p, c):
    """Sottolineato, barrato e note: annotazioni vere, che ogni lettore di PDF mostra e sa togliere."""
    r = modifica._rettangolo(c)
    if c["tipo"] == "nota":
        a = p.add_text_annot(r.tl, str(c.get("testo") or "")[:5000], icon="Note")
    else:
        a = (p.add_underline_annot if c.get("come") == "sotto" else p.add_strikeout_annot)(r)
    a.set_colors(stroke=modifica._colore(c.get("colore"), (1, .8, .1) if c["tipo"] == "nota" else (.85, .1, .1)))
    a.update()


CAMPI = {"titolo": "title", "autore": "author", "argomento": "subject", "parole": "keywords"}


def proprieta(doc):
    return {k: (doc.metadata or {}).get(v) or "" for k, v in CAMPI.items()}


def metti_proprieta(doc, nuove):
    doc.set_metadata({**{k: v for k, v in (doc.metadata or {}).items() if k not in ("format", "encryption")},
                      **{v: str(nuove.get(k) or "").strip()[:1000] for k, v in CAMPI.items()}})
    doc.del_xml_metadata()                                # c'e' una seconda copia delle proprieta', che direbbe ancora le vecchie


def proteggi(dati, p):
    """Il PDF chiuso con una password (AES a 256 bit). p = {password, stampa, copia, modifica}."""
    import pymupdf
    parola = str(p.get("password") or "")
    if not 4 <= len(parola) <= 32 or len(parola.encode()) > 40:
        raise ValueError("La password deve avere da 4 a 32 caratteri.")
    permessi = pymupdf.PDF_PERM_ACCESSIBILITY
    if p.get("stampa"):
        permessi |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if p.get("copia"):
        permessi |= pymupdf.PDF_PERM_COPY
    if p.get("modifica"):
        permessi |= pymupdf.PDF_PERM_MODIFY | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM | pymupdf.PDF_PERM_ASSEMBLE
    libero = all(p.get(k) for k in ("stampa", "copia", "modifica"))
    with pymupdf.open(stream=dati, filetype="pdf") as d:
        # con dei divieti serve una seconda password, diversa: nessuno la sa, quindi il PDF si riapre ma i divieti restano
        fuori = d.tobytes(garbage=1, deflate=True, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=parola,
                          owner_pw=parola if libero else secrets.token_urlsafe(24), permissions=permessi)
    with pymupdf.open(stream=fuori, filetype="pdf") as d:
        if not d.needs_pass or not d.authenticate(parola):
            raise ValueError("Con questa password il PDF non si riaprirebbe: provane un'altra, senza simboli strani.")
    return fuori
