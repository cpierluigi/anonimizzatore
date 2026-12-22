"""Modifica PDF: cambia il testo gia' scritto, sposta o toglie le immagini, aggiunge testo, logo, immagini,
evidenziature, riquadri, numeri di pagina e filigrana. Tutto in locale: il PDF originale non viene toccato.

Come funziona: il PDF resta in memoria qui (un'ora); la pagina web manda solo l'elenco delle modifiche
(«oggetti») e le immagini usate. Quello che viene tolto o riscritto sparisce davvero dal file, non e' coperto.

Oggetti (coordinate in punti, origine in alto a sinistra, pagina gia' raddrizzata):
  riga       testo gia' nel PDF: indice della riga, nuovo testo e stile (testo vuoto = riga eliminata)
  figura     immagine gia' nel PDF: spostata, ridimensionata oppure tolta
  testo      testo nuovo, gia' diviso in righe dalla pagina web; {n} e {tot} = numeri di pagina
  immagine   logo o immagine aggiunta, con opacita', sopra o dietro il testo
  evidenzia, riquadro, cancella (toglie davvero testo e immagini sotto)
  disegni    linee, disegni, sfondi, scritte girate e annotazioni da togliere: elenco di codici (oggetti.py)
"""
import base64
import binascii
import io
import math
import os
import re
import sys
import time
import unicodedata
import uuid
import zipfile
from functools import wraps
from threading import RLock


_blocco_pdf = RLock()


def _serializza_pdf(funzione):
    """Evita accessi simultanei di anteprime e salvataggi al motore PDF di Modifica."""
    @wraps(funzione)
    def esegui(*args, **kwargs):
        with _blocco_pdf:
            return funzione(*args, **kwargs)
    return esegui

MAX_PAGINE = 300
DURATA = 3600
file_caricati = {}       # id -> {"nome", "pdf", "caricato"}
BASE = {"helv": ("helv", "hebo", "heit", "hebi"), "tiro": ("tiro", "tibo", "tiit", "tibi"), "cour": ("cour", "cobo", "coit", "cobi")}
PREFERITI = ("Arial", "Calibri", "Cambria", "Times New Roman", "Verdana", "Georgia", "Tahoma", "Trebuchet MS", "Courier New", "Comic Sans MS", "Segoe UI")
# caratteri lineari molto usati: il PDF spesso li segna come «con le grazie», e al loro posto metterei Times
LINEARI = re.compile("sans|grotes|gothic|raleway|kanit|roboto(?!serif|slab)|lato$|montserrat|poppins|^inter|nunito|oswald|titillium|ubuntu|rubik|quicksand|barlow"
                     "|futura|avenir|myriad|frutiger|univers|segoe|calibri|verdana|tahoma|trebuchet|aptos|lexend|manrope|outfit|jost|mulish|karla|cabin|heebo")
DI_SERIE = ("helvetica", "times", "timesroman", "courier", "symbol", "zapfdingbats")      # li ha ogni lettore PDF
SIMILI = {"liberationsans": "Arial", "arimo": "Arial", "liberationserif": "Times New Roman", "tinos": "Times New Roman", "times": "Times New Roman",
          "timesroman": "Times New Roman", "liberationmono": "Courier New", "carlito": "Calibri", "helveticaneue": "Arial"}


# ---------------------------------------------------------------- caratteri

_sistema = None


def _caratteri_sistema():
    """{(famiglia senza spazi, grassetto, corsivo): (file, nome)} dei caratteri installati su questo PC."""
    global _sistema
    if _sistema is not None:
        return _sistema
    trovati = {}
    try:
        import winreg
        cartella = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        for radice in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                chiave = winreg.OpenKey(radice, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
            except OSError:
                continue
            with chiave:
                for i in range(winreg.QueryInfoKey(chiave)[1]):
                    nome, file, _ = winreg.EnumValue(chiave, i)
                    if not str(file).lower().endswith((".ttf", ".otf", ".ttc")):
                        continue
                    nome = re.sub(r"\s*\(.*?\)\s*$", "", nome).split(" & ")[0]
                    g, c = bool(re.search(r"\b(Bold|Grassetto)\b", nome)), bool(re.search(r"\b(Italic|Oblique|Corsivo)\b", nome))
                    famiglia = re.sub(r"\s+(Bold|Grassetto|Italic|Oblique|Corsivo|Regular)\b", "", nome).strip()
                    trovati[(famiglia.replace(" ", "").lower(), g, c)] = (os.path.join(cartella, file), famiglia)
    except ImportError:
        pass
    _sistema = trovati
    return trovati


def famiglie():
    """Caratteri da proporre nella pagina."""
    s = _caratteri_sistema()
    return [f for f in PREFERITI if (f.replace(" ", "").lower(), False, False) in s]


def rileggi_caratteri():
    """A ogni PDF aperto: cosi' un carattere appena installato si vede senza riavviare il programma."""
    global _sistema
    _sistema = None


def _nome_carattere(nome):
    """ABCDEF+TimesNewRomanPS-BoldMT -> TimesNewRoman"""
    n = re.sub(r"^[A-Z]{6}\+", "", nome or "")
    n = re.split(r"[-,]", n)[0]
    n = re.sub(r"(PSMT|PS|MT)$", "", n).replace(" ", "")
    return re.sub(r"(Bold|Italic|Oblique|Regular)+$", "", n)


def originale(nome, flags):
    """Il carattere scritto nel PDF: come si chiama, se c'e' su questo PC, e cosa uso se manca."""
    n, uso = _nome_carattere(nome), _famiglia(nome, flags)
    cercabile = bool(re.search("[A-Za-z]{3}", n)) and not re.match(r"(?i)(cidfont|type3|unnamed|font\d*$)", n)
    return {"nome": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n) if cercabile else "senza nome", "cercabile": cercabile, "al_posto": uso,
            "presente": n.lower() in DI_SERIE or (n.lower(), False, False) in _caratteri_sistema()}


def aspetto(pezzi):
    """Caratteri e colori del testo, dal piu' usato. pezzi: (originale(...), colore #rrggbb, quante lettere)."""
    nomi, colori = {}, {}
    for o, colore, quante in pezzi:
        v = nomi.setdefault(o["nome"], [0, o])
        v[0] += quante
        colori[colore] = colori.get(colore, 0) + quante
    return {"caratteri": [o for _, o in sorted(nomi.values(), key=lambda v: -v[0])][:30], "colori": sorted(colori, key=lambda c: -colori[c])[:16]}


def _famiglia(nome, flags):
    """Dal nome scritto nel PDF (ABCDEF+Calibri-Bold) al carattere piu' simile che ho."""
    n = _nome_carattere(nome).lower()
    s = _caratteri_sistema()
    for prova in (n, SIMILI.get(n, "").replace(" ", "").lower()):
        if prova and (prova, False, False) in s:
            return s[(prova, False, False)][1]
    return "cour" if flags & 8 else "tiro" if flags & 4 and not LINEARI.search(n) else "helv"


