"""Anonimizzare documenti interi: PDF (anche di molte pagine o scansionati), Word (.docx) e testo (.txt).

Tutto avviene su questo PC. Passi:
1. estrai il testo: pagina per pagina (PDF; le pagine fotografate si leggono con l'OCR),
   oppure paragrafo per paragrafo (Word);
2. il modello (e il filtro a regole) trova i dati personali in ogni pezzo;
   si aggiungono le parole della lista «copri sempre» e si spuntano quelle «mai»;
3. la persona CONTROLLA l'elenco e guarda l'ANTEPRIMA;
4. si crea il file anonimizzato:
   - PDF  -> stesso PDF, dati coperti da riquadri neri e TOLTI davvero dal file
             (anche dai pixel delle pagine scansionate), metadati cancellati;
   - Word -> stesso documento, dati sostituiti;
   - testo -> stesso testo, dati sostituiti.
   Sostituzione: segnaposto ([PERSONA]) oppure pseudonimi coerenti («Persona A» e' sempre
   la stessa persona in tutto il documento).
"""
import base64
import io
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import lettore
import lingue_ocr
import nascosti
import regole_privacy
import spezza_testo

CARTELLA = Path(__file__).resolve().parent
TESSDATA = CARTELLA / "tessdata"


def _lingue():
    """Lingue scelte per l'OCR (es. «ita+eng»): si cambiano dalla pagina, sezione «Lingue delle scansioni»."""
    lingue_ocr.TESSDATA = TESSDATA
    return lingue_ocr.stringa()


def _ocr_pronto():
    lingue_ocr.TESSDATA = TESSDATA
    return lettore.pronto() or bool(lingue_ocr.installate())


def _motore_nuovo():
    lingue_ocr.TESSDATA = TESSDATA
    return lettore.adatto(lingue_ocr.scelte())


LISTE = CARTELLA / "liste_personali.json"

ETICHETTE = {
    "private_person": "PERSONA", "private_email": "EMAIL", "private_phone": "TELEFONO",
    "private_address": "INDIRIZZO", "private_date": "DATA", "private_url": "LINK",
    "account_number": "CONTO", "secret": "SEGRETO",
    "EMAIL": "EMAIL", "TELEFONO": "TELEFONO", "CODICE_FISCALE": "CODICE_FISCALE", "IBAN": "IBAN", "CARTA": "CARTA",
}
PSEUDO = {"PERSONA": "Persona", "EMAIL": "Email", "TELEFONO": "Telefono", "INDIRIZZO": "Indirizzo", "DATA": "Data", "AULA": "Aula",
          "LINK": "Link", "CONTO": "Conto", "IBAN": "Conto", "CARTA": "Carta", "CODICE_FISCALE": "Codice fiscale",
          "SEGRETO": "Segreto"}
MAX_PEZZO = 2500          # caratteri per ogni pezzo dato al modello
MAX_BYTES = 40 * 1024 * 1024
PUNTEGGIATURA = ".,;:()[]{}«»\"'!?<>"

lavori = {}               # id -> stato del lavoro
_lock_lavori = threading.Lock()


# ---------------------------------------------------------------- liste personali
def carica_liste():
    try:
        d = json.loads(LISTE.read_text(encoding="utf-8"))
        return {"sempre": [s for s in d.get("sempre", []) if s.strip()], "mai": [s for s in d.get("mai", []) if s.strip()]}
    except FileNotFoundError:
        return {"sempre": [], "mai": []}            # prima volta: nessuna lista ancora
    except Exception:
        # file illeggibile: lo dico, cosi' la pagina non riparte da liste vuote e non lo sovrascrive
        return {"sempre": [], "mai": [], "errore": "Il file delle liste (liste_personali.json) non si legge: "
                "per sicurezza non lo modifico. Controlla che il NAS sia raggiungibile e riapri la pagina."}


def salva_liste(d):
    """Salva le liste. Non salva MAI una richiesta strana (vuota, rovinata, troppo grande): le liste
    sono dati del prof e una richiesta sbagliata non deve cancellarle."""
    if not isinstance(d, dict) or not isinstance(d.get("sempre"), list) or not isinstance(d.get("mai"), list):
        raise ValueError("Liste non salvate: la richiesta non era valida (le liste salvate sono rimaste come prima).")
    pulisci = lambda l: sorted({s.strip() for s in l if isinstance(s, str) and len(s.strip()) >= 2}, key=str.lower)
    liste = {"sempre": pulisci(d["sempre"]), "mai": pulisci(d["mai"])}
    with _lock_liste:
        if LISTE.exists():
            vecchio = LISTE.read_bytes()
            try:
                json.loads(vecchio.decode("utf-8"))
            except Exception:
                # file rovinato (es. copia interrotta sul NAS): lo tengo da parte invece di sovrascriverlo
                LISTE.with_name(f"liste_personali_rovinato_{time.strftime('%Y%m%d_%H%M%S')}.json").write_bytes(vecchio)
        # scrivo in un file a parte e poi lo metto al posto giusto: se si interrompe, il vecchio resta intero
        provvisorio = LISTE.with_suffix(".tmp")
        provvisorio.write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(provvisorio, LISTE)
    return liste


_lock_liste = threading.Lock()


# ---------------------------------------------------------------- estrazione
def _tipo(nome):
    n = nome.lower()
    if n.endswith(".pdf"):
        return "pdf"
    if n.endswith(".docx"):
        return "docx"
    if n.endswith((".txt", ".md", ".csv")):
        return "txt"
    return None


def _paragrafi_docx(doc):
    """Tutti i paragrafi: corpo, tabelle, intestazioni e pie' di pagina."""
    def da_tabelle(tabelle):
        for t in tabelle:
            for riga in t.rows:
                for cella in riga.cells:
                    yield from cella.paragraphs
                    yield from da_tabelle(cella.tables)
    yield from doc.paragraphs
    yield from da_tabelle(doc.tables)
    for sez in doc.sections:
        for parte in (sez.header, sez.footer, sez.first_page_header, sez.first_page_footer):
            try:
                yield from parte.paragraphs
                yield from da_tabelle(parte.tables)
            except Exception:
                pass


def _serve_ocr(pagina):
    return len(pagina.get_text("text").strip()) < 20 and bool(pagina.get_images())


def _immagini_da_leggere(pagina):
    """Riquadri delle immagini di una pagina di TESTO che potrebbero contenere scritte
    (una foto di un documento, un modulo scansionato incollato…). Si saltano le immagini piccole
    (loghi, icone) e quelle che hanno gia' sopra il loro testo (PDF ricercabili: il testo c'e' gia')."""
    import pymupdf
    pagina_area = abs(pagina.rect)
    parole = pagina.get_text("words")
    foglio = pagina.rect * pagina.derotation_matrix     # nelle pagine ruotate le immagini hanno le misure del foglio diritto
    foglio.normalize()
    out = []
    try:
        info = pagina.get_image_info()
    except Exception:
        return out
    for i in info:
        r = pymupdf.Rect(i["bbox"]) & foglio
        if r.is_empty or r.width < 60 or r.height < 20 or abs(r) < 0.02 * pagina_area:
            continue
        if min(i.get("width", 0), i.get("height", 0)) < 40:       # immagine minuscola ingrandita: niente testo leggibile
            continue
        dentro = sum(1 for w in parole if r.contains(pymupdf.Rect(w[:4])))
        if dentro >= 5:
            continue
        out.append(r)
    return out


