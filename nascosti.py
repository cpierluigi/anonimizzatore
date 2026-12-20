"""I posti dove un dato resta anche se sulla pagina non si vede piu'. Usato da documenti.py (Anonimizza).

PDF:  titoli dei segnalibri, indirizzi dei link, nomi dei livelli, descrizioni e nomi dei campi, testo alternativo
      delle figure... Non si inseguono uno per uno: si rileggono TUTTE le scritte di TUTTI gli oggetti del file.
      In piu': livelli spenti, testo fuori dal ritaglio della pagina, miniature, copie XFA dei moduli.
Word: testo alternativo, controlli, segnalibri, proprieta', grafici e SmartArt, revisioni, variabili: tutte le parti .xml.

Le funzioni che cambiano il file e quelle che lo ricontrollano passano dagli stessi giri (_stringhe, _giro_docx):
quello che si sa pulire si sa anche ritrovare.
"""
import hashlib
import io
import re
import zipfile
from urllib.parse import unquote

import spezza_testo


def _in_indirizzo(testo, indirizzo):
    """Il dato in un indirizzo web o in un nome senza spazi: «Mario Rossi» vale anche mario.rossi, Mario_Rossi, mario%20rossi."""
    liscio = lambda s: " " + " ".join(re.split(r"[\W_]+", s.lower())).strip() + " "
    return len(liscio(testo)) > 3 and liscio(testo) in liscio(unquote(indirizzo))


# ------------------------------------------------------------------ PDF
# scritte tecniche: cambiarle rovinerebbe il file (caratteri, date, firme, identificativi)
_TECNICHE = {b"DA", b"DS", b"ID", b"M", b"ModDate", b"CreationDate", b"Registry", b"Ordering", b"CharSet", b"FontFamily",
             b"Cert", b"O", b"U", b"OE", b"UE", b"Perms", b"Panose", b"CheckSum"}
_DOVE = {b"Title": "nel titolo di un segnalibro", b"URI": "nell'indirizzo di un collegamento", b"Name": "nel nome di un livello",
         b"TU": "nella descrizione di un campo", b"T": "nel nome di un campo o di un commento", b"Contents": "in un commento",
         b"V": "in un campo del modulo", b"DV": "in un campo del modulo", b"Opt": "nelle scelte di un campo",
         b"Alt": "nel testo alternativo di una figura", b"ActualText": "nel testo alternativo di una figura"}
_PDFDOC = dict(zip(range(0x80, 0x9F), "•†‡…—–ƒ⁄‹›−‰„“”‘’‚™ﬁﬂŁŒŠŸŽıłœšž")) | {0xA0: "€"}


def _leggi(b):
    if b[:2] == b"\xfe\xff":
        return b[2:].decode("utf-16-be", "ignore")
    if b[:2] == b"\xff\xfe":
        return b[2:].decode("utf-16-le", "ignore")
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "ignore")
    return b.decode("latin-1").translate(_PDFDOC)


def _scrivi(t):
    b = t.encode("ascii") if t.isascii() else b"\xfe\xff" + t.encode("utf-16-be")
    return b"<" + b.hex().encode() + b">"


def _stringhe(o, solo_dizionari=False):
    """(chiave, testo, inizio, fine) di ogni scritta di un oggetto PDF. solo_dizionari: in un flusso di pagina
    conta solo quello che sta dentro << >> (le proprieta' del testo), non le lettere da disegnare."""
    pila = []                                   # per ogni << >>: [chiave, tocca a una chiave, quante [ aperte, colori Indexed]
    for tipo, val, a, b in spezza_testo._gettoni(o):
        cima = pila[-1] if pila else None
        if tipo == "<<":
            pila.append([None, True, 0, False])
            continue
        if tipo == ">>":
            if pila:
                pila.pop()
            if pila and not pila[-1][2]:
                pila[-1][1] = True
            continue
        if tipo == "str":
            chiave = cima[0] if cima else None
            if chiave not in _TECNICHE and not (cima and cima[3]) and (cima or not solo_dizionari):
                yield chiave, _leggi(val), a, b
        if not cima:
            continue
        if tipo == "[":
            cima[2] += 1
        elif tipo == "]":
            cima[2] = max(0, cima[2] - 1)
            if not cima[2]:
                cima[1], cima[3] = True, False
        elif cima[2]:
            cima[3] = cima[3] or (tipo == "name" and val == b"Indexed")
        elif tipo == "name" and cima[1]:
            cima[0], cima[1] = val, False
        else:
            cima[1] = True


