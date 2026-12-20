"""Dati nascosti: trova e toglie autore, programma, commenti, revisioni, allegati e script
da PDF e Word (.docx), senza toccare il contenuto visibile. Tutto su questo PC."""
import io
import re
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CAMPI_PDF = {"author": "Autore", "creator": "Programma usato per scriverlo", "producer": "Programma che ha creato il PDF",
             "title": "Titolo", "subject": "Oggetto", "keywords": "Parole chiave",
             "creationDate": "Data di creazione", "modDate": "Data di modifica", "trapped": "Altro"}
ANNOT_COMMENTI = {"Text", "FreeText", "Highlight", "Underline", "StrikeOut", "Squiggly", "Ink", "Square", "Circle",
                  "Line", "Polygon", "PolyLine", "Stamp", "Caret", "FileAttachment", "Sound", "Popup", "Redact"}


def _breve(v, n=60):
    v = str(v).strip()
    return v if len(v) <= n else v[:n] + "…"


# ------------------------------------------------------------------ PDF
def _analizza_pdf(dati):
    import pymupdf
    import salva_pdf
    doc = salva_pdf.apri(dati)
    trovati = []
    for k, v in (doc.metadata or {}).items():
        if v and k in CAMPI_PDF:
            trovati.append({"cosa": CAMPI_PDF[k], "valore": _breve(v)})
    xml = doc.get_xml_metadata()
    if xml and xml.strip():
        trovati.append({"cosa": "Metadati XMP (scheda nascosta con autore, programma, date…)", "valore": f"{len(xml)} caratteri"})
    commenti = sum(1 for p in doc for a in p.annots() if a.type[1] in ANNOT_COMMENTI)
    if commenti:
        trovati.append({"cosa": "Commenti, note ed evidenziazioni", "valore": str(commenti)})
    if doc.embfile_count():
        trovati.append({"cosa": "File allegati dentro il PDF", "valore": ", ".join(doc.embfile_names()[:5])})
    # campi del modulo GIA' compilati: si vedono, ma spesso contengono nomi e dati (il valore non lo mostro)
    compilati = _campi_compilati(doc)
    if compilati:
        trovati.append({"cosa": "Campi del modulo compilati (si possono svuotare)",
                        "valore": f"{len(compilati)}: " + _breve(", ".join(compilati))})
    js = 0
    for x in range(1, doc.xref_length()):
        try:
            if doc.xref_get_key(x, "S")[1] == "/JavaScript" or doc.xref_get_key(x, "JS")[0] != "null":
                js += 1
        except Exception:
            pass
    if js:
        trovati.append({"cosa": "Script (JavaScript)", "valore": str(js)})
    nascosto = sum(1 for p in doc if "3 Tr" in p.read_contents().decode("latin-1", "ignore"))
    info = {"pagine": len(doc), "testo_invisibile": nascosto}
    doc.close()
    return trovati, info


def _campi_compilati(doc):
    """Nomi dei campi del modulo che hanno un valore (o un valore predefinito)."""
    import pymupdf
    nomi = []
    for p in doc:
        for w in p.widgets() or []:
            v = w.field_value
            spunta = w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON)
            pieno = v is True or (isinstance(v, str) and bool(v.strip()) and not (spunta and v == "Off"))
            try:
                pieno = pieno or doc.xref_get_key(_campo(doc, w.xref), "DV")[0] == "string"
            except Exception:
                pass
            if pieno and w.field_name not in nomi:
                nomi.append(w.field_name or "senza nome")
    return nomi


def _campo(doc, xref):
    """Il dizionario del CAMPO (quello con il nome /T): il valore /V sta li', non sempre nel riquadro."""
    for _ in range(20):
        if doc.xref_get_key(xref, "T")[0] != "null" or doc.xref_get_key(xref, "Parent")[0] != "xref":
            break
        xref = int(doc.xref_get_key(xref, "Parent")[1].split()[0])
    return xref


