"""Salvataggio sicuro dei PDF creati dal programma.

Perche' serve: MuPDF 1.28 (PyMuPDF 2.3) ha un difetto. Se un documento appena modificato
(cancellazione dei dati, unione di pagine...) viene salvato con garbage>=2, cioe' rinumerando
gli oggetti, alcuni riferimenti possono finire sull'oggetto sbagliato: per esempio il profilo
colore (ICC) del logo in alto punta a un'altra immagine. MuPDF il file lo legge lo stesso,
altri lettori PDF no, e mostrano «Si è verificato un errore su questa pagina».

Come si evita: 1) primo salvataggio SENZA rinumerare (garbage=1 toglie gia' gli oggetti non
usati, quindi anche il testo cancellato); 2) riapro quel file e lo compatto: su un file appena
aperto la rinumerazione e' corretta; 3) controllo i riferimenti e, se qualcosa non torna, uso
il primo salvataggio o riparo il difetto conosciuto (file gia' rovinati in ingresso).
"""
import re


class Scaduto(ValueError):
    """Il server non ha piu' il PDF (un'ora di pausa, o programma riavviato): la pagina lo rimanda da sola (bozze.js)."""
    def __init__(self):
        super().__init__("Il file caricato è scaduto (dura un'ora): caricalo di nuovo.")


class ServePassword(ValueError):
    """La pagina chiede la password e rimanda il PDF aperto (password.js)."""


def apri(dati, nome=None):
    """Apre un PDF con messaggi chiari in italiano: file rovinato o non PDF, password, nessuna pagina."""
    import pymupdf
    chi = f"«{nome}»" if nome else "Il file"
    try:
        doc = pymupdf.open(stream=dati, filetype="pdf")
    except Exception:
        raise ValueError(f"{chi} non è un PDF valido oppure è rovinato: aprilo, salvalo di nuovo come PDF e riprova.")
    if doc.needs_pass:
        doc.close()
        raise ServePassword(f"{chi} è protetto da password: riaprilo e scrivi la password.")
    if len(doc) == 0:
        doc.close()
        raise ValueError(f"{chi} non contiene pagine.")
    return doc

_RIF = r"(\d+)\s+0\s+R"


def _oggetto(doc, x):
    try:
        if 0 < x < doc.xref_length():
            return doc.xref_object(x, compressed=True)
    except Exception:
        pass
    return None


def _e_icc(doc, x):
    o = _oggetto(doc, x)
    return o is not None and doc.xref_is_stream(x) and re.search(r"/N\s*\d", o) is not None \
        and "/Subtype/Image" not in o and "/Subtype/Form" not in o


def _e_immagine(doc, x):
    o = _oggetto(doc, x)
    return o is not None and doc.xref_is_stream(x) and "/Subtype/Image" in o


def _e_xobject(doc, x):
    o = _oggetto(doc, x)
    return o is not None and doc.xref_is_stream(x) and re.search(r"/Subtype\s*/(Image|Form|PS)", o) is not None


def _e_font(doc, x):
    o = _oggetto(doc, x)
    return o is not None and "/Type/Font" in o.replace(" ", "")


def _dizionario(testo, chiave):
    """Il contenuto del dizionario diretto /chiave<< ... >> (con i dizionari annidati)."""
    m = re.search(r"/" + chiave + r"\s*<<", testo)
    if not m:
        return None
    i, livello = m.end(), 1
    while i < len(testo) and livello:
        if testo.startswith("<<", i):
            livello += 1; i += 2
        elif testo.startswith(">>", i):
            livello -= 1; i += 2
        else:
            i += 1
    return testo[m.end():i - 2]


def problemi(doc):
    """Elenco (oggetto, descrizione) dei riferimenti che puntano a un oggetto del tipo sbagliato."""
    trovati = []
    for x in range(1, doc.xref_length()):
        o = _oggetto(doc, x)
        if not o:
            continue
        for m in re.finditer(r"/ICCBased\s+" + _RIF, o):
            if not _e_icc(doc, int(m.group(1))):
                trovati.append((x, f"profilo colore {m.group(1)} non valido"))
        for m in re.finditer(r"/SMask\s+" + _RIF, o):
            if not _e_immagine(doc, int(m.group(1))):
                trovati.append((x, f"maschera {m.group(1)} non valida"))
        for chiave, giusto, nome in (("XObject", _e_xobject, "oggetto grafico"), ("Font", _e_font, "carattere")):
            d = _dizionario(o, chiave)
            if d:
                for m in re.finditer(r"/[^\s/<>\[\]()]+\s+" + _RIF, d):
                    if not giusto(doc, int(m.group(1))):
                        trovati.append((x, f"{nome} {m.group(1)} non valido"))
    return trovati


def _ripara(doc):
    """Ripara il difetto conosciuto: gruppo di trasparenza con profilo colore sbagliato.
    Il profilo del gruppo e' facoltativo: tolto quello, la pagina si vede uguale."""
    riparati = 0
    for x in range(1, doc.xref_length()):
        o = _oggetto(doc, x)
        if not o or "/Group" not in o:
            continue
        m = re.search(r"/CS\s*\[\s*/ICCBased\s+" + _RIF + r"\s*\]", o)
        if m and not _e_icc(doc, int(m.group(1))):
            doc.xref_set_key(x, "Group/CS", "null")
            riparati += 1
    return riparati


def salva(doc, **opzioni):
    """Restituisce i byte del PDF. opzioni = quelle di tobytes per il salvataggio finale
    (garbage=4 e deflate=True se non indicate)."""
    import pymupdf
    opzioni.setdefault("garbage", 4)
    opzioni.setdefault("deflate", True)
    primo = doc.tobytes(garbage=1, deflate=True)
    candidati = []
    with pymupdf.open(stream=primo, filetype="pdf") as d:
        candidati.append(d.tobytes(**opzioni))
    candidati.append(primo)
    for dati in candidati:
        with pymupdf.open(stream=dati, filetype="pdf") as d:
            if not problemi(d):
                return dati
    # anche il primo salvataggio ha riferimenti sbagliati: il file arrivava gia' rovinato
    with pymupdf.open(stream=candidati[0], filetype="pdf") as d:
        _ripara(d)
        return d.tobytes(**opzioni)