def _oggetti(doc):
    """(numero, codice, e' un flusso di pagina) di ogni pezzo del PDF che contiene scritte."""
    pagine = {x for p in doc for x in p.get_contents()}
    for x in range(1, doc.xref_length()):
        try:
            o = doc.xref_object(x, compressed=True, ascii=True).encode("latin-1", "replace")
        except Exception:
            continue
        if b"/ByteRange" not in o and (b"(" in o or re.search(rb"<[0-9A-Fa-f]", o)):
            yield x, o, False
        if x in pagine or (doc.xref_is_stream(x) and re.search(rb"/Subtype\s*/Form\b", o)):
            s = doc.xref_stream(x) or b""
            if b"<<" in s:
                yield x, s, True


def _gira_pdf(doc):
    for x, o, flusso in _oggetti(doc):
        try:
            yield x, o, flusso, list(_stringhe(o, flusso))
        except Exception:                       # flusso scritto male: non si riesce a leggere
            continue


def _colpito(chiave, testo, elementi, rx):
    if chiave == b"URI":
        return any(_in_indirizzo(e["testo"], testo) for e in elementi)
    if chiave in (b"RC", b"RV"):                # testo con i grassetti: il dato puo' essere spezzato dai tag
        testo = re.sub(r"<[^>]*>", "", testo)
    return bool(rx.search(" ".join(testo.split())))


def _tutti(elementi):
    import documenti
    return re.compile("|".join(documenti._trova_re(e["testo"]).pattern for e in elementi) or r"(?!)", re.I)


def pulisci_pdf(doc, elementi, usati):
    """Ultimo passo prima di salvare: sostituisce i dati in ogni scritta interna e toglie le copie della pagina."""
    import documenti
    el = [dict(e, sostituto=e.get("sostituto") or "[...]") for e in elementi]
    for x in range(1, doc.xref_length()):
        try:
            chiavi = doc.xref_get_keys(x)
        except Exception:
            continue
        # metadati delle singole immagini, dati privati dei programmi, miniatura della pagina com'era, modulo in copia XFA
        for k in ("Metadata", "PieceInfo", "Thumb", "XFA"):
            if k in chiavi:
                doc.xref_set_key(x, k, "null")
        if "AcroForm" in chiavi and doc.xref_get_key(x, "AcroForm/XFA")[0] != "null":
            doc.xref_set_key(x, "AcroForm/XFA", "null")
    if not el:
        return
    rx = _tutti(el)
    for x, o, flusso, scritte in list(_gira_pdf(doc)):
        nuovo, fine = [], 0
        for chiave, testo, a, b in scritte:
            if not _colpito(chiave, testo, el, rx):
                continue
            if chiave in (b"URI", b"RC", b"RV"):
                t = ""
                for e in el:
                    if _in_indirizzo(e["testo"], re.sub(r"<[^>]*>", "", testo)):
                        set.add(usati, e["testo"])
            else:
                suoi = documenti._Usati()
                t = documenti._sostituisci(testo, el, suoi)
                usati.update(suoi)
            nuovo += [o[fine:a], _scrivi(t)]
            fine = b
        if nuovo:
            nuovo = b"".join(nuovo) + o[fine:]
            if flusso:
                doc.update_stream(x, nuovo)
            else:
                doc.update_object(x, nuovo.decode("latin-1"))


def togli_link(doc, elementi):
    """Via i link (la zona cliccabile) che portano a un indirizzo con dentro un dato."""
    for p in doc:
        for k in p.get_links():
            if any(_in_indirizzo(e["testo"], k.get("uri") or k.get("file") or "") for e in elementi):
                p.delete_link(k)