class _Caratteri:
    """Sceglie e tiene pronti i caratteri per un documento."""

    def __init__(self, doc):
        self.doc, self.pronti, self.esterni, self.sostituiti = doc, {}, False, set()

    def famiglia(self, nome, grassetto, corsivo):
        import pymupdf
        chiave = (nome, bool(grassetto), bool(corsivo))
        if chiave not in self.pronti:
            s = _caratteri_sistema()
            k = str(nome or "").replace(" ", "").lower()
            trovato = s.get((k, chiave[1], chiave[2])) or s.get((k, chiave[1], False)) or s.get((k, False, False))
            font = None
            if trovato:
                try:
                    font = pymupdf.Font(fontfile=trovato[0])
                    self.esterni = True
                except Exception:
                    pass
            self.pronti[chiave] = font or pymupdf.Font(BASE.get(nome, BASE["helv"])[chiave[1] + 2 * chiave[2]])
        return self.pronti[chiave]

    def originale(self, pagina, nome, testo):
        """Il carattere contenuto nel PDF, solo se ha davvero tutte le lettere che servono. Quasi sempre il PDF
        ne contiene solo alcune, e a volte con i codici rimescolati: per questo confronto larghezze e disegno."""
        import pymupdf
        chiave = ("pdf", nome, frozenset(testo))
        if chiave in self.pronti:
            return self.pronti[chiave]
        self.pronti[chiave] = None
        try:
            puro = re.sub(r"^[A-Z]{6}\+", "", nome)
            xref = next(f[0] for f in pagina.get_fonts(full=True) if re.sub(r"^[A-Z]{6}\+", "", f[3]) == puro)
            font = pymupdf.Font(fontbuffer=self.doc.extract_font(xref)[3])
            larghezze = {}
            for b in pagina.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_LIGATURES)["blocks"]:
                for riga in b.get("lines", []):
                    for s in riga["spans"]:
                        if re.sub(r"^[A-Z]{6}\+", "", s["font"]) == puro and abs(riga["dir"][0] - 1) < 1e-3:
                            for c in s["chars"]:
                                if c["c"].strip():
                                    larghezze.setdefault(c["c"], (c["bbox"][2] - c["bbox"][0]) / s["size"])
            if len({round(v, 2) for v in larghezze.values()}) < 6 \
                    or any(abs(font.glyph_advance(ord(c)) - v) > .03 for c, v in larghezze.items()):
                return None
            for c in set(testo) - {" "}:
                if not font.has_glyph(ord(c)):
                    return None
                d = pymupdf.open()
                p = d.new_page(width=60, height=60)
                tw = pymupdf.TextWriter(p.rect)
                tw.append((15, 42), c, font=font, fontsize=30)
                tw.write_text(p)
                if p.get_pixmap(colorspace=pymupdf.csGRAY).is_unicolor:
                    return None
            self.pronti[chiave] = font
        except Exception:
            self.pronti[chiave] = None
        return self.pronti[chiave]


# ---------------------------------------------------------------- lettura

def _pulisci_vecchi():
    adesso = time.time()
    for k in [k for k, v in file_caricati.items() if adesso - v["caricato"] > DURATA]:
        del file_caricati[k]


def _righe(p):
    """Pezzi di testo modificabili: parti di riga con lo stesso aspetto. L'ordine e' sempre lo stesso."""
    import pymupdf
    import oggetti as selezione
    righe = []
    for blocco, b in enumerate(selezione.testo_del_foglio(p, "dict", pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE)["blocks"]):
        del_blocco = []
        for riga in b.get("lines", []):
            if abs(riga["dir"][0] - 1) > 1e-3 or abs(riga["dir"][1]) > 1e-3:
                continue                                    # testo girato: si puo' solo cancellare
            ora = None
            for s in riga["spans"]:
                if not s["text"].strip():
                    if ora and s["bbox"][0] - ora["rect"][2] < s["size"]:
                        ora["testo"] += s["text"]
                    continue
                if s.get("alpha", 255) == 0 or not s.get("char_flags", 16) & 48:
                    continue                                # testo invisibile dell'OCR: quello che si vede e' la foto
                stile = (s["font"], round(s["size"], 1), s["color"], s["flags"] & ~1)
                x0, _, x1, _ = s["bbox"]
                base = s["origin"][1]
                if ora and ora["_stile"] == stile and abs(ora["base"] - base) < .5 and x0 - ora["rect"][2] < 1.2 * s["size"]:
                    if not ora["testo"].endswith(" ") and x0 - ora["rect"][2] > .18 * s["size"]:
                        ora["testo"] += " "
                    ora["testo"] += s["text"]
                    ora["rect"][2] = x1
                    continue
                nome = s["font"]
                ora = {"_stile": stile, "blocco": blocco, "testo": s["text"], "rect": [x0, base - .95 * s["size"], x1, base + .28 * s["size"]], "x": s["origin"][0],
                       "base": base, "dim": round(s["size"], 2), "colore": f"#{s['color']:06x}", "carattere": nome,
                       "font": _famiglia(nome, s["flags"]), "originale": originale(nome, s["flags"]), "grassetto": bool(s["flags"] & 16 or re.search("bold|black|heavy", nome, re.I)),
                       "corsivo": bool(s["flags"] & 2 or re.search("italic|oblique", nome, re.I))}
                del_blocco.append(ora)
        for r in del_blocco:
            r["testo"] = r["testo"].replace("\xa0", " ").replace("\xad", "-").rstrip()
            # testo giustificato: piu' righe dello stesso blocco cominciano e finiscono negli stessi punti
            r["giustifica"] = " " in r["testo"] and sum(abs(x["rect"][2] - r["rect"][2]) < 1 and abs(x["rect"][0] - r["rect"][0]) < 1
                                                        for x in del_blocco) >= 2
        righe += del_blocco
    for r in righe:
        del r["_stile"]
    return righe


def _figure(p):
    """Immagini gia' nella pagina. Gli sfondi a tutta pagina non si toccano (sono le scansioni)."""
    area = abs(p.rect)
    uscita = []
    for i in p.get_image_info(xrefs=True):
        x0, y0, x1, y1 = i["bbox"]
        a, b, c, d = i["transform"][:4]
        fondo = x1 - x0 < 3 or y1 - y0 < 3 or (x1 - x0) * (y1 - y0) > .8 * area
        uscita.append({"rect": [x0, y0, x1, y1], "xref": i["xref"], "fondo": fondo,
                       "sposta": bool(i["xref"]) and a > 0 and d > 0 and abs(b) < .01 and abs(c) < .01})
    return uscita


def _apri(id_):
    import salva_pdf
    info = file_caricati.get(id_)
    if info is None:
        raise salva_pdf.Scaduto()
    info["caricato"] = time.time()               # prima di pulire: chi lo sta usando non scade
    _pulisci_vecchi()
    return salva_pdf.apri(info["pdf"], info["nome"])


