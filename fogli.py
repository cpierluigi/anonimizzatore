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
    doc, xref = p.parent, p.xref
    foglio, ritaglio = p.mediabox, _riquadro(doc, xref)
    if ritaglio is None or all(abs(x - y) < .01 for x, y in zip(ritaglio, foglio)):
        p.remove_rotation()
        return p
    doc.xref_set_key(xref, "CropBox", _numeri(foglio))
    p = doc.reload_page(p)
    q = (ritaglio & foglio) * ~p.remove_rotation()       # restituisce l'inverso del giro dato al contenuto
    doc.xref_set_key(xref, "CropBox", _numeri(q))
    return doc.reload_page(p)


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
    if any(True for n in pagine for _ in doc[n].widgets() or []):
        raise ValueError("Questa pagina ha i campi di un modulo: girala con «Pagine», nel menu in alto.")
    for n in pagine:
        mie = {"oggetti": [c for c in r.get("oggetti") or [] if isinstance(c, dict) and c.get("pagina") == n and not c.get("ripeti")],
               "ritagli": {k: v for k, v in (r.get("ritagli") or {}).items() if str(k) == str(n)}, "immagini": r.get("immagini") or {}}
        if mie["oggetti"] or mie["ritagli"]:
            # i link verso altre pagine si perdono, copiando una pagina sola: li rimetto
            prima = modifica._pagina(modifica._apri(id_), n)
            ritaglio = mie["ritagli"].get(str(n)) or (0, 0)
            interni = [x for x in prima.get_links() if x["kind"] == pymupdf.LINK_GOTO]
            interni += [{"from": pymupdf.Rect(c["rect"]), "page": int(c["vaiA"])} for c in mie["oggetti"]
                        if c.get("tipo") == "link" and c.get("vaiA") is not None and 0 <= int(c["vaiA"]) < len(doc)]
            fatto = modifica._costruisci(id_, {**mie, "ordine": [n], "aggiunte": True})[0]
            doc.insert_pdf(fatto)
            nuova = doc[-1]
            for x in interni:
                q = pymupdf.Rect(x["from"]) - (ritaglio[0], ritaglio[1], ritaglio[0], ritaglio[1])
                if q.intersects(nuova.rect):
                    nuova.insert_link({"kind": pymupdf.LINK_GOTO, "page": x["page"], "from": q, "to": pymupdf.Point(0, 0)})
        else:
            doc.fullcopy_page(n)
        nuova = doc[-1]
        nuova.set_rotation((nuova.rotation + giro) % 360)
    return _salva(modifica, id_, doc, len(pagine))


# ---------------------------------------------------------------- quando si crea il PDF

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
        doc.select(ordine)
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
    doc.select(ordine)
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


def metti_link(modifica, doc, link, posti):
    import pymupdf
    for c in link:
        n = c["pagina"]
        if not 0 <= n < len(doc):
            continue
        p, r = modifica._pagina(doc, n), modifica._rettangolo(c)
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