def cerca_pdf(doc, elementi):
    """[(dato, dove)] dei dati che si leggono ancora nelle parti interne."""
    import documenti
    if not elementi:
        return []
    rx, trovati = _tutti(elementi), []
    for _, _, _, scritte in _gira_pdf(doc):
        for chiave, testo, _, _ in scritte:
            if _colpito(chiave, testo, elementi, rx):
                for e in elementi:
                    if _colpito(chiave, testo, [e], documenti._trova_re(e["testo"])):
                        trovati.append((e, _DOVE.get(chiave, "in una parte nascosta del PDF")))
    return trovati


def accendi_livelli(doc):
    """Rende leggibile anche quello che sta sui livelli spenti. Restituisce com'erano, per rimetterli prima di salvare."""
    cat = doc.pdf_catalog()
    tipo, valore = doc.xref_get_key(cat, "OCProperties")
    if tipo == "null":
        return None
    doc.xref_set_key(cat, "OCProperties", "null")
    return valore


def rimetti_livelli(doc, valore):
    if valore:
        doc.xref_set_key(doc.pdf_catalog(), "OCProperties", valore)


def livelli_spenti(dati):
    """Ci sono livelli spenti? Su una copia a parte: dopo get_ocgs MuPDF si ricorda quali sono spenti e accendi_livelli non basta."""
    import pymupdf
    with pymupdf.open(stream=dati, filetype="pdf") as doc:
        return any(not g["on"] for g in (doc.get_ocgs() or {}).values())


def togli_fuori_pagina(pagina):
    """Toglie le lettere che stanno fuori dalla parte visibile (PDF ritagliati): non si vedono ma nel file ci sono.
    Le immagini che sporgono molto perdono i pixel nascosti. Va chiamata dopo spezza_testo.prepara_pagina."""
    import pymupdf
    visibile = pagina.rect * pagina.derotation_matrix
    visibile.normalize()
    fuori = []
    tutto = pagina.get_text("rawdict", clip=pymupdf.INFINITE_RECT(), flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP)
    for blocco in tutto["blocks"]:
        for riga in blocco.get("lines", ()):
            tratto = None
            for c in (c for s in riga["spans"] for c in s["chars"]):
                r = pymupdf.Rect(c["bbox"])
                if r.is_empty or r.intersects(visibile):
                    tratto = None
                elif tratto is None:
                    tratto = pymupdf.Rect(r)
                    fuori.append(tratto)
                else:
                    tratto |= r                 # Rect si allarga sul posto: e' gia' nell'elenco
                    fuori[-1] = tratto
    if fuori:
        for r in fuori:
            pagina.add_redact_annot(r, fill=False, cross_out=False)
        pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    sporge = False
    for i in pagina.get_image_info():
        r = pymupdf.Rect(i["bbox"])
        if r.width > 0 and r.height > 0 and abs(r & visibile) < .9 * abs(r):
            sporge = True
    if sporge:
        m = 20000
        for r in ((-m, -m, m, visibile.y0), (-m, visibile.y1, m, m), (-m, -m, visibile.x0, m), (visibile.x1, -m, m, m)):
            pagina.add_redact_annot(pymupdf.Rect(r), fill=False, cross_out=False)
        pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                text=pymupdf.PDF_REDACT_TEXT_NONE)


def togli_sotto(doc, pagina, zone):
    """Sotto una zona coperta a mano non resta niente: ne' il campo compilato, ne' il commento, ne' il link."""
    import pymupdf
    import pulisci
    tocca = lambda r: any(pymupdf.Rect(r).intersects(z) for z in zone)
    for a in list(pagina.annots() or []):
        if tocca(a.rect):
            pagina.delete_annot(a)
    for k in pagina.get_links():
        if tocca(k["from"] * pagina.derotation_matrix):
            pagina.delete_link(k)
    campi = {pulisci._campo(doc, w.xref) for w in pagina.widgets() or [] if tocca(w.rect)}
    if not campi:
        return
    for p in doc:                               # lo stesso campo puo' ripetersi altrove: ha lo stesso valore, si svuota
        for w in list(p.widgets() or []):
            if pulisci._campo(doc, w.xref) in campi and not (p.number == pagina.number and tocca(w.rect)):
                w.field_value = False if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON) else ""
                w.update()
    for c in campi:
        for k in ("V", "DV", "RV", "I"):
            doc.xref_set_key(c, k, "null")
    while True:                                 # uno alla volta: dopo ogni cancellazione l'elenco va riletto
        w = next((w for w in pagina.widgets() or [] if tocca(w.rect)), None)
        if w is None:
            break
        pagina.delete_widget(w)


