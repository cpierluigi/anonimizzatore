"""Pagine: unire, dividere, riordinare, ruotare e togliere pagine di PDF (anche foto JPG/PNG), tutto su questo PC.

I file vengono caricati uno alla volta (carica): restano in memoria per un'ora.
Poi si sceglie la sequenza di pagine [{id, p, rot}] e si crea un PDF unico (crea)
oppure uno zip con un PDF per pagina (dividi).
"""
import base64
import io
import time
import uuid
import zipfile

file_caricati = {}       # id -> {"nome", "pdf" (bytes), "pagine", "caricato"}
DURATA = 3600            # secondi: dopo un'ora i file caricati vengono dimenticati
MAX_MINIATURE = 400      # oltre, le pagine si usano ma senza miniatura
IMMAGINI = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp")


def _pulisci_vecchi():
    adesso = time.time()
    for k in [k for k, v in file_caricati.items() if adesso - v["caricato"] > DURATA]:
        del file_caricati[k]


def immagine_a_pdf(nome, dati):
    """Una foto diventa un PDF di una pagina, grande come la foto."""
    import pymupdf
    img = pymupdf.open(stream=dati, filetype=nome.lower().rsplit(".", 1)[1])
    pdf = img.convert_to_pdf()
    img.close()
    return pdf


def carica(nome, dati):
    """Riceve un PDF o un'immagine. Restituisce id, numero di pagine e le miniature di tutte le pagine."""
    import pymupdf
    _pulisci_vecchi()
    minuscolo = nome.lower()
    if minuscolo.endswith(IMMAGINI):
        pdf = immagine_a_pdf(nome, dati)
    elif minuscolo.endswith(".pdf"):
        pdf = dati
    else:
        raise ValueError(f"«{nome}»: si possono usare solo PDF e immagini (JPG, PNG…).")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    if doc.needs_pass:
        raise ValueError(f"«{nome}» è protetto da password: aprilo, salvalo senza password e riprova.")
    pagine = len(doc)
    miniature = []
    for n, p in enumerate(doc):
        if n >= MAX_MINIATURE:
            break
        zoom = 110 / max(p.rect.width, p.rect.height)       # miniatura di circa 110 pixel
        miniature.append(base64.b64encode(p.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")).decode())
    doc.close()
    id_ = uuid.uuid4().hex[:12]
    file_caricati[id_] = {"nome": nome, "pdf": pdf, "pagine": pagine, "caricato": time.time()}
    return {"id": id_, "nome": nome, "pagine": pagine, "miniature": miniature}


def _aperti(sequenza):
    if not sequenza:
        raise ValueError("Non ci sono pagine.")
    import pymupdf
    aperti = {}
    for voce in sequenza:
        if voce["id"] not in aperti:
            f = file_caricati.get(voce["id"])
            if not f:
                raise ValueError("Un file non è più in memoria (dopo un'ora si dimentica): ricaricalo.")
            aperti[voce["id"]] = pymupdf.open(stream=f["pdf"], filetype="pdf")
        if not 0 <= int(voce["p"]) < len(aperti[voce["id"]]):
            raise ValueError("Pagina non trovata: ricarica il file.")
    return aperti


def _aggiungi(uscita, sorgente, p, rot):
    uscita.insert_pdf(sorgente, from_page=p, to_page=p)
    if rot:
        pagina = uscita[-1]
        pagina.set_rotation((pagina.rotation + int(rot)) % 360)


def _chiudi(doc):
    doc.set_metadata({})          # niente autore/programma dei file originali
    import salva_pdf              # salvataggio in due passi; ripara anche i file gia' rovinati
    dati = salva_pdf.salva(doc, clean=True)
    doc.close()
    return dati


def crea(sequenza):
    """sequenza = [{"id", "p" (da 0), "rot" (0/90/180/270)}]. Un unico PDF."""
    import pymupdf
    aperti = _aperti(sequenza)
    uscita = pymupdf.open()
    for v in sequenza:
        _aggiungi(uscita, aperti[v["id"]], int(v["p"]), v.get("rot", 0))
    for d in aperti.values():
        d.close()
    pagine = len(uscita)
    dati = _chiudi(uscita)
    return dati, {"pagine": pagine, "file": 1, "dimensione": len(dati)}


def dividi(sequenza, base="pagina"):
    """Uno zip con un PDF per ogni pagina della sequenza (nell'ordine scelto)."""
    import pymupdf
    aperti = _aperti(sequenza)
    buf = io.BytesIO()
    cifre = len(str(len(sequenza)))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, v in enumerate(sequenza, 1):
            uno = pymupdf.open()
            _aggiungi(uno, aperti[v["id"]], int(v["p"]), v.get("rot", 0))
            z.writestr(f"{base}_{n:0{cifre}d}.pdf", _chiudi(uno))
    for d in aperti.values():
        d.close()
    dati = buf.getvalue()
    return dati, {"pagine": len(sequenza), "file": len(sequenza), "dimensione": len(dati)}