def _pagina(doc, n):
    """La pagina n, gia' raddrizzata: cosi' le coordinate sono quelle che si vedono."""
    if not 0 <= int(n) < len(doc):
        raise ValueError("Pagina inesistente.")
    p = doc[int(n)]
    if p.rotation:
        import fogli
        p = fogli.raddrizza(p)
    return p


def descrivi(doc, n):
    """Quello che la pagina web deve sapere della pagina n, e i pezzi di testo per il riepilogo dei caratteri."""
    import fogli
    import paragrafi
    import ricercabile
    p = _pagina(doc, n)
    righe, figure = _righe(p), _figure(p)
    for f in figure:
        del f["xref"]
    return ({"w": p.rect.width, "h": p.rect.height, "righe": righe, "figure": figure, "paragrafi": paragrafi.trova(righe), "link": fogli.link_presenti(p),
             "scansione": len(righe) < 3 and any(f["fondo"] and f["rect"][2] - f["rect"][0] > 3 for f in figure),
             "daLeggere": ricercabile.da_leggere(p)},
            [(x["originale"], x["colore"], len(x["testo"])) for x in righe])


@_serializza_pdf
def carica(nome, dati, id_=None):
    import fogli
    import salva_pdf
    _pulisci_vecchi()
    if not nome.lower().endswith(".pdf"):
        raise ValueError(f"«{nome}»: serve un PDF (un Word va prima salvato come PDF).")
    doc = salva_pdf.apri(dati, nome)
    if len(doc) > MAX_PAGINE:
        raise ValueError(f"«{nome}» ha {len(doc)} pagine: qui il massimo è {MAX_PAGINE}. Dividilo prima con «Pagine».")
    firmato = doc.get_sigflags() == 3
    if doc.is_dirty or doc.is_repaired:      # PDF riparato all'apertura: lavoro sulla copia sana
        dati = doc.tobytes(garbage=1)
        doc = salva_pdf.apri(dati, nome)
    rileggi_caratteri()
    pagine, pezzi = [], []
    for n in range(len(doc)):
        pagina, suoi = descrivi(doc, n)
        pagine.append(pagina)
        pezzi += suoi
    id_ = id_ or uuid.uuid4().hex[:12]          # id gia' dato: la pagina sta rimettendo il suo PDF
    file_caricati[id_] = {"nome": nome, "pdf": dati, "caricato": time.time(), "pezzi": pezzi}
    return {"id": id_, "proprieta": fogli.proprieta(doc), "nome": nome, "pagine": pagine, "aspetto": aspetto(pezzi), "famiglie": famiglie(), "firmato": firmato}


# ---------------------------------------------------------------- togliere

def _niente_in_sospeso(p):
    """Applicare le mie cancellazioni applicherebbe anche quelle segnate da altri programmi."""
    import pymupdf
    if any(a.type[0] == pymupdf.PDF_ANNOT_REDACT for a in p.annots() or []):
        raise ValueError(f"A pagina {p.number + 1} ci sono cancellazioni lasciate in sospeso da un altro programma: "
                         "completale o toglile prima.")


def _punto_solo(info, n):
    """Un punto che sta solo dentro l'immagine n: la cancellazione toglie tutte le immagini che tocca."""
    x0, y0, x1, y1 = info[n]["rect"]
    altri = [i["rect"] for k, i in enumerate(info) if k != n]
    for k in (2, 4, 10, 30):
        for a in range(1, k):
            for b in range(1, k):
                x, y = x0 + (x1 - x0) * a / k, y0 + (y1 - y0) * b / k
                if not any(r[0] - .3 < x < r[2] + .3 and r[1] - .3 < y < r[3] + .3 for r in altri):
                    return x, y
    return None


def _togli(p, righe, figure, codici=(), mossi=None):
    """Toglie dal file le righe e le immagini indicate (indici) e gli altri oggetti (codici), e nient'altro.
    Restituisce la pagina, che puo' essere stata riletta."""
    import fogli
    import pymupdf
    import oggetti as selezione
    if not righe and not figure and not codici and not mossi:
        return p
    _niente_in_sospeso(p)
    mossi = {k: v for k, v in (mossi or {}).items() if not (k[:1] == "r" and k[1:].isdigit() and int(k[1:]) in set(righe))}
    a_parte = any(k[:1] == "r" for k in mossi)
    tutte, info = _righe(p) if righe or a_parte else [], _figure(p) if figure else []      # gli indici sono quelli del file di partenza
    codici, figure = list(codici), sorted({n for n in figure if 0 <= n < len(info)})
    coperte = [n for n in figure if _punto_solo(info, n) is None]
    if coperte:
        codici += selezione.immagini(p, [info[n]["rect"] for n in coperte])
        figure = [n for n in figure if n not in coperte]
    testi = selezione.testi_mossi(p, mossi, tutte)
    p = selezione.togli(p, codici, mossi)
    if righe:
        for n in sorted(set(righe)):
            if 0 <= n < len(tutte):
                r = tutte[n]
                x0, x1 = r["rect"][0], r["rect"][2]
                m = min(.12 * r["dim"], (x1 - x0) / 4)        # una striscia sottile: le righe e le parole vicine non si toccano
                p.add_redact_annot(pymupdf.Rect(x0 + m, r["base"] - .30 * r["dim"], x1 - m, r["base"] - .22 * r["dim"]),
                                   fill=False, cross_out=False)
        fogli.ferma_link(p, lambda p=p: p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=0, text=pymupdf.PDF_REDACT_TEXT_REMOVE))
    if figure:
        for n in figure:
            punto = _punto_solo(info, n)
            p.add_redact_annot(pymupdf.Rect(punto[0] - .1, punto[1] - .1, punto[0] + .1, punto[1] + .1), fill=False, cross_out=False)
        fogli.ferma_link(p, lambda p=p: p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=0, text=pymupdf.PDF_REDACT_TEXT_NONE))
    return selezione.sposta_testi(p, testi)


@_serializza_pdf
def oggetti_pagina(id_, pagina):
    """Tutto quello che si puo' scegliere oltre alle scritte e alle immagini semplici: codice, riquadro e tipo."""
    import oggetti as selezione
    p = _pagina(_apri(id_), pagina)
    return selezione.elenco(p, [f["rect"] for f in _figure(p) if not f["fondo"] and f["sposta"]], _righe(p))


@_serializza_pdf
def parole(id_, r):
    """Le parole di una pagina, anche quelle invisibili messe sopra le scansioni: [[parola, x0, y0, x1, y1, riga], …] nell'ordine di lettura."""
    doc = _apri(id_)
    n = int(_num(r.get("pagina"), -1, 1e6, -1))
    if r.get("oggetti"):
        doc = _costruisci(id_, {"oggetti": r["oggetti"], "immagini": r.get("immagini")})[0]
    out, riga, prima = [], -1, None
    for x0, y0, x1, y1, w, blocco, linea, _ in _pagina(doc, n).get_text("words"):
        if (blocco, linea) != prima:
            riga, prima = riga + 1, (blocco, linea)
        out.append([w, round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2), riga])
    return {"parole": out[:20000]}