def testi_pdf(doc):
    """[(pagina, testo)] fuori dal contenuto delle pagine, per l'ANALISI: commenti, campi, link, segnalibri."""
    out = []
    for n, p in enumerate(doc, 1):
        for a in p.annots() or []:
            out += [(n, (a.info or {}).get(k) or "") for k in ("content", "title", "subject")]
        for w in p.widgets() or []:
            out += [(n, v) for v in (w.field_value, w.field_label) if isinstance(v, str)]
        out += [(n, re.sub(r"^mailto:", "", unquote(k.get("uri") or ""), flags=re.I).split("?")[0])
                for k in p.get_links() if (k.get("uri") or "").lower().startswith("mailto:")]
    out += [(max(1, pag), titolo) for _, titolo, pag, *_ in doc.get_toc()]
    out += [(1, g["name"]) for g in (doc.get_ocgs() or {}).values()]
    return [(n, t) for n, t in out if t.strip()]


# ------------------------------------------------------------------ Word (.docx)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_XML = re.compile(r"^(word|docProps|customXml)/.*\.xml$")
_ATTRIBUTI = {"descr", "title", "name", "tooltip", "instr", "alt", "displayText", "string"}
_VALORI = {"alias", "tag", "docVar", "listEntry", "statusText", "helpText", "title"}     # elementi il cui testo e' in w:val
_FIGURE = re.compile(r"^word/(diagrams/data|charts/chart)\d*\.xml$")


def _locale(nome):
    return nome.rsplit("}", 1)[-1] if isinstance(nome, str) else ""


def _in(el, tag):
    el = el.getparent()
    while el is not None:
        if el.tag == tag:
            return el
        el = el.getparent()
    return None


def _catene(radice):
    """Elenchi di elementi di testo che, letti di fila, formano una frase: il dato puo' essere spezzato tra piu' pezzi.
    Il testo normale dei paragrafi Word lo tratta documenti.py; qui: testo prima delle revisioni, solo testo cancellato,
    codici dei campi, e i paragrafi di SmartArt e grafici."""
    for p in radice.iter(_W + "p"):
        originale, cancellato, codici = [], [], []
        for el in p.iter(_W + "t", _W + "delText", _W + "instrText", _W + "delInstrText"):
            if _in(el, _W + "p") is not p:
                continue
            nome = _locale(el.tag)
            if nome in ("instrText", "delInstrText"):
                codici.append(el)
                continue
            if nome == "delText":
                cancellato.append(el)
            if _in(el, _W + "ins") is None or nome == "delText":
                originale.append(el)
        if cancellato:
            yield "nel testo com'era prima delle revisioni", originale
            yield "in una revisione (testo cancellato)", cancellato
        if codici:
            yield "nel codice di un campo", codici
    for p in radice.iter(_A + "p"):
        pezzi = list(p.iter(_A + "t"))
        if pezzi:
            yield "in un grafico o in uno schema", pezzi


def _singoli(radice, parte):
    """(dove, elemento, attributo o None, e' un nome senza spazi): scritte che stanno in un posto solo."""
    visti = {_W + x for x in ("t", "delText", "instrText", "delInstrText")} | {_A + "t"}
    for el in radice.iter():
        if not isinstance(el.tag, str):
            continue
        nome = _locale(el.tag)
        if el.tag not in visti and (el.text or "").strip() and not re.fullmatch(r"[\d\s.,:TZ+-]+", el.text):
            yield ("nelle proprietà del documento" if parte.startswith("docProps/") else "in una parte nascosta del Word"), el, None, False
        for k in el.attrib:
            if nome in ("bookmarkStart", "hyperlink") and _locale(k) in ("name", "anchor"):
                yield "nel nome di un segnalibro", el, k, True
            elif _locale(k) in _ATTRIBUTI or (nome in _VALORI and _locale(k) == "val"):
                yield ("nel testo alternativo di una figura" if _locale(k) in ("descr", "title", "alt") else "in una parte nascosta del Word"), el, k, False