def _svuota_campi(doc):
    import pymupdf
    testo = (pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX)
    spunte = (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON)
    for p in doc:
        for w in list(p.widgets() or []):
            if w.field_type in testo + spunte:
                c = _campo(doc, w.xref)
                doc.xref_set_key(c, "V", "()" if w.field_type in testo else "/Off")
                doc.xref_set_key(c, "DV", "null")
        for w in list(p.widgets() or []):        # ridisegno i riquadri, ora vuoti
            try:
                if w.field_type in testo:
                    w.field_value = ""
                elif w.field_type in spunte:
                    w.field_value = False
                else:
                    continue
                w.update()
            except Exception:
                pass


def _pulisci_pdf(dati, svuota_campi=False):
    import pymupdf
    import salva_pdf
    doc = salva_pdf.apri(dati)
    # commenti: li tolgo uno per uno (i link e i campi dei moduli restano)
    for p in doc:
        for a in list(p.annots()):
            if a.type[1] in ANNOT_COMMENTI:
                p.delete_annot(a)
    # hidden_text=False: il testo invisibile dei PDF scansionati (OCR) serve per cercare e copiare
    doc.scrub(attached_files=True, clean_pages=False, embedded_files=True, hidden_text=False, javascript=True,
              metadata=True, redactions=False, remove_links=False, reset_fields=False, reset_responses=True,
              thumbnails=True, xml_metadata=True)
    if svuota_campi:
        _svuota_campi(doc)
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    import salva_pdf                # salvataggio in due passi (vedi salva_pdf.py)
    out = salva_pdf.salva(doc, clean=True)
    doc.close()
    return out


# ------------------------------------------------------------------ Word
def _xml_parti(z):
    return [n for n in z.namelist() if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml", n)]


def _analizza_docx(dati):
    import docx
    trovati = []
    cp = docx.Document(io.BytesIO(dati)).core_properties
    for nome, val in (("Autore", cp.author), ("Ultima modifica di", cp.last_modified_by), ("Titolo", cp.title),
                      ("Oggetto", cp.subject), ("Parole chiave", cp.keywords), ("Commenti nelle proprietà", cp.comments),
                      ("Categoria", cp.category), ("Stato", cp.content_status),
                      ("Identificatore", cp.identifier), ("Versione", cp.version)):
        if val:
            trovati.append({"cosa": nome, "valore": _breve(val)})
    if cp.revision and cp.revision > 1:
        trovati.append({"cosa": "Numero di revisione (quante volte è stato salvato)", "valore": str(cp.revision)})
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nomi = z.namelist()
        if "word/comments.xml" in nomi:
            n = len(re.findall(rb"<w:comment ", z.read("word/comments.xml")))
            if n:
                trovati.append({"cosa": "Commenti a margine", "valore": str(n)})
        ins = dele = 0
        for parte in _xml_parti(z):
            x = z.read(parte)
            ins += len(re.findall(rb"<w:(ins|moveTo) ", x)); dele += len(re.findall(rb"<w:(del|moveFrom) ", x))
        if ins or dele:
            trovati.append({"cosa": "Revisioni non accettate (testo aggiunto / cancellato ma ancora dentro)",
                            "valore": f"{ins} aggiunte, {dele} cancellazioni"})
        if "docProps/app.xml" in nomi:
            app = z.read("docProps/app.xml").decode("utf-8", "ignore")
            for tag, nome in (("Company", "Scuola / azienda"), ("Manager", "Responsabile"), ("Template", "Modello")):
                m = re.search(rf"<{tag}>([^<]+)</{tag}>", app)
                if m and m.group(1).strip() and m.group(1) != "Normal.dotm":
                    trovati.append({"cosa": nome, "valore": _breve(m.group(1))})
        if "docProps/custom.xml" in nomi and b"<property " in z.read("docProps/custom.xml"):
            trovati.append({"cosa": "Proprietà personalizzate", "valore": str(z.read("docProps/custom.xml").count(b"<property "))})
        allegati = [n for n in nomi if n.startswith("word/embeddings/")]
        if allegati:
            trovati.append({"cosa": "Oggetti incorporati (altri file dentro il Word)", "valore": str(len(allegati))})
        nascosto = sum(len(re.findall(rb"<w:vanish/>", z.read(p))) for p in _xml_parti(z))
    return trovati, {"testo_invisibile": nascosto}


def _accetta_revisioni(xml):
    """Accetta tutte le revisioni: il testo aggiunto resta, quello cancellato sparisce davvero."""
    from lxml import etree
    radice = etree.fromstring(xml)
    q = lambda t: f"{{{W}}}{t}"
    for tag in ("del", "moveFrom"):
        for el in list(radice.iter(q(tag))):
            if el.getparent() is not None:
                el.getparent().remove(el)
    for tag in ("ins", "moveTo"):
        for el in list(radice.iter(q(tag))):
            padre = el.getparent()
            if padre is None:
                continue
            i = padre.index(el)
            for figlio in list(el):
                padre.insert(i, figlio); i += 1
            padre.remove(el)
    for tag in ("rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "trPrChange", "tcPrChange", "numberingChange",
                "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd",
                "commentRangeStart", "commentRangeEnd", "commentReference"):
        for el in list(radice.iter(q(tag))):
            el.getparent().remove(el)
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)