def _ocr_immagini(pagina, riquadri):
    """Legge con l'OCR solo le immagini indicate. Restituisce (testo, parole con posizione).
    I numeri di blocco partono da 10000 per non confondersi con quelli del testo vero."""
    import pymupdf
    grezze = None
    if _motore_nuovo():
        zona = pymupdf.Rect(riquadri[0])
        for r in riquadri[1:]:
            zona |= r
        try:
            grezze = lettore.parole(pagina, zona, 300)
        except Exception:
            grezze = None                    # ci prova Tesseract
    if grezze is None:
        tp = pagina.get_textpage_ocr(language=_lingue(), dpi=300, full=True, tessdata=str(TESSDATA))
        grezze = pagina.get_text("words", textpage=tp)
    parole = []
    for w in grezze:
        c = pymupdf.Rect(w[:4])
        centro = pymupdf.Point((c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2)
        if any(r.contains(centro) for r in riquadri):
            parole.append(list(w[:5]) + [10000 + w[5], w[6]])
    righe, chiave = [], None
    for w in parole:
        if (w[5], w[6]) != chiave and righe:
            righe.append("\n")
        chiave = (w[5], w[6])
        righe.append(w[4] + " ")
    return "".join(righe), parole


def _senza_griglia(pagina):
    """Copia temporanea per Tesseract. Non ritocca i pixel da anonimizzare."""
    if pagina.rotation or pagina.rect.get_area() > 900000:
        return None
    try:
        import numpy as np
    except ImportError:
        return None
    import pymupdf
    pix = pagina.get_pixmap(dpi=300, colorspace=pymupdf.csGRAY)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
    scuro = a < 150

    def righe(m):
        # Segmenti lunghi, continui e sottili. Ignora lettere, fotografie e fasce piene.
        candidati = np.flatnonzero(m.sum(axis=1) >= 300)
        segmenti = []
        for gruppo in np.split(candidati, np.flatnonzero(np.diff(candidati) > 1) + 1):
            if not 1 <= len(gruppo) <= 10:
                continue
            for i in gruppo:
                bordi = np.flatnonzero(np.diff(m[i], prepend=False, append=False))
                for x, y in bordi.reshape(-1, 2):
                    if y-x >= 300:
                        segmenti.append((i, x, y))
        return segmenti

    orizz, vert = righe(scuro), righe(scuro.T)
    if not orizz or not vert or len(orizz)*len(vert) > 500000:
        return None
    # Servono due incroci distinti su ciascun lato.
    def pulisci(img, linee, altre):
        conta = 0
        for i, x, y in linee:
            incroci = [j for j, u, v in altre if x-2 <= j <= y+2 and u-2 <= i <= v+2]
            if incroci and max(incroci)-min(incroci) >= 75:
                img[max(i-1,0):i+2, x:y] = 255
                conta += 1
        return conta
    if not pulisci(a, orizz, vert) or not pulisci(a.T, vert, orizz):
        return None
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(a).save(buf, format="PNG")
    return buf.getvalue()


def _ocr(pagina):
    if _motore_nuovo():
        try:
            parole = lettore.parole(pagina)
            return lettore.testo(parole), parole
        except Exception:
            pass                             # ci prova Tesseract
    try:
        copia = _senza_griglia(pagina)
        if copia:
            import pymupdf
            with pymupdf.open() as tmp:
                p = tmp.new_page(width=pagina.rect.width, height=pagina.rect.height)
                p.insert_image(p.rect, stream=copia, keep_proportion=False)
                testo, parole = _leggi_ocr(p)
                if parole:
                    return testo, parole
    except Exception:
        # L'ottimizzazione è opzionale. Eventuali errori dell'OCR originale restano visibili.
        pass
    return _leggi_ocr(pagina)


def _leggi_ocr(pagina):
    """Legge una pagina fotografata. Restituisce (testo, parole con posizione)."""
    tp = pagina.get_textpage_ocr(language=_lingue(), dpi=300, full=True, tessdata=str(TESSDATA))
    testo = pagina.get_text("text", textpage=tp)
    parole = [list(w[:5]) + [w[5], w[6]] for w in pagina.get_text("words", textpage=tp)]
    return testo, parole


def _rileggi(pagina):
    """Seconda lettura, per il controllo finale."""
    if _motore_nuovo():
        try:
            parole = lettore.parole(pagina, dpi=240)
            return lettore.testo(parole), parole
        except Exception:
            pass
    tp = pagina.get_textpage_ocr(language=_lingue(), dpi=250, full=True, tessdata=str(TESSDATA))
    return pagina.get_text("text", textpage=tp), pagina.get_text("words", textpage=tp)


def estrai(nome, dati, lavoro=None):
    """Restituisce una lista di pagine (stringhe). Per i PDF scansionati usa l'OCR."""
    tipo = _tipo(nome)
    if tipo == "pdf":
        import pymupdf
        with pymupdf.open(stream=dati, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Il PDF è protetto da password: riaprilo e scrivi la password.")
            pagine = []
            spenti = nascosti.livelli_spenti(dati)
            if spenti and lavoro is not None:
                lavoro["avvisi"].append("Il PDF ha livelli spenti, che non si vedono ma si possono riaccendere: "
                                        "ho cercato i dati anche lì, ma controlla quei livelli prima di condividerlo.")
            nascosti.accendi_livelli(doc)
            for n, p in enumerate(doc):
                if lavoro is not None:
                    lavoro["pagine_lette"] = n
                if _serve_ocr(p) and _ocr_pronto():
                    testo, parole = _ocr(p)
                    if lavoro is not None:
                        lavoro["ocr"][n] = parole
                    pagine.append(testo)
                else:
                    testo = p.get_text("text")
                    # pagina di testo con dentro immagini che possono contenere scritte (foto di documenti…)
                    riquadri = _immagini_da_leggere(p) if _ocr_pronto() else []
                    if riquadri:
                        try:
                            extra, parole = _ocr_immagini(p, riquadri)
                        except Exception:
                            extra, parole = "", []
                            if lavoro is not None:
                                lavoro.setdefault("avvisi", []).append(
                                    f"Pagina {n + 1}: non sono riuscito a leggere le scritte dentro le immagini. "
                                    "Se contengono dati, coprili tu con «✏️ Copri una zona a mano».")
                        if parole:
                            if lavoro is not None:
                                lavoro["ocr_img"][n] = parole
                            testo += "\n" + extra
                    pagine.append(testo)
            return pagine
    if tipo == "docx":
        import zipfile
        try:
            return ["\n".join(_testi_docx(dati))]
        except (zipfile.BadZipFile, KeyError):
            raise ValueError("Il file Word sembra rovinato o non è un vero .docx: aprilo in Word e salvalo di nuovo.")
    if tipo == "txt":
        for cod in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return [dati.decode(cod)]
            except UnicodeDecodeError:
                continue
    raise ValueError("Formato non supportato: usa .pdf, .docx o .txt (i vecchi .doc vanno prima salvati come .docx).")


def _pezzi(testo):
    """Divide un testo lungo in pezzi di al massimo MAX_PEZZO caratteri, sui ritorni a capo."""
    out, cur = [], ""
    for riga in testo.splitlines(keepends=True):
        if len(cur) + len(riga) > MAX_PEZZO and cur:
            out.append(cur); cur = ""
        while len(riga) > MAX_PEZZO:
            out.append(riga[:MAX_PEZZO]); riga = riga[MAX_PEZZO:]
        cur += riga
    if cur.strip():
        out.append(cur)
    return out


# ---------------------------------------------------------------- analisi
def avvia_analisi(nome, dati, modello, blocco_modello):
    if len(dati) > MAX_BYTES:
        raise ValueError("File troppo grande (massimo 40 MB).")
    tipo = _tipo(nome)
    if not tipo:
        raise ValueError("Formato non supportato: usa .pdf, .docx o .txt (i vecchi .doc vanno prima salvati come .docx).")
    n_pagine = 1
    if tipo == "pdf":
        import pymupdf
        import salva_pdf
        with salva_pdf.apri(dati) as doc:
            n_pagine = len(doc)
    lavoro_id = uuid.uuid4().hex[:12]
    lavoro = {"nome": nome, "tipo": tipo, "dati": dati, "pagine": n_pagine, "pagine_lette": 0, "fase": "lettura",
              "ocr": {}, "ocr_img": {}, "avvisi": [], "vuote": [], "totale": 0, "fatti": 0, "trovati": {}, "finito": False, "errore": None,
              "inizio": time.time(), "secondi": 0}
    with _lock_lavori:
        # tengo in memoria al massimo 5 documenti: tolgo i piu' vecchi GIA' FINITI, mai uno ancora in lavorazione
        finiti = [k for k in lavori if lavori[k].get("finito")]
        while len(lavori) >= 5 and finiti:
            lavori.pop(finiti.pop(0), None)
        lavori[lavoro_id] = lavoro
    threading.Thread(target=_lavora, args=(lavoro, modello, blocco_modello), daemon=True).start()
    return lavoro_id


_MESI = {"gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
         "novembre", "dicembre", "gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "sett", "ott", "nov", "dic",
         "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
         "december", "jan", "jun", "jul", "aug", "sep", "sept", "oct", "dec"}
_PAROLE_TEMPO = {"di", "del", "dell", "il", "lo", "l", "anno", "mese", "periodo", "competenza"}


def _solo_tempo(testo):
    """Regola generale (vale per tutti i documenti): mesi, anni e date da soli non sono indirizzi.
    Restituisce "data" (giorno + mese + anno, o giorno + mese: puo' essere una data di nascita),
    "periodo" (solo mese e/o anno, es. «Dicembre 2026», «2026») oppure None (non e' solo tempo)."""
    t = testo.lower()
    if re.search(r"[^\w\s/.,'’-]", t):
        return None
    pezzi = re.findall(r"[^\W\d_]+|\d+", t)
    if not pezzi:
        return None
    mese_parola, anni, piccoli = False, 0, []
    for p in pezzi:
        if p in _MESI:
            mese_parola = True
        elif p.isdigit() and len(p) == 4 and 1900 <= int(p) <= 2099:
            anni += 1
        elif p.isdigit() and len(p) <= 2 and 1 <= int(p) <= 31:
            piccoli.append(int(p))
        elif p not in _PAROLE_TEMPO:
            return None
    if anni > 1 or len(piccoli) > 2:
        return None
    if mese_parola and len(piccoli) == 1:
        return "data"                      # «12 dicembre 2026», «12 dicembre»
    if not mese_parola and len(piccoli) == 2 and piccoli[1] <= 12 and anni:
        return "data"                      # «12/12/2026»
    if not piccoli and (mese_parola or anni):
        return "periodo"                   # «Dicembre 2026», «dicembre», «2026»
    if not mese_parola and len(piccoli) == 1 and piccoli[0] <= 12 and anni:
        return "periodo"                   # «12/2026»
    return None


def _aggiungi(lavoro, testo, etichetta, fonte, pagina):
    testo = testo.strip().strip(PUNTEGGIATURA + " ")
    if len(testo) < 2:
        return
    if etichetta == "INDIRIZZO":
        tempo = _solo_tempo(testo)
        if tempo == "data":
            etichetta = "DATA"             # e' una data, non un indirizzo: resta coperta
        elif tempo == "periodo":
            etichetta, fonte = "DATA", "periodo"   # mese/anno: suggerimento SENZA spunta
    chiave = (testo.lower(), etichetta)
    t = lavoro["trovati"].setdefault(chiave, {"testo": testo, "etichetta": etichetta, "fonti": set(), "pagine": set(), "volte": 0})
    t["fonti"].add(fonte); t["pagine"].add(pagina); t["volte"] += 1


def _quasi_tutto_maiuscolo(testo):
    """True se la maggior parte delle parole e' TUTTA MAIUSCOLA (elenchi, tabelle, intestazioni)."""
    parole = re.findall(r"[^\W\d_]{2,}", testo)
    return len(parole) >= 5 and sum(p.isupper() for p in parole) / len(parole) > 0.5


def _iniziali_maiuscole(testo):
    """«ROSSI MARIO» -> «Rossi Mario», stessa lunghezza (le posizioni restano uguali). None se non possibile."""
    nuovo = re.sub(r"[^\W\d_]+", lambda m: m.group()[0].upper() + m.group()[1:].lower(), testo)
    return nuovo if len(nuovo) == len(testo) else None


# ---------------------------------------------------------------- moduli: «Etichetta: valore»
# Nei documenti amministrativi (cedolini, certificati, moduli) il dato sta dopo un'etichetta fissa.
# Questa regola non dipende dall'IA: se c'e' «Cognome: XXX», XXX viene coperto.
CAMPI = [
    (r"cognome e nome|nome e cognome|nominativo|cognome|nome|dipendente|alunno|alunna|studente|studentessa"
     r"|intestatario|titolare|genitore|tutore|richiedente|sottoscritto|sottoscritta", "PERSONA"),
    (r"codice fiscale|cod\. fiscale|c\.f\.|cf", "CODICE_FISCALE"),
    (r"data di nascita|nato il|nata il|data nascita", "DATA"),
    (r"luogo di nascita|nato a|nata a|comune di nascita|domicilio fiscale|domicilio|residenza|residente in|residente a"
     r"|indirizzo|recapito", "INDIRIZZO"),
    (r"coord\. iban|coordinate iban|iban|conto corrente|c/c", "IBAN"),
    (r"telefono|tel\.|cellulare|cell\.", "TELEFONO"),
    (r"e-mail|email|mail|pec", "EMAIL"),
    (r"n° partita|n\. partita|partita|matricola|n\. documento|numero documento|carta d'identità|passaporto|badge", "CONTO"),
]
_FORME = {   # dati con una forma precisa: prendo solo la parte che ha quella forma
    "DATA": r"\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{2,4}|\d{1,2}\s+[^\W\d_]{3,}\s+\d{4}",
    "CODICE_FISCALE": r"[A-Za-z]{6}\d{2}[A-Za-z]\d{2}[A-Za-z]\d{3}[A-Za-z]",
    "IBAN": r"[A-Za-z]{2}\d{2}\s?(?:[A-Za-z0-9]\s?){11,30}",
    "TELEFONO": r"\+?\d[\d\s./-]{5,}\d",
    "EMAIL": r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
}


def _tipo_campo(etichetta):
    for c, tipo in CAMPI:
        if re.fullmatch(rf"(?:{c})\s*:", etichetta, re.IGNORECASE):
            return tipo
    return None


def _forma_dato(tipo, v):
    if tipo in _FORME:
        m = re.search(_FORME[tipo], v)
        return m.group().strip() if m else ""
    return v


def _valore_valido(v):
    v = v.strip(" .,;-_")
    return len(v) >= 2 and bool(re.search(r"[^\W_]", v))


def _nominativi_allineati(lavoro, parole, pagina):
    """Etichetta e valore possono stare in blocchi PDF distinti, senza due punti."""
    for et in parole:
        if et[4].rstrip(":").casefold() != "nominativo":
            continue
        h = max(1, et[3] - et[1])
        destra = sorted((w for w in parole if w[0] >= et[2] and
                         abs((w[1] + w[3]) - (et[1] + et[3])) <= 0.65 * h),
                        key=lambda w: w[0])
        parti, fine = [], et[2]
        for w in destra:
            if w[0] - fine > (1.25 if parti else 12) * h:
                break
            if not _FORMA_NOME.fullmatch(w[4]) or w[4].casefold() in {
                    "email", "telefono", "indirizzo", "data", "cognome", "nome", "codice"}:
                break
            parti.append(w[4])
            fine = w[2]
        if 2 <= len(parti) <= 6 and all(p[0].isupper() or p.islower() and
                p.casefold() in {"di", "de", "del", "della", "da", "van", "von"} for p in parti):
            nome = " ".join(parti)
            t = lavoro["trovati"].get((nome.lower(), "PERSONA"))
            if not t or pagina not in t["pagine"] or "modulo" not in t["fonti"]:
                _aggiungi(lavoro, nome, "PERSONA", "modulo", pagina)



def _campi_da_parole(lavoro, parole, pagina):
    """parole = (x0, y0, x1, y1, testo, ...). Cerca etichette che finiscono con «:» e prende le parole
    subito a destra sulla stessa riga, fino a un grande spazio vuoto o alla prossima etichetta."""
    _nominativi_allineati(lavoro, parole, pagina)
    righe = {}
    for w in parole:
        righe.setdefault(round((w[1] + w[3]) / 2 / 3), []).append(w)
    for ws in righe.values():
        ws.sort(key=lambda w: w[0])
        for i in range(len(ws)):
            for lung in (4, 3, 2, 1):          # etichette di 1-4 parole («Coord. IBAN:», «Data di nascita:»)
                if i + lung > len(ws):
                    continue
                etich = " ".join(w[4] for w in ws[i:i + lung])
                tipo = _tipo_campo(etich) if etich.endswith(":") else None
                if not tipo:
                    continue
                valore, ultimo = [], ws[i + lung - 1]
                for j in range(i + lung, len(ws)):
                    w = ws[j]
                    alto = ultimo[3] - ultimo[1]
                    spazio = w[0] - ultimo[2]
                    # dopo uno spazio piu' largo del normale comincia un'altra etichetta («Ufficio responsabile:»)
                    inizia_etichetta = valore and spazio > 1.2 * alto and any(x[4].endswith(":") for x in ws[j:j + 4])
                    if spazio > max(25, 3 * alto) or w[4].endswith(":") or inizia_etichetta:
                        break
                    valore.append(w[4]); ultimo = w
                v = _forma_dato(tipo, " ".join(valore).strip(" ,;"))
                if _valore_valido(v):
                    _aggiungi(lavoro, v, tipo, "modulo", pagina)
                break


def _campi_modulo(lavoro, pagine):
    if lavoro["nome"].lower().endswith(".pdf"):
        import pymupdf
        doc = pymupdf.open(stream=lavoro["dati"], filetype="pdf")
        for n, p in enumerate(doc):
            parole = lavoro["ocr"].get(n) if n in lavoro["ocr"] else p.get_text("words")
            _campi_da_parole(lavoro, parole or [], n + 1)
            if lavoro.get("ocr_img", {}).get(n):       # moduli fotografati dentro una pagina di testo
                _campi_da_parole(lavoro, lavoro["ocr_img"][n], n + 1)
        return
    # Word e testo: «Etichetta: valore» fino a fine riga, a un tab o a due spazi
    for n, testo in enumerate(pagine, 1):
        for riga in testo.splitlines():
            for m in re.finditer(r"([^\W\d_][^:\n]{0,30}?:)[ \t]*([^\t\n]+?)(?=\t|\s{2,}|$)", riga):
                tipo = _tipo_campo(m.group(1).strip())
                v = _forma_dato(tipo, m.group(2).strip(" ,;")) if tipo else ""
                if tipo and _valore_valido(v) and not v.endswith(":"):
                    _aggiungi(lavoro, v, tipo, "modulo", n)


_FORMA_NOME = re.compile(r"[^\W\d_]{2,}(?:[’'-][^\W\d_]+)*")


def _colonne_di_nomi(lavoro):
    """Tabelle: se in una colonna ci sono almeno 3 persone gia' trovate, le altre celle della stessa
    colonna «a forma di nome» (2-5 parole di sole lettere) diventano suggerimenti (senza spunta)."""
    if not lavoro["nome"].lower().endswith(".pdf"):
        return
    import pymupdf
    persone = {t["testo"].lower() for t in lavoro["trovati"].values() if t["etichetta"] == "PERSONA"}
    if len(persone) < 3:
        return
    doc = pymupdf.open(stream=lavoro["dati"], filetype="pdf")
    celle = []   # (pagina, x0 arrotondato, testo): una riga di testo = una cella
    for n, p in enumerate(doc, 1):
        righe = {}
        for w in p.get_text("words"):
            righe.setdefault((w[5], w[6]), []).append(w)
        prec = None
        for (b, l), ws in sorted(righe.items()):
            x, t = round(ws[0][0]), " ".join(w[4] for w in ws)
            # cella su due righe (stesso blocco, stessa x): la unisco alla precedente
            if prec and prec[0] == b and prec[1] == x and celle:
                celle[-1] = (n, x, celle[-1][2] + " " + t)
            else:
                celle.append((n, x, t))
            prec = (b, x)
    def e_persona(t):
        tl = t.lower()
        return any(tl == q or q in tl and len(q) >= 0.6 * len(tl) for q in persone)
    colonne = {}
    for n, x, t in celle:
        colonne.setdefault(x, []).append((n, t))
    for x, voci in colonne.items():
        if sum(e_persona(t) for _, t in voci) < 3:
            continue
        for n, t in voci:
            parole = t.split()
            if not e_persona(t) and 2 <= len(parole) <= 5 and all(_FORMA_NOME.fullmatch(w) for w in parole):
                _aggiungi(lavoro, t, "PERSONA", "colonna", n)


def _fuori_pagina(lavoro):
    """[(pagina, testo)] delle parti che non sono il testo della pagina (vedi nascosti.py)."""
    if lavoro["tipo"] == "pdf":
        import pymupdf
        with pymupdf.open(stream=lavoro["dati"], filetype="pdf") as doc:
            return nascosti.testi_pdf(doc)
    if lavoro["tipo"] == "docx":
        # il testo com'era prima delle revisioni unisce parole tolte e rimaste: serve per cercare, non per scoprire dati nuovi
        return [(1, t) for dove, t, _ in nascosti.testi_docx(lavoro["dati"]) if "prima delle revisioni" not in dove]
    return []


def _lavora(lavoro, modello, blocco_modello):
    try:
        pagine = estrai(lavoro["nome"], lavoro["dati"], lavoro)
        lavoro["pagine_lette"] = len(pagine)
        lavoro["testo"] = "\n".join(pagine)
        lavoro["vuote"] = [n for n, t in enumerate(pagine, 1) if not t.strip()]
        pezzi = [(n, p) for n, testo in enumerate(pagine, 1) for p in _pezzi(testo)]
        lavoro["totale"] = len(pezzi)
        lavoro["fase"] = "analisi"
        # le regole (email, IBAN, codice fiscale...) sulla pagina INTERA: un dato a cavallo tra due pezzi
        # da 2500 caratteri verrebbe spezzato e non riconosciuto
        for pagina, testo in enumerate(pagine, 1):
            for tipo, valore in regole_privacy.oscura(testo)[1]:
                _aggiungi(lavoro, valore, ETICHETTE.get(tipo, tipo), "regole", pagina)
        # lo stesso per quello che non si vede sulla pagina: commenti, campi, link, segnalibri, proprieta'
        fuori = _fuori_pagina(lavoro)
        for pagina, testo in fuori:
            for tipo, valore in regole_privacy.oscura(testo)[1]:
                _aggiungi(lavoro, valore, ETICHETTE.get(tipo, tipo), "regole", pagina)
        for pagina, pezzo in pezzi:
            if modello is not None:
                with blocco_modello:
                    r = modello.redact(pezzo).to_dict()
                for s in r["detected_spans"]:
                    valore = r["text"][s["start"]:s["end"]]
                    tipo = ETICHETTE.get(s["label"], s["label"].upper())
                    if (tipo == "CONTO" and re.fullmatch(r"[a-zA-Z0-9]{14,18}", valore.strip())
                            and re.search(r"\b(?:codice\s+fiscale|c\.?f\.?)\s*[:=-]?\s*$",
                                          r["text"][:s["start"]], re.I)):
                        tipo = "CODICE_FISCALE"  # conserva esattamente il testo OCR per la copertura
                    # Correggi la categoria senza togliere la spunta di protezione.
                    if (tipo == "INDIRIZZO" and re.fullmatch(r"[^\W\d_]+", valore.strip(" ."))
                            and re.search(r"\baula[ \t]+$", r["text"][:s["start"]], re.I)):
                        tipo = "AULA"
                    _aggiungi(lavoro, valore, tipo, "ia", pagina)
                # Testo TUTTO MAIUSCOLO (es. elenchi di nomi in tabella): il modello lo riconosce male,
                # quindi analizzo anche una copia con le Iniziali Maiuscole e prendo i pezzi dall'originale.
                copia = _iniziali_maiuscole(pezzo) if _quasi_tutto_maiuscolo(pezzo) else None
                if copia:
                    with blocco_modello:
                        r2 = modello.redact(copia).to_dict()
                    for s in r2["detected_spans"]:
                        trovato = pezzo[s["start"]:s["end"]].strip()
                        # prudenza: solo forme da nome e cognome (2-4 parole di sole lettere, niente numeri),
                        # e arrivano SENZA spunta: le copre solo chi le spunta (vedi stato()).
                        parole = trovato.split()
                        if 2 <= len(parole) <= 4 and all(re.fullmatch(r"[^\W\d_]+(?:[’'-][^\W\d_]+)*", p) for p in parole):
                            _aggiungi(lavoro, trovato, ETICHETTE.get(s["label"], s["label"].upper()), "maiuscolo", pagina)
            lavoro["fatti"] += 1
        try:
            _campi_modulo(lavoro, pagine)
        except Exception:
            pass   # aiuto in piu': se fallisce, l'analisi resta valida
        try:
            _colonne_di_nomi(lavoro)
        except Exception:
            pass   # e' solo un aiuto in piu': se fallisce, l'analisi resta valida
        # lista «copri sempre»: se la parola compare nel documento, la aggiungo
        liste = carica_liste()
        for parola in liste["sempre"]:
            rx = _trova_re(parola)
            pag = [n for n, t in enumerate(pagine, 1) if rx.search(t) or
                   any(_frammenti_ocr(_parole_pagina(None, ws), parola)
                       for ws in (lavoro["ocr"].get(n-1), lavoro.get("ocr_img", {}).get(n-1)) if ws)]
            pag += sorted({n for n, t in fuori if rx.search(t)} - set(pag))
            if pag:
                for n in pag:
                    _aggiungi(lavoro, parola, "LISTA", "lista", n)
        lavoro["mai"] = [m.lower() for m in liste["mai"]]
    except Exception as e:
        lavoro["errore"] = f"{type(e).__name__}: {e}"
    lavoro["secondi"] = round(time.time() - lavoro["inizio"], 1)
    lavoro["finito"] = True


def stato(lavoro_id):
    l = lavori.get(lavoro_id)
    if not l:
        return {"errore": "Documento non trovato: ricaricalo."}
    out = {k: l[k] for k in ("nome", "tipo", "pagine", "pagine_lette", "fase", "vuote", "totale", "fatti", "finito", "errore", "secondi")}
    out["ocr"] = sorted(n + 1 for n in set(l["ocr"]) | set(l.get("ocr_img", {})))
    out["avvisi"] = list(l.get("avvisi", []))
    if l["finito"]:
        mai = set(l.get("mai", []))
        out["trovati"] = sorted(
            ({"testo": t["testo"], "etichetta": t["etichetta"], "fonti": sorted(t["fonti"]), "pagine": sorted(t["pagine"]),
              "volte": t["volte"],
              # i suggerimenti (testo MAIUSCOLO, colonna di nomi, mese/anno preso per indirizzo) partono senza spunta
              "copri": t["testo"].lower() not in mai and not t["fonti"] <= {"maiuscolo", "colonna", "periodo"}} for t in l["trovati"].values()),
            key=lambda t: (t["etichetta"], min(t["pagine"]), t["testo"].lower()))
    return out


# ---------------------------------------------------------------- cosa scrivere al posto dei dati
def _norm(s):
    return s.strip(PUNTEGGIATURA).lower()


def _trova_re(testo):
    """Espressione che trova il testo come parola intera (non dentro un'altra parola)."""
    prima = r"(?<!\w)" if testo[:1].isalnum() else ""
    dopo = r"(?!\w)" if testo[-1:].isalnum() else ""
    corpo = r"\s+".join(re.escape(p) for p in testo.split())
    return re.compile(prima + corpo + dopo, re.IGNORECASE)


def _lettere(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def prepara(elementi, pseudonimi=True, nomi_singoli=True, testo_doc=""):
    """Ordina i dati e decide cosa scrivere al loro posto. Restituisce [{testo, etichetta, sostituto}].
    Le lettere e i numeri seguono l'ordine in cui i dati compaiono nel documento."""
    visti, base = set(), []
    for e in elementi:
        t = e["testo"].strip().strip(PUNTEGGIATURA + " ")
        if len(t) >= 2 and t.lower() not in visti:
            visti.add(t.lower())
            base.append({"testo": t, "etichetta": e.get("etichetta") or "DATO", "singoli": e.get("singoli", True)})

    def posizione(e):
        m = _trova_re(e["testo"]).search(testo_doc)
        return m.start() if m else len(testo_doc) + 1
    base.sort(key=posizione)
    contatori, mappa, out = {}, {}, []
    for e in base:
        et = e["etichetta"]
        if pseudonimi:
            nome = PSEUDO.get(et, "Dato")
            contatori[nome] = contatori.get(nome, 0) + 1
            n = contatori[nome]
            sost = f"{nome} {_lettere(n - 1) if nome == 'Persona' else n}"
        else:
            sost = f"[{et if et not in ('LISTA', 'AGGIUNTO') else 'DATO'}]"
        mappa[e["testo"].lower()] = sost
        out.append({**e, "sostituto": sost})
    if nomi_singoli:
        # «prof. Russo» va coperto anche se l'IA ha trovato solo «Davide Russo»
        for e in list(out):
            # i suggerimenti (testo MAIUSCOLO, colonna di nomi) non si spezzano in parole singole:
            # «ALTRI ASSEGNI» spuntato per sbaglio non deve far sparire ogni «altri» del documento
            if e["etichetta"] != "PERSONA" or not e.get("singoli", True):
                continue
            for parola in e["testo"].split():
                p = parola.strip(PUNTEGGIATURA)
                if len(p) >= 3 and p[:1].isupper() and p.lower() not in mappa:
                    mappa[p.lower()] = e["sostituto"]
                    out.append({"testo": p, "etichetta": "PERSONA", "sostituto": e["sostituto"], "parte_di": e["testo"]})
    out.sort(key=lambda e: -len(e["testo"]))     # prima i testi lunghi: «Mario Rossi» prima di «Mario»
    return out


def _sostituisci(testo, elementi, usati):
    """Trova TUTTI i dati nel testo originale, unisce i tratti che si sovrappongono e li sostituisce
    in un colpo solo. Cosi' «Marta Bellini della 4B dell'ITIS» e «ITIS Galileo Inventato» spariscono
    entrambi per intero (prima il secondo restava in parte scoperto)."""
    out, pos = [], 0
    for a, b, sost in _tratti(testo, elementi, usati):
        out.append(testo[pos:a]); out.append(sost); pos = b
    out.append(testo[pos:])
    return "".join(out)


def _tratti(testo, elementi, usati):
    """[(inizio, fine, sostituto)] dei dati nel testo, gia' uniti se si sovrappongono, in ordine."""
    tratti = []   # (inizio, fine, sostituto)
    for e in elementi:
        for m in _trova_re(e["testo"]).finditer(testo):
            tratti.append((m.start(), m.end(), e["sostituto"]))
            usati.add(e["testo"])
    if not tratti:
        return []
    tratti.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    # un tratto tutto dentro un altro («Bellini» dentro «Giorgio Bellini») non conta: vale quello grande
    tratti = [t for t in tratti if not any(o is not t and o[0] <= t[0] and t[1] <= o[1] and (o[1] - o[0]) > (t[1] - t[0])
                                           for o in tratti)]
    gruppi = []   # [inizio, fine, [sostituti]]
    for a, b, s in tratti:
        if gruppi and a < gruppi[-1][1]:          # si sovrappone al gruppo precedente
            g = gruppi[-1]
            g[1] = max(g[1], b)
            if s not in g[2]:
                g[2].append(s)
        else:
            gruppi.append([a, b, [s]])
    return [(a, b, " ".join(sost)) for a, b, sost in gruppi]


# ---------------------------------------------------------------- creazione del PDF
def _parole_pagina(pagina, ocr):
    """[(rettangolo, parola normalizzata, (blocco, riga))] nell'ordine di lettura."""
    import pymupdf
    grezze = ocr if ocr is not None else pagina.get_text("words")
    return [(pymupdf.Rect(w[:4]), _norm(w[4]), (w[5], w[6]), w[4]) for w in grezze]


def _cerca_parole(parole, testo):
    """Trova le sequenze di parole uguali al testo.
    Restituisce una lista di gruppi; ogni gruppo e' una lista di (rettangolo, frase) per riga."""
    import pymupdf
    gettoni = [_norm(p) for p in testo.split() if _norm(p)]
    trovati = []
    if not gettoni:
        return trovati
    n = len(gettoni)
    for i in range(len(parole) - n + 1):
        if all(parole[i + k][1] == gettoni[k] for k in range(n)):
            righe = {}
            for k in range(n):
                r, _, riga, grezza = parole[i + k]
                if riga in righe:
                    righe[riga] = (righe[riga][0] | r, righe[riga][1] + [grezza])
                else:
                    righe[riga] = (pymupdf.Rect(r), [grezza])
            trovati.append([(r, " ".join(w).strip(PUNTEGGIATURA)) for r, w in righe.values()])
    return trovati


def _frammenti_ocr(parole, testo):
    """Unisci token completi contigui, mai sottostringhe o colonne distanti."""
    import pymupdf
    attesi = [_norm(p).casefold() for p in testo.split() if _norm(p)]
    chiave = "".join(attesi)
    if len(chiave) < 4:
        return []
    gruppi = []
    for i, (r, token, riga, _) in enumerate(parole):
        if not token or not chiave.startswith(token.casefold()):
            continue
        parti, pos, precedente = [], 0, r
        for j in range(i, len(parole)):
            box, parola, linea, _ = parole[j]
            parola = parola.casefold()
            if (not parola or linea != riga or not chiave.startswith(parola, pos)
                    or box.x0 < precedente.x0
                    or box.x0 - precedente.x1 > 1.5 * max(box.height, precedente.height)):
                break
            parti.append(parola)
            pos += len(parola)
            precedente = box
            if pos == len(chiave):
                if parti != attesi:
                    area = pymupdf.Rect(r)
                    for k in range(i + 1, j + 1):
                        area |= parole[k][0]
                    gruppi.append([area])
                break
    return gruppi



def _dentro_parole(parole, testo, pagina=None):
    """Il dato attaccato ad altro testo nella stessa «parola» del PDF (es. «email:mario@x.it», «(tel.3331234567»).
    Vale solo se il dato e' una parola intera lì dentro: «Rossi» NON si cerca dentro «Rossini».
    Restituisce gruppi come _cerca_parole (lista di rettangoli)."""
    import pymupdf
    if len(testo.strip()) < 3:
        return []
    rx, out = _trova_re(testo), []
    righe = {}
    for w in parole:
        righe.setdefault(w[2], []).append(w)
    for parole_riga in righe.values():
        # la riga come testo, ricordando dove comincia e finisce ogni parola
        pezzi, pos = [], 0
        for r, _, _, grezza in parole_riga:
            pezzi.append((pos, pos + len(grezza), r, grezza))
            pos += len(grezza) + 1
        riga = " ".join(p[3] for p in pezzi)
        for m in rx.finditer(riga):
            toccate = [p for p in pezzi if p[0] < m.end() and p[1] > m.start()]
            if not toccate:
                continue
            if all(p[0] >= m.start() and p[1] <= m.end() for p in toccate):
                continue                 # parole intere: le ha gia' trovate _cerca_parole
            insieme = pymupdf.Rect(toccate[0][2])
            for p in toccate[1:]:
                insieme |= p[2]
            if pagina is not None:       # testo vero: posizione esatta delle lettere
                esatti = pagina.search_for(m.group(0), clip=insieme + (-1, -1, 1, 1))
                if esatti:
                    out.append(esatti)
                    continue
            # OCR: posizione stimata in proporzione alle lettere della prima e dell'ultima parola
            a, b = toccate[0], toccate[-1]
            x0 = a[2].x0 + a[2].width * max(m.start() - a[0], 0) / max(len(a[3]), 1)
            x1 = b[2].x0 + b[2].width * min(m.end() - b[0], len(b[3])) / max(len(b[3]), 1)
            out.append([pymupdf.Rect(x0, insieme.y0, x1, insieme.y1)])
    return out


def _preciso(pagina, rettangolo, frase):
    """Nei PDF con testo vero: il riquadro segue le lettere esatte (senza punteggiatura vicina)."""
    if frase:
        esatti = pagina.search_for(frase, clip=rettangolo + (-1, -1, 1, 1))
        if esatti:
            return esatti
    return [rettangolo]


def _adatta(sostituto, r, testo_semplice):
    """Sceglie la dimensione del carattere perche' il sostituto stia nello spazio del dato.
    Se non ci sta, prova una forma corta («Persona A» -> «P. A»)."""
    import pymupdf
    parti = sostituto.strip("[]").split()
    corto = (parti[0][0] + ". " + " ".join(parti[1:])) if len(parti) > 1 else sostituto[:3] + "."
    massimo = r.height * (0.82 if testo_semplice else 0.75)
    for testo in (sostituto, corto):
        fs = min(11.0 if testo_semplice else 9.0, massimo)
        while fs >= 4.5 and pymupdf.get_text_length(testo, "helv", fs) > r.width - 1:
            fs -= 0.25
        if fs >= 4.5:
            return testo, fs
    return None, None


def _scrivi(pagina, r, sostituto):
    """Scrive il sostituto sulla stessa riga del dato tolto, grande circa come il testo originale."""
    import pymupdf
    fs = max(5.0, min(14.0, r.height * 0.8))
    spazio = r.width + 4
    testo = sostituto
    while pymupdf.get_text_length(testo, "helv", fs) > spazio and fs > r.height * 0.55:
        fs -= 0.25
    if pymupdf.get_text_length(testo, "helv", fs) > spazio:
        parti = sostituto.strip("[]").split()
        testo = (parti[0][0] + ". " + " ".join(parti[1:])) if len(parti) > 1 else sostituto
    pagina.insert_text(pymupdf.Point(r.x0 + 0.5, r.y1 - r.height * 0.22), testo, fontname="helv", fontsize=fs, color=(0, 0, 0))


def _parte_scoperta(r, coperti):
    """Toglie da r (sulla stessa riga) le parti gia' coperte. None se resta troppo poco."""
    import pymupdf
    r = pymupdf.Rect(r)
    margine = 0.15 * r.height + 0.5
    for c in coperti:
        # conta solo un riquadro che copre TUTTA l'altezza delle lettere (altrimenti restano pezzi leggibili)
        if not r.intersects(c) or c.y0 > r.y0 + margine or c.y1 < r.y1 - margine:
            continue
        if c.x0 <= r.x0 + 0.5 and c.x1 >= r.x1 - 0.5:   # coperto tutto
            return None
        if c.x0 <= r.x0 + 0.5:                          # coperto a sinistra
            r.x0 = max(r.x0, c.x1)
        elif c.x1 >= r.x1 - 0.5:                        # coperto a destra
            r.x1 = min(r.x1, c.x0)
    return r if r.width > 1 else None


def _zone_pagina(pagina, zone):
    """Zone disegnate a mano sull'anteprima: arrivano in frazioni della pagina VISIBILE (0-1),
    le converto in coordinate del PDF (tenendo conto delle pagine ruotate)."""
    import pymupdf
    W, H = pagina.rect.width, pagina.rect.height
    out = []
    for z in zone:
        r = pymupdf.Rect(z["x0"] * W, z["y0"] * H, z["x1"] * W, z["y1"] * H) * pagina.derotation_matrix
        r.normalize()
        if r.width > 1 and r.height > 1:
            out.append(r)
    return out


def _togli_da_commenti_e_campi(doc, elementi, usati):
    """I dati scritti FUORI dal contenuto della pagina: testo dei commenti e valori dei campi del modulo.
    Li sostituisco come nel resto del documento (pseudonimo o segnaposto; col riquadro nero: «[...]»).
    Gli allegati non si possono modificare: li segnala il controllo finale."""
    el = [dict(e, sostituto=e.get("sostituto") or "[...]") for e in elementi]
    for pagina in doc:
        for a in list(pagina.annots() or []):
            info = a.info or {}
            nuovo = {k: _sostituisci(info.get(k) or "", el, usati) for k in ("content", "title", "subject")}
            if any(nuovo[k] != (info.get(k) or "") for k in nuovo):
                a.set_info(**nuovo)
                try:
                    doc.xref_set_key(a.xref, "RC", "null")      # la copia «formattata» del testo, col dato vecchio
                except Exception:
                    pass
                a.update()
        for w in list(pagina.widgets() or []):
            v = w.field_value
            if isinstance(v, str) and v and w.field_type in (pymupdf_tipi_testo() or ()):
                v2 = _sostituisci(v, el, usati)
                if v2 != v:
                    w.field_value = v2
                    w.update()
            try:                                             # valore predefinito (si rivede con «Ripristina»)
                import pulisci
                c = pulisci._campo(doc, w.xref)
                tipo, dv = doc.xref_get_key(c, "DV")
                if tipo == "string" and _sostituisci(dv, el, usati) != dv:
                    doc.xref_set_key(c, "DV", "null")
            except Exception:
                pass


def pymupdf_tipi_testo():
    import pymupdf
    return (pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.PDF_WIDGET_TYPE_COMBOBOX)


def _testi_fuori_pagina(doc):
    """[(pagina o None, dove, testo)]: commenti, campi del modulo, allegati (nome e contenuto)."""
    import pymupdf
    out = []
    for n, pagina in enumerate(doc):
        for a in pagina.annots() or []:
            info = a.info or {}
            t = " ".join(info.get(k) or "" for k in ("content", "title", "subject")).strip()
            if t:
                out.append((n + 1, "in un commento", t))
        for w in pagina.widgets() or []:
            v = w.field_value
            if isinstance(v, str) and v.strip() and v != "Off":
                out.append((n + 1, "in un campo del modulo", v))
    for nome in doc.embfile_names():
        testo = nome
        try:
            b = doc.embfile_get(nome)
            if b[:5] == b"%PDF-":
                with pymupdf.open(stream=b, filetype="pdf") as d2:
                    testo += "\n" + "\n".join(p.get_text() for p in d2)
            elif b[:2] in (b"\xff\xfe", b"\xfe\xff"):
                testo += "\n" + b.decode("utf-16", "ignore")
            else:
                testo += "\n" + b.decode("utf-8", "ignore")
        except Exception:
            pass
        out.append((None, f"nell'allegato «{nome}»", testo))
    return out


def _crea_pdf(dati, elementi, ocr, testo_semplice=False, zone=None, ocr_img=None):
    import pymupdf
    doc = pymupdf.open(stream=dati, filetype="pdf")
    usati = _Usati()
    zone = zone or {}
    ocr_img = ocr_img or {}
    livelli = nascosti.accendi_livelli(doc)
    nascosti.togli_link(doc, elementi)           # prima delle cancellazioni: dopo, i link sopra i dati non ci sono piu'
    for n, pagina in enumerate(doc):
        if n not in ocr:
            # rimedio al difetto di PyMuPDF 2.x che fa scivolare il testo dopo una cancellazione
            # (vedi spezza_testo.py): la pagina resta identica, una lettera per pezzo
            spezza_testo.prepara_pagina(pagina)
            pagina = doc[n]
        parole = _parole_pagina(pagina, ocr.get(n))
        # parole lette con l'OCR dentro le immagini di una pagina di testo: si cercano a parte
        # (sono un'altra «sequenza» di parole) e, stando sopra un'immagine, se ne tolgono i pixel
        parole_img = _parole_pagina(pagina, ocr_img.get(n) or ocr_img.get(str(n))) if (n not in ocr and (ocr_img.get(n) or ocr_img.get(str(n)))) else []
        coperti, scritte, neri = [], [], []
        # immagini della pagina: in una scansione che ha GIA' il testo riconosciuto (scanner, «PDF ricercabile»)
        # il dato e' sia testo invisibile sia pixel dell'immagine: bisogna togliere anche i pixel
        try:
            immagini = [pymupdf.Rect(i["bbox"]) for i in pagina.get_image_info()] if n not in ocr else []
        except Exception:
            immagini = []
        pixel_da_togliere = False
        # zone manuali (firme, timbri, foto…): tolgo tutto quello che c'e' sotto e poi metto un riquadro nero
        zone_qui = _zone_pagina(pagina, zone.get(str(n), []) or zone.get(n, []))
        for r in zone_qui:
            pagina.add_redact_annot(r, fill=False, cross_out=False)
            coperti.append(r)
        for e in elementi:
            gruppi = _cerca_parole(parole, e["testo"])
            if n in ocr:
                gruppi = [[r for r, _ in g] for g in gruppi]
                gruppi += _dentro_parole(parole, e["testo"])
                gruppi += _frammenti_ocr(parole, e["testo"])
            else:
                gruppi = [[x for r, frase in g for x in _preciso(pagina, r, frase)] for g in gruppi]
                # il dato attaccato ad altro testo (es. «email:mario@x.it»): ogni volta, non solo se non l'ho gia' trovato
                gruppi += _dentro_parole(parole, e["testo"], pagina)
                if parole_img:
                    gruppi += [[r for r, _ in g] for g in _cerca_parole(parole_img, e["testo"])]
                    gruppi += _dentro_parole(parole_img, e["testo"])
                    gruppi += _frammenti_ocr(parole_img, e["testo"])
            for rettangoli in gruppi:
                # se un pezzo e' gia' coperto in parte (dati sovrapposti, zona a mano), copro la parte rimasta scoperta;
                # «gia' coperto» vale solo se lo e' davvero tutto (prima bastava l'80% e qualche lettera restava)
                rettangoli = [x for x in (_parte_scoperta(r, coperti) for r in rettangoli) if x is not None]
                if not rettangoli:
                    usati.add(e["testo"])
                    continue        # gia' tutto coperto
                usati.add(e["testo"])
                for k, r in enumerate(rettangoli):
                    coperti.append(r)
                    originale = pymupdf.Rect(r)
                    sopra_immagine = any(r.intersects(i) for i in immagini)
                    if n in ocr or sopra_immagine:
                        # scansione: si cancellano i pixel, quindi un filo piu' largo per non lasciare bordi di lettere
                        r = pymupdf.Rect(r.x0 - 1.2, r.y0 - 1.0, r.x1 + 1.2, r.y1 + 1.0)
                        pixel_da_togliere = True
                        if sopra_immagine:
                            originale = r
                    elif r.width > 5:
                        # testo vero: un filo piu' stretto, per non toccare le lettere vicine
                        r = pymupdf.Rect(r.x0 + 1.2, r.y0 + 0.5, r.x1 - 1.2, r.y1 - 0.5)
                    # il dato viene tolto dal file; il riquadro (o il testo) lo disegno io dopo,
                    # della misura esatta, cosi' non esce sulle lettere vicine
                    pagina.add_redact_annot(r, fill=False, cross_out=False)
                    sostituto = e.get("sostituto") if k == 0 else None
                    if testo_semplice:
                        if sostituto:
                            scritte.append((originale, sostituto))
                    else:
                        neri.append((originale if (n in ocr or sopra_immagine) else r, sostituto))
        # nelle pagine scansionate si cancellano anche i pixel sotto i riquadri
        # e, nelle pagine con zone manuali, anche i pixel delle immagini (firma scansionata, foto)
        # e i tratti disegnati che toccano la zona (firma fatta con penna digitale)
        pagina.apply_redactions(
            images=pymupdf.PDF_REDACT_IMAGE_PIXELS if (n in ocr or zone_qui or pixel_da_togliere) else pymupdf.PDF_REDACT_IMAGE_NONE,
            graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED if zone_qui else pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        nascosti.togli_fuori_pagina(pagina)
        if zone_qui:
            nascosti.togli_sotto(doc, pagina, zone_qui)
        for r in zone_qui:
            pagina.draw_rect(r, color=None, fill=(0, 0, 0), overlay=True)
        for r, sostituto in scritte:
            _scrivi(pagina, r, sostituto)
        for r, sostituto in neri:
            pagina.draw_rect(r, color=None, fill=(0, 0, 0), overlay=True)
            scritta, fs = _adatta(sostituto, r, False) if sostituto else (None, None)
            if scritta:
                larghezza = pymupdf.get_text_length(scritta, "helv", fs)
                pagina.insert_text(pymupdf.Point(r.x0 + (r.width - larghezza) / 2, r.y0 + (r.height + fs * 0.7) / 2),
                                   scritta, fontname="helv", fontsize=fs, color=(1, 1, 1))
    _togli_da_commenti_e_campi(doc, elementi, usati)
    doc.set_metadata({})
    try:
        doc.del_xml_metadata()
    except Exception:
        pass
    nascosti.pulisci_pdf(doc, elementi, usati)
    nascosti.rimetti_livelli(doc, livelli)
    # salvataggio in due passi: evita il difetto di MuPDF che rovina i riferimenti (errore in altri lettori PDF)
    import salva_pdf
    buf = salva_pdf.salva(doc, clean=True)
    doc.close()
    return buf, usati


# ---------------------------------------------------------------- Word (.docx)
# Si lavora direttamente sull'XML dentro il file, pezzo di testo per pezzo di testo (<w:t>):
# grassetto, colori, immagini, link e caselle di testo restano dove sono; cambia solo il testo del dato.
# Parti lette: corpo, tutte le intestazioni e i pie' di pagina (anche pagine pari), note a pie' di pagina,
# note di chiusura, commenti.
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PARTI_WORD = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$")


def _pezzi_paragrafo(p):
    """[(elemento <w:t> oppure None, testo)] del paragrafo p, nell'ordine.
    Tab e a capo contano come caratteri ma non si toccano. Le caselle di testo dentro il paragrafo
    hanno i loro paragrafi: qui non si contano (li tratta il loro paragrafo)."""
    pezzi = []
    for r in p.iter(_W + "r"):
        if _paragrafo_di(r) is not p:
            continue
        for c in r:
            if c.tag == _W + "t":
                pezzi.append((c, c.text or ""))
            elif c.tag == _W + "tab":
                pezzi.append((None, "\t"))
            elif c.tag in (_W + "br", _W + "cr"):
                pezzi.append((None, "\n"))
    return pezzi


def _paragrafo_di(el):
    el = el.getparent()
    while el is not None and el.tag != _W + "p":
        el = el.getparent()
    return el


def _testi_docx(dati):
    """Testo di tutti i paragrafi di tutte le parti (per l'analisi)."""
    import zipfile
    from lxml import etree
    righe = []
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nomi = sorted((n for n in z.namelist() if _PARTI_WORD.match(n)), key=lambda n: (n != "word/document.xml", n))
        for nome in nomi:
            radice = etree.fromstring(z.read(nome))
            for p in radice.iter(_W + "p"):
                t = "".join(s for _, s in _pezzi_paragrafo(p))
                if t.strip():
                    righe.append(t)
        righe += nascosti.testi_figure(z)
    return righe


def _sostituisci_paragrafo(p, elementi, usati):
    pezzi = _pezzi_paragrafo(p)
    testo = "".join(s for _, s in pezzi)
    if not testo.strip():
        return
    inizi, pos = [], 0
    for _, s in pezzi:
        inizi.append(pos); pos += len(s)
    # dal fondo: cosi' le posizioni dei dati prima restano giuste
    for a, b, sost in reversed(_tratti(testo, elementi, usati)):
        toccati = [i for i, (el, s) in enumerate(pezzi) if el is not None and inizi[i] < b and inizi[i] + len(s) > a]
        for k, i in enumerate(reversed(toccati)):
            el = pezzi[i][0]
            t = el.text or ""
            lo, hi = max(a - inizi[i], 0), min(b - inizi[i], len(pezzi[i][1]))
            primo = (k == len(toccati) - 1)          # il pezzo dove comincia il dato riceve lo pseudonimo
            el.text = t[:lo] + (sost if primo else "") + t[hi:]
            el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _togli_autori(radice):
    """Chi ha scritto commenti e revisioni (w:author, w:initials) e gli account in people.xml."""
    for el in radice.iter():
        for attr in list(el.attrib):
            nome = attr.rsplit("}", 1)[-1]
            if nome == "author":
                el.set(attr, "Autore")
            elif nome == "initials":
                el.set(attr, "A")
            elif nome in ("userId", "providerId"):
                el.set(attr, "")


def _crea_docx(dati, elementi):
    import zipfile
    import docx
    from lxml import etree
    usati = _Usati()
    sorgente = zipfile.ZipFile(io.BytesIO(dati))
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        for info in sorgente.infolist():
            if info.filename.startswith("docProps/thumbnail"):
                continue                         # la miniatura e' una foto della prima pagina, coi dati
            contenuto = sorgente.read(info.filename)
            if _PARTI_WORD.match(info.filename):
                radice = etree.fromstring(contenuto)
                for p in list(radice.iter(_W + "p")):
                    _sostituisci_paragrafo(p, elementi, usati)
                # testo cancellato ma ancora dentro (revisioni), codici dei campi (es. HYPERLINK "mailto:..."), testo alternativo…
                nascosti.pulisci_parte(radice, info.filename, elementi, usati)
                _togli_autori(radice)
                contenuto = etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif info.filename.startswith("word/") and info.filename.endswith(".xml"):
                # altre parti (people.xml, grafici, SmartArt, impostazioni…)
                radice = etree.fromstring(contenuto)
                nascosti.pulisci_parte(radice, info.filename, elementi, usati)
                _togli_autori(radice)
                contenuto = etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif info.filename == "docProps/app.xml":
                # Azienda e Responsabile del documento
                radice = etree.fromstring(contenuto)
                for el in radice:
                    if etree.QName(el).localname in ("Company", "Manager"):
                        el.text = ""
                nascosti.pulisci_parte(radice, info.filename, elementi, usati)
                contenuto = etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif info.filename.endswith(".rels"):
                # indirizzi dei link (mailto:mario.rossi@..., pagine personali): se contengono un dato, si tolgono
                radice = etree.fromstring(contenuto)
                nascosti.pulisci_rels(radice, elementi, usati)
                contenuto = etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)
            elif nascosti._XML.match(info.filename) and info.filename != "docProps/core.xml":
                radice = etree.fromstring(contenuto)     # proprieta' personalizzate, dati dei controlli
                nascosti.pulisci_parte(radice, info.filename, elementi, usati)
                contenuto = etree.tostring(radice, xml_declaration=True, encoding="UTF-8", standalone=True)
            z.writestr(info, contenuto)
    doc = docx.Document(io.BytesIO(uscita.getvalue()))
    cp = doc.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.comments = cp.keywords = ""
    cp.category = cp.content_status = cp.identifier = cp.version = ""
    buf = io.BytesIO(); doc.save(buf)
    return buf.getvalue(), usati


def crea(lavoro_id, elementi, opzioni=None):
    """Restituisce (dati, nome_file, tipo_mime, non_trovati, mappa_pseudonimi)."""
    l = lavori.get(lavoro_id)
    if not l:
        raise ValueError("Documento non trovato: ricaricalo.")
    # analisi non finita o fermata da un errore: i dati trovati potrebbero essere solo una parte -> niente file
    if not l.get("finito"):
        raise ValueError("L'analisi non è ancora finita: aspetta la fine prima di creare il file.")
    if l.get("errore"):
        raise ValueError("L'analisi si è fermata con un errore, quindi potrebbe non aver trovato tutti i dati: "
                         "ricarica il documento e riprova (oppure riavvia il programma).")
    opzioni = opzioni or {}
    pseudonimi = bool(opzioni.get("pseudonimi", True))
    el = prepara(elementi, pseudonimi, bool(opzioni.get("nomi_singoli", True)), l.get("testo", ""))
    base = "documento"  # Il nome originale può contenere dati non trovati nel testo.
    if l["tipo"] == "pdf":
        dati, usati = _crea_pdf(l["dati"], el, l["ocr"], opzioni.get("stile") == "testo", opzioni.get("zone"),
                                l.get("ocr_img"))
        nome, mime = base + "_anonimo.pdf", "application/pdf"
    elif l["tipo"] == "docx":
        dati, usati = _crea_docx(l["dati"], el)
        nome, mime = base + "_anonimo.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        usati = _Usati()
        dati = _sostituisci(estrai(l["nome"], l["dati"])[0], el, usati).encode("utf-8")
        nome, mime = base + "_anonimo.txt", "text/plain; charset=utf-8"
    solo_non_trovati = sorted({e["testo"] for e in el if e["testo"] not in usati and "parte_di" not in e}, key=str.lower)
    # controllo finale: rileggo il file creato (testo, e con l'OCR le pagine scansionate) e i dati nascosti
    l["controllo"] = _controllo(dati, mime, nome, el, usati, l, bool(opzioni.get("controllo_ocr")), solo_non_trovati)
    non_trovati = sorted(set(solo_non_trovati) | {x["testo"] for x in l["controllo"]["leggibili"]}, key=str.lower)
    mappa = {}
    if pseudonimi:
        for e in el:
            if "parte_di" not in e and e["testo"] in usati:
                mappa.setdefault(e["sostituto"], []).append(e["testo"])
    return dati, nome, mime, non_trovati, mappa


class _Usati(set):
    """Insieme dei dati coperti che conta anche QUANTE volte sono stati coperti."""
    def __init__(self):
        super().__init__()
        self.volte = 0

    def add(self, x):
        self.volte += 1
        super().add(x)


def _controllo(dati, mime, nome, elementi, usati, lavoro, con_ocr, non_trovati):
    """Controllo finale del file CREATO: lo rileggo e cerco ogni dato che doveva sparire.
    - testo vero di ogni pagina (o di tutto il Word / il testo);
    - con_ocr: le pagine scansionate (o con scritte nelle immagini) rilette con l'OCR, cioe' i pixel;
    - dati nascosti rimasti (autore, commenti, allegati…), con lo stesso controllo di «Dati nascosti».
    Restituisce un rapporto SENZA dati personali tranne i testi da controllare (che restano nella pagina)."""
    principali = [e for e in elementi if "parte_di" not in e]
    rapporto = {"dati": sum(1 for e in principali if e["testo"] in usati), "dati_totali": len(principali),
                "volte": getattr(usati, "volte", len(usati)), "pagine": 1, "pagine_ocr": 0, "con_ocr": con_ocr,
                "da_ocr": 0, "leggibili": [], "non_trovati": list(non_trovati), "nascosti": [], "avvisi": []}
    rapporto["avvisi"].extend(lavoro.get("avvisi", []))
    if lavoro.get("vuote"):
        rapporto["avvisi"].append("Pagine senza testo letto: " + ", ".join(map(str, lavoro["vuote"])))
    trovati = {}                      # testo -> pagine dove si legge ancora

    dove = {}                         # testo -> dove si legge ancora fuori dalla pagina (commento, campo, allegato)

    def cerca(testo, pagina, dove_qui=None):
        testo = " ".join(testo.split())
        for e in elementi:
            if _trova_re(e["testo"]).search(testo):
                chiave = e.get("parte_di") or e["testo"]
                trovati.setdefault(chiave, set()).add(pagina)
                if dove_qui:
                    dove.setdefault(chiave, set()).add(dove_qui)

    def segna(rimasti):
        for e, dove_qui in rimasti:
            chiave = e.get("parte_di") or e["testo"]
            trovati.setdefault(chiave, set()).add(None)
            dove.setdefault(chiave, set()).add(dove_qui)
    try:
        if mime == "application/pdf":
            import pymupdf
            da_ocr = set(lavoro.get("ocr", {})) | set(lavoro.get("ocr_img", {}))
            rapporto["da_ocr"] = len(da_ocr)
            with pymupdf.open(stream=dati, filetype="pdf") as d:
                nascosti.accendi_livelli(d)
                rapporto["pagine"] = len(d)
                immagini = set(da_ocr)
                for n in range(len(d)):
                    pagina = d[n]
                    cerca(pagina.get_text(clip=pymupdf.INFINITE_RECT(), flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP), n + 1)
                    if pagina.get_image_info():
                        immagini.add(n)
                    if con_ocr and n in da_ocr and _ocr_pronto():
                        try:
                            # Risoluzione diversa dalla lettura iniziale per cambiare la segmentazione.
                            letto, parole = _rileggi(pagina)
                            cerca(letto, n + 1)
                            parole = _parole_pagina(pagina, parole)
                            for e in elementi:
                                if _frammenti_ocr(parole, e["testo"]):
                                    chiave = e.get("parte_di") or e["testo"]
                                    trovati.setdefault(chiave, set()).add(n + 1)
                                    dove.setdefault(chiave, set()).add("in frammenti OCR")
                            rapporto["pagine_ocr"] += 1
                        except Exception:
                            rapporto["avvisi"].append(f"Pagina {n + 1}: non sono riuscito a ricontrollarla con l'OCR.")
                # loghi e figure senza testo letto: solo un promemoria (altrimenti ogni carta intestata sarebbe rossa)
                rapporto["guardare"] = sorted(i + 1 for i in immagini - da_ocr)
                if da_ocr:
                    rapporto["avvisi"].append(
                        "Verifica visivamente le pagine con immagini o scansioni: " +
                        ", ".join(str(i + 1) for i in sorted(da_ocr)) +
                        ". Anche il secondo controllo può non riconoscere tutto il testo.")
                if con_ocr and rapporto["pagine_ocr"] < len(da_ocr):
                    rapporto["avvisi"].append("Ricontrollo OCR incompleto.")
                for pag, dove_qui, t in _testi_fuori_pagina(d):
                    cerca(t, pag, dove_qui)
                segna(nascosti.cerca_pdf(d, elementi))
        elif "wordprocessingml" in mime:
            cerca("\n".join(_testi_docx(dati)), None)
            segna(nascosti.cerca_docx(dati, elementi))
        else:
            cerca(dati.decode("utf-8", "ignore"), None)
    except Exception as ex:
        rapporto["avvisi"].append(f"Non sono riuscito a rileggere il file creato ({type(ex).__name__}): controllalo tu.")
    rapporto["leggibili"] = [{"testo": t, "pagine": sorted(p for p in pagine if p), "dove": sorted(dove.get(t, ()))}
                             for t, pagine in sorted(trovati.items(), key=lambda x: x[0].lower())]
    if mime == "application/pdf" or "wordprocessingml" in mime:
        try:
            import pulisci
            rapporto["nascosti"] = pulisci.analizza(nome, dati)["trovati"]
        except Exception as ex:
            rapporto["avvisi"].append(f"Non sono riuscito a controllare i dati nascosti ({type(ex).__name__}): "
                                      "passa il file da «Dati nascosti» prima di condividerlo.")
    # «ok» (verde) solo se non resta NIENTE da controllare, nemmeno commenti, allegati o campi compilati
    rapporto["esito"] = "ok" if not (rapporto["leggibili"] or rapporto["non_trovati"] or rapporto["avvisi"]
                                     or rapporto["nascosti"]) else "controlla"
    return rapporto


def controllo(lavoro_id):
    """Il rapporto dell'ultimo file creato (o dell'ultima anteprima) di questo documento."""
    l = lavori.get(lavoro_id)
    return (l or {}).get("controllo") or {"errore": "Nessun controllo disponibile: crea prima il file."}


def anteprima(lavoro_id, elementi, opzioni=None, max_pagine=30):
    dati, nome, mime, non_trovati, mappa = crea(lavoro_id, elementi, opzioni)
    out = {"nome": nome, "non_trovati": non_trovati, "mappa": mappa, "controllo": lavori[lavoro_id].get("controllo")}
    if mime == "application/pdf":
        import pymupdf
        with pymupdf.open(stream=dati, filetype="pdf") as doc:
            out["pagine_totali"] = len(doc)
            out["immagini"] = [base64.b64encode(p.get_pixmap(dpi=80).tobytes("png")).decode() for p in list(doc)[:max_pagine]]
    elif nome.endswith(".docx"):
        out["testo"] = estrai(nome, dati)[0]
    else:
        out["testo"] = dati.decode("utf-8")
    return out