def _semplice(c):
    """Una lettera senza accento e minuscola; per i legamenti («ﬁ») tutte le lettere che contiene."""
    return "".join(x for x in unicodedata.normalize("NFKD", {"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}.get(c, c))
                   if not unicodedata.combining(x)).casefold()


def _trova(p, testo):
    """I posti in cui c'e' il testo (gia' semplice): per ognuno i riquadri, uno per riga."""
    stretto = lambda t: re.sub(r"[\s\-\xad]", "", "".join(_semplice(c) for c in t))
    if not stretto(testo) and testo.strip() == "" or stretto(testo) not in stretto(p.get_text("text")):
        return []                                        # quasi tutte le pagine finiscono qui, in un attimo
    lettere = []                                         # (lettera, riga, riquadro)
    for b in p.get_text("rawdict", flags=0)["blocks"]:
        for riga in b.get("lines", []):
            mie = [(x, id(riga), c["bbox"]) for s in riga["spans"] for c in s["chars"] for x in (_semplice(c["c"]) or "")]
            while mie and mie[-1][0].isspace():
                mie.pop()
            if not mie:
                continue
            if len(lettere) > 1 and lettere[-1][0] in "-\xad" and lettere[-2][0].isalpha() and mie[0][0].isalpha():
                lettere.pop()                            # parola spezzata a fine riga
            elif lettere:
                lettere.append((" ", None, None))
            lettere += mie
    uniti = []
    for x in lettere:
        if x[0].isspace():
            if uniti and uniti[-1][0] != " ":
                uniti.append((" ", None, None))
        elif x[0] != "\xad":
            uniti.append(x)
    tutto, out, i = "".join(x[0] for x in uniti), [], 0
    while (i := tutto.find(testo, i)) >= 0:
        righe = {}
        for _, riga, q in uniti[i:i + len(testo)]:
            if q:
                a = righe.get(riga)
                righe[riga] = [min(a[0], q[0]), min(a[1], q[1]), max(a[2], q[2]), max(a[3], q[3])] if a else list(q)
        out.append(list(righe.values()))
        i += len(testo)
    return out


@_serializza_pdf
def cerca(id_, r):
    """Dove si trova una parola, nel documento con le modifiche fatte fin qui: [[pagina di partenza, [riquadro, …]], …].
    Non contano maiuscole, accenti e parole spezzate a fine riga."""
    testo = "".join(_semplice(c) for c in " ".join(str(r.get("testo") or "").split())[:200])
    doc = _apri(id_)
    ordine = _ordine(r, len(doc))
    r = {**r, "oggetti": [c for c in r.get("oggetti") or [] if isinstance(c, dict) and c.get("tipo") != "link"]}
    if ha_cambi(r, doc):
        doc = _costruisci(id_, r)[0]
    trovati = []
    for n, vecchia in enumerate(ordine if testo else []):
        ritaglio = (r.get("ritagli") or {}).get(str(vecchia)) or (0, 0)
        for riquadri in _trova(_pagina(doc, n), testo):
            trovati.append([vecchia, [[round(v + float(ritaglio[i % 2]), 2) for i, v in enumerate(q)] for q in riquadri]])
        if len(trovati) >= 5000:
            break
    return {"trovati": trovati}


@_serializza_pdf
def leggi_scansione(id_, pagina):
    """Legge una pagina fotografata: le parole vanno alla pagina web, che alla fine le rimanda tutte insieme."""
    import ricercabile
    doc = _apri(id_)
    if not 0 <= int(pagina) < len(doc):
        raise ValueError("Pagina inesistente.")
    return {"righe": ricercabile.leggi(doc[int(pagina)])}


@_serializza_pdf
def rendi_ricercabile(id_, letto):
    """Aggiunge alle scansioni il testo invisibile. Da qui in poi il PDF di partenza e' questo."""
    import ricercabile
    import salva_pdf
    doc = _apri(id_)
    parole = ricercabile.scrivi(doc, {int(n): righe for n, righe in dict(letto or {}).items()})
    dati = salva_pdf.salva(doc)
    file_caricati[id_].update(pdf=dati, cambiato=True)      # la copia automatica va riscritta (bozze.py)
    return dati, {"parole": parole}


@_serializza_pdf
def sfondo(id_, pagina, righe=(), figure=(), zoom=1.8, codici=(), mossi=None):
    """La pagina come immagine, senza le righe e le immagini che l'utente sta cambiando."""
    import pymupdf
    doc = _apri(id_)
    p = _pagina(doc, pagina)
    p = _togli(p, [int(x) for x in righe], [int(x) for x in figure], codici, mossi)
    z = min(_num(zoom, .3, 4, 1.8), 2600 / max(p.rect.width, p.rect.height))
    pix = p.get_pixmap(matrix=pymupdf.Matrix(z, z))
    return {"img": base64.b64encode(pix.tobytes("jpg", jpg_quality=86)).decode()}


@_serializza_pdf
def figura(id_, pagina, n):
    """Un'immagine del PDF da sola, per mostrarla mentre la si sposta."""
    import pymupdf
    doc = _apri(id_)
    info = _figure(_pagina(doc, pagina))
    if not 0 <= int(n) < len(info) or not info[int(n)]["xref"]:
        raise ValueError("Immagine inesistente.")
    xref = info[int(n)]["xref"]
    pix = pymupdf.Pixmap(doc, xref)
    if pix.colorspace is None or pix.colorspace.n != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    maschera = doc.extract_image(xref).get("smask", 0)
    if maschera:
        m = pymupdf.Pixmap(doc, maschera)
        if (m.width, m.height) == (pix.width, pix.height):
            pix = pymupdf.Pixmap(pymupdf.Pixmap(pix, 0) if pix.alpha else pix, m)
    while max(pix.width, pix.height) > 1600:
        pix.shrink(1)
    return {"img": base64.b64encode(pix.tobytes("png")).decode()}


# ---------------------------------------------------------------- scrivere

def _colore(c, altrimenti=(0, 0, 0)):
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", str(c or ""))
    return tuple(int(m[1][i:i + 2], 16) / 255 for i in (0, 2, 4)) if m else altrimenti


def _num(v, minimo, massimo, altrimenti):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return altrimenti
    return min(massimo, max(minimo, v)) if math.isfinite(v) else altrimenti


def _rettangolo(c):
    import pymupdf
    try:
        r = pymupdf.Rect([float(x) for x in c["rect"]])
    except (KeyError, TypeError, ValueError):
        raise ValueError("Una modifica non ha una posizione valida: ricarica la pagina.") from None
    if r.is_empty or r.is_infinite:
        raise ValueError("Una modifica non ha una posizione valida: ricarica la pagina.")
    return r


def _scrivi(p, font, dim, colore, pezzi, opacita=1, sopra=True, morph=None):
    """pezzi = [(x, y di base, testo)]"""
    import pymupdf
    if not any(t.strip() for _, _, t in pezzi):
        return
    tw = pymupdf.TextWriter(p.rect)
    for x, y, t in pezzi:
        if t.strip():
            tw.append((x, y), t, font=font, fontsize=dim)
    tw.write_text(p, color=colore, opacity=opacita, overlay=sopra, morph=morph)


def _una_riga(c):
    return re.sub(r"[\r\n\t]+", " ", str(c.get("testo") or "")).rstrip()


def _riga_nuova(p, caratteri, vecchia, c):
    testo = _una_riga(c)
    if not testo.strip():
        return
    dim = _num(c.get("dim"), 2, 300, vecchia["dim"])
    font, o = None, vecchia["originale"]
    if not c.get("fontScelto") and all((c.get(k) or False) == (vecchia[k] or False) for k in ("font", "grassetto", "corsivo")):
        font = caratteri.originale(p, vecchia["carattere"], testo)
        if not font and not o["presente"]:
            caratteri.sostituiti.add((o["nome"], o["al_posto"]))
    font = font or caratteri.famiglia(c.get("font"), c.get("grassetto"), c.get("corsivo"))
    x, y = _num(c.get("x"), -5000, 5000, vecchia["x"]), _num(c.get("base"), -5000, 5000, vecchia["base"])
    pezzi, parole = [(x, y, testo)], testo.split(" ")
    if c.get("giustifica") and len(parole) > 1:
        extra = (vecchia["rect"][2] - vecchia["rect"][0] - font.text_length(testo, dim)) / (len(parole) - 1)
        if -.12 * dim <= extra <= .9 * dim:
            pezzi = []
            for parola in parole:
                pezzi.append((x, y, parola))
                x += font.text_length(parola + " ", dim) + extra
    _scrivi(p, font, dim, _colore(c.get("colore")), pezzi)


def _indici(c):
    try:
        return [int(x) for x in c.get("indici") or []]
    except (TypeError, ValueError):
        return []


def _stili(p, caratteri, c, vecchie):
    """Il carattere di ogni stile del paragrafo: quello del PDF se l'aspetto non e' cambiato e ha tutte le lettere."""
    import paragrafi
    testi = {}
    for t, s in paragrafi.taglia(c):
        testi[s] = testi.get(s, "") + t.replace("\n", " ")
    if c.get("capo"):
        s = int(c["capo"].get("stile", 0))
        testi[s] = testi.get(s, "") + str(c["capo"].get("testo") or "")
    out = []
    for i, s in enumerate(c["stili"]):
        font, v = None, vecchie[int(s["riga"])] if 0 <= int(_num(s.get("riga"), -1, 1e6, -1)) < len(vecchie) else None
        if v and i in testi and not s.get("fontScelto") and all((s.get(k) or False) == (v[k] or False) for k in ("font", "grassetto", "corsivo")):
            font = caratteri.originale(p, v["carattere"], testi[i])
            if not font and not v["originale"]["presente"]:
                caratteri.sostituiti.add((v["originale"]["nome"], v["originale"]["al_posto"]))
        out.append(font or caratteri.famiglia(s.get("font"), s.get("grassetto"), s.get("corsivo")))
    return out


def _testo_nuovo(p, caratteri, c, n, tot):
    r = _rettangolo(c)
    dim = _num(c.get("dim"), 2, 300, 12)
    font = caratteri.famiglia(c.get("font"), c.get("grassetto"), c.get("corsivo"))
    passo, prima = _num(c.get("passo"), 1, 900, dim * 1.2), _num(c.get("prima"), 0, 900, dim * .95)
    pezzi = []
    for i, riga in enumerate(list(c.get("righe") or [])[:400]):
        t = str(riga).replace("\t", "    ").replace("{n}", str(n)).replace("{tot}", str(tot))
        x = r.x0
        if c.get("allinea") in (1, 2):
            x += (r.width - font.text_length(t.rstrip(), dim)) * c["allinea"] / 2
        pezzi.append((x, r.y0 + prima + i * passo, t))
    _scrivi(p, font, dim, _colore(c.get("colore")), pezzi, _num(c.get("opacita"), 1, 100, 100) / 100)


def _evidenzia(p, r, colore):
    """Come un evidenziatore vero: il colore si moltiplica con la pagina e il testo sotto resta nero."""
    doc = p.parent
    p.draw_rect(r, color=None, fill=colore, fill_opacity=.97, width=0)       # .97 = stato grafico tutto mio, poi gli cambio fusione
    t, v = doc.xref_get_key(p.xref, "Resources")
    obj, inizio = (int(v.split()[0]), "") if t == "xref" else (p.xref, "Resources/")
    t, v = doc.xref_get_key(obj, inizio + "ExtGState")
    if t == "xref":
        obj, inizio = int(v.split()[0]), ""
        v = doc.xref_object(obj)
    else:
        inizio += "ExtGState/"
    for nome in re.findall(r"/(fitzca\d+)", v):
        t, stato = doc.xref_get_key(obj, inizio + nome)
        x, prima = (int(stato.split()[0]), "") if t == "xref" else (obj, inizio + nome + "/")
        if doc.xref_get_key(x, prima + "ca")[1].startswith(("0.97", ".97")):
            doc.xref_set_key(x, prima + "BM", "/Multiply")


class _Immagini:
    """Le immagini mandate dalla pagina: controllate, con opacita' e rotazione, messe nel PDF una volta sola."""

    def __init__(self, dati):
        self.dati, self.lette, self.pronte, self.xref = dati, {}, {}, {}

    def _leggi(self, id_):
        from PIL import Image
        if id_ not in self.lette:
            try:
                b = base64.b64decode(str(self.dati[id_]).split(",", 1)[1], validate=True)
                im = Image.open(io.BytesIO(b))
                if im.format not in ("PNG", "JPEG") or im.width * im.height > 30_000_000:
                    raise ValueError
                im.load()
            except (KeyError, IndexError, binascii.Error, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                raise ValueError("Un'immagine non è valida: ricaricala.") from None
            self.lette[id_] = b, im
        return self.lette[id_]

    def misure(self, id_):
        im = self._leggi(id_)[1]
        return im.width, im.height

    def pronta(self, id_, opacita=100, angolo=0):
        """(byte, larghezza, altezza) con opacita' e rotazione gia' dentro."""
        from PIL import Image
        k = (id_, round(opacita), round(angolo, 1))
        if k not in self.pronte:
            b, im = self._leggi(id_)
            if k[1] < 100 or k[2] % 360:
                im = im.convert("RGBA")
                if k[2] % 360:
                    im = im.rotate(k[2], expand=True, resample=Image.Resampling.BICUBIC)
                if k[1] < 100:
                    im.putalpha(im.getchannel("A").point(lambda v: round(v * k[1] / 100)))
                f = io.BytesIO()
                im.save(f, "PNG")
                b = f.getvalue()
            self.pronte[k] = (b, im.width, im.height)
        return self.pronte[k]

    def metti(self, p, rett, id_, opacita=100, angolo=0, sopra=True):
        k = (id_, round(opacita), round(angolo, 1))
        if k in self.xref:
            p.insert_image(rett, xref=self.xref[k], keep_proportion=False, overlay=sopra)
        else:
            self.xref[k] = p.insert_image(rett, stream=self.pronta(*k)[0], keep_proportion=False, overlay=sopra)


def _in_pagina(W, H, w, h, angolo, parte):
    """Scala che fa stare un riquadro w x h girato dell'angolo in una parte della pagina."""
    a = math.radians(angolo)
    c, s = abs(math.cos(a)), abs(math.sin(a))
    return parte * min(W / (w * c + h * s), H / (w * s + h * c))


def _filigrana(p, caratteri, immagini, f, cassa):
    import pymupdf
    W, H = cassa.width, cassa.height
    angolo, opacita = _num(f.get("angolo"), -180, 180, 45), _num(f.get("opacita"), 1, 100, 20)
    parte, sopra = _num(f.get("grandezza"), 5, 100, 70) / 100, not f.get("dietro")
    centri = [(W / 2, H / 2)]
    if f.get("mosaico"):
        colonne, righe = (3, 4) if H >= W else (4, 3)
        centri = [(W * (i + .5) / colonne, H * (j + .5) / righe) for j in range(righe) for i in range(colonne)]
        W, H = W / colonne, H / righe
    centri = [(x + cassa.x0, y + cassa.y0) for x, y in centri]
    if f.get("tipo") == "immagine":
        w, h = immagini.misure(f.get("immagine"))
        k = _in_pagina(W, H, w, h, angolo, parte)
        _, gw, gh = immagini.pronta(f.get("immagine"), opacita, angolo)
        for x, y in centri:
            immagini.metti(p, pymupdf.Rect(x - gw * k / 2, y - gh * k / 2, x + gw * k / 2, y + gh * k / 2),
                           f.get("immagine"), opacita, angolo, sopra)
        return
    testo = re.sub(r"\s+", " ", str(f.get("testo") or "")).strip()[:120]
    if not testo:
        raise ValueError("Scrivi il testo della filigrana, oppure toglila.")
    font = caratteri.famiglia(f.get("font") or "helv", f.get("grassetto", True), f.get("corsivo"))
    dim = min(400, 100 * _in_pagina(W, H, font.text_length(testo, 100), 75, angolo, parte))
    largo = font.text_length(testo, dim)
    for x, y in centri:
        _scrivi(p, font, dim, _colore(f.get("colore"), (.5, .5, .5)), [(x - largo / 2, y + .36 * dim, testo)], opacita / 100, sopra,
                (pymupdf.Point(x, y), pymupdf.Matrix(angolo)))


def _tratto(p, c):
    """Penna: la stessa curva della pagina (percorso() in modifica.html), con i punti come frazioni del rettangolo."""
    import pymupdf
    r, punti = _rettangolo(c), []
    for v in (c.get("punti") or [])[:5000]:
        x, y = (_num(v[i] if isinstance(v, (list, tuple)) and len(v) == 2 else None, 0, 1, 0) for i in (0, 1))
        punti.append(pymupdf.Point(r.x0 + x * r.width, r.y0 + y * r.height))
    if not punti:
        return
    s, qui = p.new_shape(), punti[0]
    for a, b in zip(punti[1:], punti[2:]):
        fine = (a + b) * .5
        s.draw_bezier(qui, qui + (a - qui) * (2 / 3), fine + (a - fine) * (2 / 3), fine)
        qui = fine
    s.draw_line(qui, punti[-1] + (.01, 0))
    s.finish(color=_colore(c.get("colore")), width=_num(c.get("spessore"), .1, 30, 1.5), lineCap=1, lineJoin=1, closePath=False)
    s.commit()


def _pagine_di(c, tot):
    """Su quali pagine va un oggetto: la sua, tutte, oppure dalla sua in poi."""
    n = int(_num(c.get("pagina"), -1, 1e6, -1))
    if not 0 <= n < tot:
        return []
    if c.get("tipo") in ("testo", "immagine"):
        return {"tutte": range(tot), "dopo": range(n, tot)}.get(c.get("ripeti"), [n])
    return [n]


def _su_altra(r, A, B):
    """Rettangolo su una pagina di misura diversa: resta vicino allo stesso bordo (o al centro), dentro la pagina.
    A e B sono la parte che si vede delle due pagine (tutta, se non sono ritagliate)."""
    def asse(a, b, prima, dopo):
        meta = (a + b) / 2 / prima
        sposta = 0 if meta < 1 / 3 else dopo - prima if meta > 2 / 3 else (dopo - prima) / 2
        a, b = a + sposta, b + sposta
        sposta = -a if a < 0 else min(0, max(dopo - b, -a))
        return a + sposta, b + sposta
    x0, y0, x1, y1 = r[0] - A.x0, r[1] - A.y0, r[2] - A.x0, r[3] - A.y0
    if abs(A.width - B.width) >= .5 or abs(A.height - B.height) >= .5:
        (x0, x1), (y0, y1) = asse(x0, x1, A.width, B.width), asse(y0, y1, A.height, B.height)
    return [x0 + B.x0, y0 + B.y0, x1 + B.x0, y1 + B.y0]


def _indice(c):
    return int(_num(c.get("indice"), -1, 1e6, -1))


def _ritagli(r, doc, posti):
    """{pagina: rettangolo da tenere}, con i numeri del documento gia' riordinato."""
    import pymupdf
    trovati = {}
    for k, v in (r.get("ritagli") or {}).items():
        n = posti.get(int(_num(k, -1, 1e6, -1)))
        if n is None or not isinstance(v, list) or len(v) != 4:
            continue
        foglio = _pagina(doc, n).rect
        q = pymupdf.Rect(*(_num(x, -1e5, 1e5, 0) for x in v)) & foglio
        if q.is_empty or q.width < 10 or q.height < 10:
            raise ValueError(f"Pagina {n + 1}: il ritaglio è troppo piccolo.")
        if abs(q.width - foglio.width) > .5 or abs(q.height - foglio.height) > .5:
            trovati[n] = q
    return trovati


def _ritaglia(p, q):
    """Accorcia la pagina. Quello che resta fuori viene tolto dal file, non solo nascosto."""
    import fogli
    import pymupdf
    R = p.rect
    _niente_in_sospeso(p)
    for a in list(p.annots() or []):
        if not a.rect.intersects(q):
            p.delete_annot(a)
    for w in list(p.widgets() or []):
        if not w.rect.intersects(q):
            p.delete_widget(w)
    fogli.togli_link(p, lambda z: not z.intersects(q))
    fuori = [pymupdf.Rect(R.x0, R.y0, R.x1, q.y0), pymupdf.Rect(R.x0, q.y1, R.x1, R.y1),
             pymupdf.Rect(R.x0, q.y0, q.x0, q.y1), pymupdf.Rect(q.x1, q.y0, R.x1, q.y1)]
    fuori = [f for f in fuori if f.width > .5 and f.height > .5]
    for f in fuori:
        p.add_redact_annot(f, fill=False, cross_out=False)
    if fuori:
        fogli.ferma_link(p, lambda: p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                                                           graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED))
    angolo = p.cropbox.tl                            # la pagina poteva essere gia' ritagliata
    for nome in ("TrimBox", "BleedBox", "ArtBox"):
        p.parent.xref_set_key(p.xref, nome, "null")
    p.set_cropbox(q + (angolo.x, angolo.y, angolo.x, angolo.y))


def ha_cambi(r, doc):
    return bool(r.get("oggetti") or r.get("filigrana") or r.get("ritagli") or r.get("aggiunte") or r.get("proprieta")
                or (r.get("ordine") is not None and list(r["ordine"]) != list(range(len(doc)))))


@_serializza_pdf
def crea(id_, r):
    import fogli
    import salva_pdf
    chiuso = r.get("protezione")
    if chiuso and not ha_cambi(r, _apri(id_)):
        doc, info = _apri(id_), {}                       # niente di cambiato: serve solo la password
    else:
        doc, info = _costruisci(id_, r)
    dati = salva_pdf.salva(doc)
    return (fogli.proteggi(dati, chiuso) if chiuso else dati), info


@_serializza_pdf
def pagine_nuove(cosa, id_, *altro):
    """cosa = bianca, altro_pdf o ruota (fogli.py)."""
    import fogli
    return getattr(fogli, cosa)(sys.modules[__name__], id_, *altro)


@_serializza_pdf
def attuale(id_):
    """Il PDF di partenza com'e' adesso, con le pagine aggiunte: serve alla pagina web se il programma viene riavviato."""
    _apri(id_)
    return file_caricati[id_]["pdf"]


@_serializza_pdf
def estrai(id_, r):
    """Solo alcune pagine, con le modifiche fatte: un PDF, oppure uno zip con un PDF per pagina."""
    import pymupdf
    import salva_pdf
    doc = _apri(id_)
    ordine = _ordine(r, len(doc))
    e = r.get("estrai") or {}
    scelte = sorted({ordine.index(int(x)) for x in e.get("pagine") or [] if int(x) in ordine})
    if not scelte:
        raise ValueError("Scegli almeno una pagina da estrarre.")
    if ha_cambi(r, doc):                             # i numeri di pagina restano quelli del documento intero
        doc = _costruisci(id_, r)[0]
    base = (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0] or "documento"
    if e.get("separati") and len(scelte) > 1:
        buf, cifre, intero = io.BytesIO(), len(str(len(ordine))), doc.tobytes(garbage=1)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for n in scelte:
                with pymupdf.open(stream=intero, filetype="pdf") as uno:
                    uno.select([n])
                    z.writestr(f"{base}_pagina_{n + 1:0{cifre}d}.pdf", salva_pdf.salva(uno))
        return buf.getvalue(), {"pagine": len(scelte)}, f"{base}_pagine.zip", "application/zip"
    doc.select(scelte)
    gruppi = []
    for n in scelte:
        if gruppi and n == gruppi[-1][1] + 1:
            gruppi[-1][1] = n
        else:
            gruppi.append([n, n])
    nome = "_".join(str(a + 1) if a == b else f"{a + 1}-{b + 1}" for a, b in gruppi)
    nome = f"{base}_pagin{'a' if len(scelte) == 1 else 'e'}_{nome}" if len(nome) < 40 else f"{base}_{len(scelte)}_pagine"
    return salva_pdf.salva(doc), {"pagine": len(scelte)}, nome + ".pdf", "application/pdf"


def _ordine(r, tot):
    """Le pagine rimaste, nell'ordine scelto (numeri del file di partenza)."""
    ordine = list(range(tot)) if r.get("ordine") is None else [int(_num(x, -1, 1e6, -1)) for x in r["ordine"]]
    if not ordine or len(set(ordine)) != len(ordine) or not all(0 <= x < tot for x in ordine):
        raise ValueError("L'ordine delle pagine non è valido: riapri il PDF.")
    return ordine


def _costruisci(id_, r):
    import fogli
    import paragrafi
    import pymupdf
    doc = _apri(id_)
    oggetti = [dict(c) for c in r.get("oggetti") or [] if isinstance(c, dict)]
    filigrana = r.get("filigrana") or None
    if not ha_cambi(r, doc):
        raise ValueError("Non hai ancora cambiato niente.")
    if len(oggetti) > 5000:
        raise ValueError("Troppe modifiche in una volta sola.")
    ordine = _ordine(r, len(doc))
    posti = {vecchio: nuovo for nuovo, vecchio in enumerate(ordine)}
    if ordine != list(range(len(doc))):              # prima le pagine, poi il resto: da qui in poi valgono i numeri nuovi
        fogli.scegli_pagine(doc, ordine, r.get("viene"))
    for c in oggetti:
        c["pagina"] = posti.get(int(_num(c.get("pagina"), -1, 1e6, -1)), -1)
    tot, primi = len(doc), doc.xref_length()
    ritagli = _ritagli(r, doc, posti)
    caratteri, immagini = _Caratteri(doc), _Immagini(r.get("immagini") or {})
    per_pagina, posti_di = {}, {}
    # la misura non cambia raddrizzando la pagina
    casse = [ritagli.get(n) or pymupdf.Rect(0, 0, p.rect.width, p.rect.height) for n, p in enumerate(doc)]
    for c in oggetti:
        for n in _pagine_di(c, tot):
            qui = c
            if n != int(c["pagina"]):
                qui = {**c, "rect": _su_altra(list(_rettangolo(c)), casse[int(c["pagina"])], casse[n])}
            posti_di[id(qui)] = int(c["pagina"])
            per_pagina.setdefault(n, []).append(qui)
    con_filigrana = set()
    if filigrana:
        scelte = filigrana.get("pagine")
        con_filigrana = set(range(tot)) if scelte in (None, "tutte") else {posti[int(x)] for x in scelte if int(x) in posti}
        if not con_filigrana and not scelte:
            raise ValueError("Nessuna delle pagine scelte per la filigrana esiste.")
    for n in sorted(set(per_pagina) | con_filigrana):
        p = _pagina(doc, n)
        miei = per_pagina.get(n, [])
        # leggo tutto prima di togliere: indici e caratteri sono quelli del file di partenza
        vecchie = _righe(p) if any(c.get("tipo") in ("riga", "paragrafo") for c in miei) else []
        info = _figure(p) if any(c.get("tipo") == "figura" for c in miei) else []
        miei = [c for c in miei if not (c.get("tipo") == "riga" and not 0 <= _indice(c) < len(vecchie)
                                        or c.get("tipo") == "figura" and not 0 <= _indice(c) < len(info)
                                        or c.get("tipo") == "paragrafo" and not (_indici(c) and all(0 <= x < len(vecchie) for x in _indici(c))))]
        stili = {id(c): _stili(p, caratteri, c, vecchie) for c in miei if c.get("tipo") == "paragrafo" and str(c.get("testo") or "").strip()}
        for c in miei:
            if c.get("tipo") == "riga":
                caratteri.originale(p, vecchie[_indice(c)]["carattere"], _una_riga(c))
        p = _togli(p, [_indice(c) for c in miei if c.get("tipo") == "riga"] + [x for c in miei if c.get("tipo") == "paragrafo" for x in _indici(c)], [_indice(c) for c in miei if c.get("tipo") == "figura"],
                   [x for c in miei if c.get("tipo") == "disegni" for x in c.get("codici") or []],
                   {k: v for c in miei if c.get("tipo") == "disegni" for k, v in (c.get("mossi") or {}).items()})
        # tolta tutta una scritta, se ne va anche il link che le stava sopra (gli altri link restano)
        vuote = {x for c in miei if c.get("tipo") in ("riga", "paragrafo") and not str(c.get("testo") or "").strip()
                 for x in ([_indice(c)] if c["tipo"] == "riga" else _indici(c))}
        if vuote:
            def scoperto(z):
                sotto = {k for k, v in enumerate(vecchie) if v["rect"][0] < z.x1 and v["rect"][2] > z.x0 and z.y0 < (v["rect"][1] + v["rect"][3]) / 2 < z.y1}
                return sotto and sotto <= vuote
            fogli.togli_link(p, scoperto)
        cancella = [c for c in miei if c.get("tipo") == "cancella"]
        if cancella:
            _niente_in_sospeso(p)
            fogli.togli_link(p, lambda z: any((z & _rettangolo(c)).get_area() > z.get_area() / 2 for c in cancella))
            for c in cancella:
                p.add_redact_annot(_rettangolo(c), fill=_colore(c.get("colore"), (1, 1, 1)), cross_out=False)
            fogli.ferma_link(p, lambda p=p: p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, text=pymupdf.PDF_REDACT_TEXT_REMOVE,
                                                                   graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED))
        if not p.is_wrapped:
            p.wrap_contents()                        # altrimenti seguirei le trasformazioni lasciate aperte dalla pagina
        # «dietro» va in fondo ogni volta: l'ultima messa e' la piu' bassa
        for c in miei[::-1]:
            if c.get("tipo") == "immagine" and c.get("dietro"):
                immagini.metti(p, _rettangolo(c), c.get("immagine"), _num(c.get("opacita"), 1, 100, 100), 0, False)
        if n in con_filigrana and filigrana.get("dietro"):
            _filigrana(p, caratteri, immagini, filigrana, casse[n])
        for c in miei:
            f = info[_indice(c)] if c.get("tipo") == "figura" else None
            if f and not c.get("via") and f["sposta"]:
                p.insert_image(_rettangolo(c), xref=f["xref"], keep_proportion=False)
        for c in miei:
            tipo = c.get("tipo")
            if tipo == "riga":
                _riga_nuova(p, caratteri, vecchie[_indice(c)], c)
            elif tipo == "paragrafo" and id(c) in stili:
                paragrafi.scrivi(p, c, stili[id(c)], [_colore(s.get("colore")) for s in c["stili"]], lambda k, a, b, d, c=c: _num(c.get(k), a, b, d))
            elif tipo == "testo":
                primo = c.get("primo")
                if primo in (None, ""):
                    _testo_nuovo(p, caratteri, c, n + 1, tot)
                else:                                    # la numerazione parte da un numero scelto, dalla prima pagina in cui si vede
                    primo = int(_num(primo, 0, 99999, 1)) - (0 if c.get("ripeti") == "tutte" else posti_di[id(c)])
                    _testo_nuovo(p, caratteri, c, n + primo, tot - 1 + primo)
            elif tipo == "immagine" and not c.get("dietro"):
                immagini.metti(p, _rettangolo(c), c.get("immagine"), _num(c.get("opacita"), 1, 100, 100))
            elif tipo == "evidenzia":
                _evidenzia(p, _rettangolo(c), _colore(c.get("colore"), (1, .9, .2)))
            elif tipo == "tratto":
                _tratto(p, c)
            elif tipo in ("riquadro", "ellisse") or tipo == "linea" and len(c.get("punti") or []) == 2:
                fogli.forma(sys.modules[__name__], p, c)
        if n in con_filigrana and not filigrana.get("dietro"):
            _filigrana(p, caratteri, immagini, filigrana, casse[n])
        for c in miei:
            if c.get("tipo") in ("segna", "nota"):
                fogli.segno(sys.modules[__name__], p, c)
    fogli.metti_link(sys.modules[__name__], doc, [c for c in oggetti if c.get("tipo") == "link"], posti)
    if r.get("proprieta"):
        fogli.metti_proprieta(doc, r["proprieta"])
    for n, q in ritagli.items():
        _ritaglia(_pagina(doc, n), q)
    if caratteri.esterni:
        doc = _riduci_caratteri(doc)
    _spazi_veri(doc, primi)
    return doc, {"modifiche": len(oggetti) + bool(filigrana) + len(ritagli), "pagine": tot, "sostituiti": sorted(caratteri.sostituiti)}


def _spazi_veri(doc, primi):
    """Nei caratteri di Windows spazio e «spazio unificatore» hanno lo stesso disegno, e nel PDF risulterebbe il secondo:
    cercando o copiando due parole non si troverebbero. Vale anche per il trattino. Tocco solo i caratteri aggiunti da me."""
    for x in range(primi, doc.xref_length()):
        t, v = doc.xref_get_key(x, "ToUnicode")
        if t == "xref":
            n = int(v.split()[0])
            vecchio = doc.xref_stream(n) or b""
            nuovo = re.sub(rb"(?i)<00a0>(?=\s*(\n|\r|$))", b"<0020>", vecchio)
            nuovo = re.sub(rb"(?i)<00ad>(?=\s*(\n|\r|$))", b"<002d>", nuovo)
            if nuovo != vecchio:
                doc.update_stream(n, nuovo)


def _riduci_caratteri(doc):
    """Tiene solo le lettere usate. Se anche una sola pagina cambia aspetto, restituisco il documento con i caratteri interi."""
    import pymupdf
    prima = doc.tobytes(garbage=1)
    try:
        doc.subset_fonts()
        with pymupdf.open(stream=prima, filetype="pdf") as a, pymupdf.open(stream=doc.tobytes(garbage=1), filetype="pdf") as b:
            uguali = all(a[i].get_pixmap(dpi=40).samples == b[i].get_pixmap(dpi=40).samples and a[i].get_text() == b[i].get_text()
                         for i in range(len(a)))
    except Exception:
        uguali = False
    return doc if uguali else pymupdf.open(stream=prima, filetype="pdf")