def _svuota(xml, figli):
    """Tiene la radice del file xml ma toglie tutti gli elementi indicati (es. i commenti)."""
    from lxml import etree
    radice = etree.fromstring(xml)
    for el in list(radice):
        if etree.QName(el).localname in figli:
            radice.remove(el)
    return etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)


def _pulisci_docx(dati):
    import docx
    entrata = zipfile.ZipFile(io.BytesIO(dati))
    parti = set(_xml_parti(entrata))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as uscita:
        for info in entrata.infolist():
            x = entrata.read(info.filename)
            n = info.filename
            if n in parti:
                x = _accetta_revisioni(x)
            elif n in ("word/comments.xml", "word/commentsExtended.xml", "word/commentsIds.xml", "word/commentsExtensible.xml"):
                x = _svuota(x, {"comment", "commentEx", "commentId", "commentExtensible"})
            elif n == "word/people.xml":
                x = _svuota(x, {"person"})
            elif n == "docProps/custom.xml":
                x = _svuota(x, {"property"})
            elif n == "docProps/app.xml":
                x = re.sub(rb"<(Company|Manager|Template)>[^<]*</\1>", rb"<\1></\1>", x)
            uscita.writestr(info, x)
    entrata.close()
    d = docx.Document(io.BytesIO(buf.getvalue()))
    cp = d.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.keywords = cp.comments = ""
    cp.category = cp.content_status = cp.identifier = cp.version = ""
    cp.revision = 1
    out = io.BytesIO(); d.save(out)
    return out.getvalue()


# ------------------------------------------------------------------ comune
def _tipo(nome):
    n = nome.lower()
    if n.endswith(".pdf"):
        return "pdf"
    if n.endswith(".docx"):
        return "docx"
    raise ValueError("Funziona con PDF e Word (.docx). Un .doc vecchio: aprilo in Word e salvalo come .docx.")


def analizza(nome, dati):
    trovati, info = (_analizza_pdf if _tipo(nome) == "pdf" else _analizza_docx)(dati)
    return {"trovati": trovati, **info}


def pulisci(nome, dati, svuota_campi=False):
    tipo = _tipo(nome)
    nuovo = _pulisci_pdf(dati, svuota_campi) if tipo == "pdf" else _pulisci_docx(dati)
    rimasti = analizza(nome, nuovo)["trovati"]
    base, est = nome.rsplit(".", 1)
    return nuovo, base + "_pulito." + est, rimasti