def _testo_catena(pezzi):
    return "".join(e.text or "" for e in pezzi)


def pulisci_parte(radice, parte, elementi, usati):
    """Una parte .xml del Word: cambia i dati nelle scritte che documenti.py non tocca."""
    import documenti
    for _, pezzi in _catene(radice):
        inizi, pos = [], 0
        for e in pezzi:
            inizi.append(pos)
            pos += len(e.text or "")
        for a, b, sost in reversed(documenti._tratti(_testo_catena(pezzi), elementi, usati)):      # dal fondo: le posizioni prima restano giuste
            for e, da, al in zip(pezzi, inizi, inizi[1:] + [pos]):
                if da < b and al > a:
                    t = e.text or ""
                    e.text = t[:max(a - da, 0)] + (sost if da <= a else "") + t[min(b, al) - da:]
                    if e.tag.startswith(_W):
                        e.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for _, el, k, nome_unito in _singoli(radice, parte):
        v = el.get(k) if k else el.text
        if nome_unito:
            colpiti = [e["testo"] for e in elementi if _in_indirizzo(e["testo"], v)]
            if colpiti:
                for t in colpiti:
                    set.add(usati, t)
                el.set(k, "S_" + hashlib.sha256(v.encode()).hexdigest()[:10])
            continue
        nuovo = documenti._sostituisci(v, elementi, usati)
        if nuovo != v:
            if k:
                el.set(k, nuovo)
            else:
                el.text = nuovo


def pulisci_rels(radice, elementi, usati):
    """Indirizzi dei link (mailto:..., pagine personali, percorsi del modello) e miniatura della prima pagina."""
    for rel in list(radice):
        if (rel.get("Type") or "").endswith("/thumbnail"):
            radice.remove(rel)
        elif rel.get("TargetMode") == "External":
            for e in elementi:
                if _in_indirizzo(e["testo"], rel.get("Target") or ""):
                    set.add(usati, e["testo"])
                    rel.set("Target", "#")


def testi_docx(dati):
    """[(dove, testo, e' un indirizzo)] di tutto quello che nel Word non e' il testo normale."""
    from lxml import etree
    out = []
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        for n in z.namelist():
            if _XML.match(n):
                radice = etree.fromstring(z.read(n))
                out += [(dove, _testo_catena(p), False) for dove, p in _catene(radice)]
                out += [(dove, el.get(k) if k else el.text, unito) for dove, el, k, unito in _singoli(radice, n)]
            elif n.endswith(".rels"):
                out += [("nell'indirizzo di un collegamento", unquote(r.get("Target") or ""), True)
                        for r in etree.fromstring(z.read(n)) if r.get("TargetMode") == "External"]
    return [x for x in out if (x[1] or "").strip()]


def testi_figure(z):
    """Le scritte di SmartArt e grafici: si vedono nel documento, quindi vanno analizzate come il testo."""
    from lxml import etree
    righe = []
    for n in sorted(z.namelist()):
        if _FIGURE.match(n):
            radice = etree.fromstring(z.read(n))
            righe += [_testo_catena(list(p.iter(_A + "t"))) for p in radice.iter(_A + "p")]
            righe += [v.text or "" for c in radice.iter() if _locale(c.tag) == "strCache" for v in c.iter() if _locale(v.tag) == "v"]
    return [r for r in righe if r.strip()]


def cerca_docx(dati, elementi):
    import documenti
    trovati = []
    if elementi:
        rx = _tutti(elementi)
        for dove, testo, unito in testi_docx(dati):
            liscio = " ".join(testo.split())
            if unito or rx.search(liscio):
                for e in elementi:
                    if _in_indirizzo(e["testo"], testo) if unito else documenti._trova_re(e["testo"]).search(liscio):
                        trovati.append((e, dove))
    return trovati
