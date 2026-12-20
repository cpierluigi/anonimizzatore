"""Prepara modulo: trasforma un PDF in un modulo compilabile tutto su questo PC.

carica(nome, dati)  -> anteprime delle pagine, campi gia' presenti e campi trovati da soli
crea(id, campi)     -> il PDF con i campi compilabili

Come trova i campi:
  - righe di trattini bassi «_____» e di puntini «.......» (con la scritta a sinistra come nome);
  - linee disegnate con lo spazio vuoto sopra;
  - celle vuote delle tabelle (nome = intestazione della colonna + numero della riga);
  - caselline ☐ □ (anche quelle di Word in Wingdings) e i quadratini disegnati;
  - elenchi di scelte (‣ • ▪ ➢ a inizio riga, ognuna con uno spazio da riempire): una casella per scelta;
  - piu' righe vuote una sotto l'altra -> un «paragrafo».

Tipi di campo:
  testo      una riga
  paragrafo  piu' righe con INTERLINEA A SCELTA: e' fatto di un campo per riga, messo esattamente
             dove serve (sopra le righe stampate). Nei lettori PDF con gli script quando una riga e' piena il testo
             va a capo da solo nella riga dopo (piccolo script). Senza script (telefono) si scrive riga per riga.
  riquadro   campo unico a piu' righe (interlinea iniziale configurabile)
  spunta     casella da spuntare
  firma      immagine della firma messa sulla pagina, oppure campo vuoto da firmare (immagine o certificato)
  altro      campi gia' presenti di altri tipi (scelte, pulsanti, firme): si possono spostare o togliere

Caratteri: Helvetica (= Arial), Times (= Times New Roman), Courier, con grassetto e corsivo.
Sono i 12 caratteri standard dei PDF: si vedono uguali su ogni computer e telefono senza incorporarli.
MuPDF sa disegnare solo Helv/TiRo/Cour: per gli altri scrivo io il /DA e le risorse /DR; i campi nuovi
sono vuoti, quindi l'aspetto lo disegna il lettore PDF quando si scrive.
"""
import base64
import json
import math
import re
import time
import uuid

file_caricati = {}       # id -> {"nome", "pdf", "caricato"}
DURATA = 3600
MAX_PAGINE = 60
ZOOM = 1.5               # anteprime a 108 dpi

FAMIGLIE = {             # (normale, grassetto, corsivo, grassetto+corsivo): (nome risorsa, BaseFont, font PyMuPDF)
    "helv": [("Helv", "Helvetica", "helv"), ("HeBo", "Helvetica-Bold", "hebo"),
             ("HeOb", "Helvetica-Oblique", "heit"), ("HeBO", "Helvetica-BoldOblique", "hebi")],
    "times": [("TiRo", "Times-Roman", "tiro"), ("TiBo", "Times-Bold", "tibo"),
              ("TiIt", "Times-Italic", "tiit"), ("TiBI", "Times-BoldItalic", "tibi")],
    "cour": [("Cour", "Courier", "cour"), ("CoBo", "Courier-Bold", "cobo"),
             ("CoOb", "Courier-Oblique", "coit"), ("CoBO", "Courier-BoldOblique", "cobi")],
}
DA_A_FONT = {r: (fam, i) for fam, v in FAMIGLIE.items() for i, (r, _, _) in enumerate(v)}
DA_A_FONT.update({"TiIt": ("times", 2), "HeIt": ("helv", 2), "HeBI": ("helv", 3), "CoIt": ("cour", 2), "CoBI": ("cour", 3)})

CASELLE = set("☐□❑❒◻▢⬜❏")
WINGDINGS = {0xF06F, 0xF0A8, 0xF071, 0xF072, 0xA8, 0x6F, 0x71, 0x72}
PUNTI_ELENCO = set("‣•▪➢►▸◦-–")
FF_MULTILINE, FF_DONOTSCROLL, FF_REQUIRED = 1 << 12, 1 << 23, 1 << 1


def _pulisci_vecchi():
    adesso = time.time()
    for k in [k for k, v in file_caricati.items() if adesso - v["caricato"] > DURATA]:
        del file_caricati[k]


# ---------------------------------------------------------------- caricamento

def carica(nome, dati, id_=None):
    import pymupdf
    _pulisci_vecchi()
    if not nome.lower().endswith(".pdf"):
        raise ValueError(f"«{nome}»: serve un PDF (un Word va prima salvato come PDF).")
    import salva_pdf
    doc = salva_pdf.apri(dati, nome)
    if len(doc) > MAX_PAGINE:
        raise ValueError(f"«{nome}» ha {len(doc)} pagine: per i moduli il massimo è {MAX_PAGINE}.")
    if doc.is_dirty or doc.is_repaired:      # PDF riparato all'apertura: lavoro sulla copia sana
        dati = doc.tobytes(garbage=1)
        doc = pymupdf.open(stream=dati, filetype="pdf")
    rotazioni = [p.rotation for p in doc]
    for p in doc:
        p.set_rotation(0)                    # coordinate dei campi = pagina non ruotata
    pagine = []
    for p in doc:
        pix = p.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), annots=False)
        pagine.append({"w": p.rect.width, "h": p.rect.height, "rot": rotazioni[p.number],
                       "linee": [s for s in _segmenti(p)[0] if s[1]-s[0]>35][:2500],
                       "img": base64.b64encode(pix.tobytes("jpg", jpg_quality=85)).decode()})
    esistenti = _campi_esistenti(doc)
    trovati = rileva(doc, esistenti)
    id_ = id_ or uuid.uuid4().hex[:12]
    file_caricati[id_] = {"nome": nome, "pdf": dati, "caricato": time.time()}
    return {"id": id_, "nome": nome, "pagine": pagine, "esistenti": esistenti, "trovati": trovati,
            "aspetto": _aspetto_documento(doc)}


def _aspetto_documento(doc):
    """Caratteri e colori del testo stampato: per vederli e per usarli nei campi."""
    import modifica
    modifica.rileggi_caratteri()
    return modifica.aspetto((modifica.originale(s["font"], s["flags"]), f"#{s['color']:06x}", len(s["text"].strip()))
                            for p in doc for b in p.get_text("dict", flags=0)["blocks"] for r in b.get("lines", []) for s in r["spans"]
                            if s["text"].strip() and s.get("alpha", 255) and s.get("char_flags", 16) & 48)      # non il testo invisibile dell'OCR


def _leggi_da(da):
    """'0 0 1 rg /HeBo 11 Tf' -> (risorsa, dimensione, colore #rrggbb)."""
    m = re.search(r"/([^\s/]+)\s+([\d.]+)\s+Tf", da or "")
    risorsa, dim = (m.group(1), float(m.group(2))) if m else ("Helv", 0.0)
    colore = "#000000"
    m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", da or "")
    if m:
        colore = "#" + "".join(f"{round(float(v) * 255):02x}" for v in m.groups())
    else:
        m = re.search(r"([\d.]+)\s+g\b", da or "")
        if m:
            colore = "#" + f"{round(float(m.group(1)) * 255):02x}" * 3
    return risorsa, dim, colore


def _da_del_campo(doc, xref):
    """Il /DA puo' stare sul widget, sul campo padre o nell'AcroForm."""
    x = xref
    for _ in range(5):
        t, v = doc.xref_get_key(x, "DA")
        if t == "string":
            return v
        t, par = doc.xref_get_key(x, "Parent")
        if t != "xref":
            break
        x = int(par.split()[0])
    t, v = doc.xref_get_key(doc.pdf_catalog(), "AcroForm/DA")
    return v if t == "string" else ""


def _script(doc, xref, evento):
    """Lo script di un evento (F = formato, K = tasti): sta sul riquadro o sul campo che lo contiene."""
    for x in {xref, _campo_pdf(doc, xref)}:
        t, v = doc.xref_get_key(x, f"AA/{evento}/JS")
        if t == "xref":
            n = int(v.split()[0])
            v = doc.xref_stream(n).decode("latin1") if doc.xref_is_stream(n) else doc.xref_object(n)
        if t in ("xref", "string"):
            return v.replace("\0", "")
    return ""


def _campi_esistenti(doc):
    import pymupdf
    campi = []
    for p in doc:
        for w in p.widgets():
            r = w.rect
            campo = _campo_pdf(doc, w.xref)
            t, aiuto = doc.xref_get_key(campo, "TU")
            base = {"xref": w.xref, "pagina": p.number, "rect": [r.x0, r.y0, r.x1, r.y1],
                    "nome": w.field_name or "", "obbligatorio": bool(w.field_flags & FF_REQUIRED),
                    "soloLettura": bool(w.field_flags & FF_SOLO_LETTURA), "suggerimento": aiuto if t == "string" else ""}
            if doc.xref_get_key(campo, "AnonRipetuto")[1] == "true":
                base["legame"] = f"p{campo}"
            if w.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT:
                risorsa, dim, colore = _leggi_da(_da_del_campo(doc, w.xref))
                fam, stile = DA_A_FONT.get(risorsa, (None, 0))
                t, q = doc.xref_get_key(w.xref, "Q")
                base.update({
                    "tipo": "riquadro" if w.field_flags & FF_MULTILINE else "caselle" if w.field_flags & FF_CASELLE else "testo",
                    "font": fam or "orig:" + risorsa, "grassetto": stile in (1, 3), "corsivo": stile in (2, 3),
                    "dim": dim, "colore": colore, "allinea": int(q) if t == "int" else 0,
                    **dict(zip(("formato", "decimali"), _formato_letto(doc, w.xref))), "calcolo": _calcolo_letto(doc, w.xref),
                    "maxlen": w.text_maxlen or 0, "valore": w.field_value or ""})
                if base["tipo"] == "riquadro":
                    tipo, passo = doc.xref_get_key(_campo_pdf(doc,w.xref),"AnonPasso")
                    if tipo in ("int","float"):
                        base["interlinea"] = float(passo)
                    for key, prop in [("AnonRighe","righeLibere"),("AnonOffset","scarto")]:
                        kind, val = doc.xref_get_key(_campo_pdf(doc,w.xref),key)
                        if kind in ("int","float"):
                            base[prop] = float(val)
                    if doc.xref_get_key(_campo_pdf(doc,w.xref),"AnonUnico")[1] == "true":
                        base["unico"] = True
            elif w.field_type in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX) and not (w.field_flags & ((1<<21)|(1<<18))) and all(isinstance(s,str) for s in (w.choice_values or [])):
                base.update(tipo="menu" if w.field_type == pymupdf.PDF_WIDGET_TYPE_COMBOBOX else "lista",
                            opzioni=w.choice_values or [], valore=w.field_value or "")
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON and doc.xref_get_key(_campo_pdf(doc,w.xref),"AnonGruppo")[1]=="true":
                base.update(tipo="radio",gruppo=w.field_name,nome=doc.xref_get_key(w.xref,"Contents")[1],
                            selezionato=doc.xref_get_key(w.xref,"AS")[1] != "/Off")
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                base.update(tipo="spunta", bordo=bool(w.border_color and w.border_width),
                            segno="x" if doc.xref_get_key(w.xref,"MK/CA")[1] == "8" else "v",
                            selezionato=doc.xref_get_key(w.xref,"AS")[1] not in ("null","/Off"))
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE and doc.xref_get_key(campo, "V")[0] == "null":
                base.update(tipo="firma", modo="digitale")
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_BUTTON and base["nome"].endswith(CODA_IMMAGINE) \
                    and "buttonImportIcon" in doc.xref_get_key(w.xref, "A/JS")[1]:
                base.update(tipo="firma", modo="carica", nome=base["nome"][:-len(CODA_IMMAGINE)])
            else:
                base.update({"tipo": "altro", "descrizione": w.field_type_string})
            campi.append(base)
    return _collega_calcoli_letti(doc, _ricomponi_riquadri(doc, campi))


def _ricomponi_riquadri(doc, campi):
    """Un riquadro libero nel PDF e' fatto di una riga per campo: qui torna un campo solo (con i suoi «membri»)."""
    gruppi = {}
    for c in campi:
        m = re.fullmatch(r"(.*) riga (\d+)", c["nome"], re.S) if c["tipo"] == "testo" else None
        t, v = doc.xref_get_key(_campo_pdf(doc, c["xref"]), "AnonBlocco") if m else ("null", "")
        if t == "array":
            gruppi.setdefault((c["pagina"], m.group(1), v), []).append((int(m.group(2)), c))
    via, al_posto = set(), {}
    for (_, nome, v), righe in gruppi.items():
        try:
            *rect, passo, libere, scarto, n = [float(x) for x in v.strip("[]").split()]
        except ValueError:
            continue
        righe.sort(key=lambda r: r[0])
        if [k for k, _ in righe] != list(range(1, int(n) + 1)) or len(rect) != 4:
            continue                             # righe tolte o aggiunte da un altro programma: restano separate
        primo = righe[0][1]
        via.update(id(c) for _, c in righe)
        al_posto[id(min((c for _, c in righe), key=campi.index))] = {
            **primo, "tipo": "riquadro", "nome": nome, "rect": rect, "interlinea": passo, "righeLibere": int(libere), "scarto": scarto,
            "valore": "\n".join(c["valore"] for _, c in righe).rstrip("\n"), "membri": [c["xref"] for _, c in righe]}
    return [al_posto.get(id(c), c) for c in campi if id(c) not in via or id(c) in al_posto]


# ---------------------------------------------------------------- riconoscimento

def _righe_visive(page):
    """Tutti i caratteri della pagina raggruppati per riga (stessa linea di base), da sinistra a destra."""
    car = []
    for b in page.get_text("rawdict", flags=0)["blocks"]:
        for l in b.get("lines", []):
            if abs(l["dir"][1]) > 0.1:          # testo storto o verticale: non mi serve
                continue
            for s in l["spans"]:
                for c in s["chars"]:
                    car.append({"c": c["c"], "x0": c["bbox"][0], "x1": c["bbox"][2], "y0": c["bbox"][1],
                                "y1": c["bbox"][3], "base": c["origin"][1], "dim": s["size"], "font": s["font"]})
    car.sort(key=lambda c: (round(c["base"]), c["x0"]))
    righe = []
    for c in sorted(car, key=lambda c: c["base"]):
        if righe and abs(righe[-1]["base"] - c["base"]) <= 2:
            righe[-1]["car"].append(c)
        else:
            righe.append({"base": c["base"], "car": [c]})
    for r in righe:
        r["car"].sort(key=lambda c: c["x0"])
        r["dim"] = max((c["dim"] for c in r["car"] if not c["c"].isspace()), default=10)
    return righe


def _testo(caratteri):
    out, prec = "", None
    for c in caratteri:
        if prec is not None and c["x0"] - prec["x1"] > 0.25 * c["dim"] and not out.endswith(" "):
            out += " "
        out += c["c"]
        prec = c
    return re.sub(r"\s+", " ", out.replace("\u2028", " ")).strip()


def nome_valido(testo):
    """Nomi dei campi: niente punti (separano i livelli), parentesi e barre rovesciate (rompono il PDF)."""
    t = re.sub(r"[().\\\[\]{}<>]+", " ", str(testo or ""))
    return re.sub(r"\s+", " ", t).strip()[:60]


def _nome_pulito(testo, riserva):
    t = re.sub(r"[_.…:;•‣▪➢►*()\\\[\]{}<>]+", " ", testo or "")
    t = re.sub(r"\s+", " ", t).strip(" -–/()")
    parole = t.split(" ")
    t = " ".join(parole[-5:]) if len(parole) > 5 else t
    return (t[:40].strip() or riserva)


def _vicini_a_sinistra(car, salto=20):
    """I caratteri attaccati (senza grandi spazi vuoti) che stanno subito a sinistra."""
    out = []
    for c in reversed(car):
        if _casella(c):
            break
        if out and out[0]["x0"] - c["x1"] > salto:
            break
        out.insert(0, c)
    return out[-40:]


def _casella(c):
    return c["c"] in CASELLE or ("wingding" in c["font"].lower() and ord(c["c"]) in WINGDINGS)


def _segmenti(page):
    """Linee orizzontali e verticali disegnate (anche come rettangoli sottilissimi) e quadratini."""
    oriz, vert, quadrati = [], [], []

    def bianco(col):
        return col is not None and len(col) >= 3 and min(col[:3]) > 0.9

    for dr in page.get_drawings():
        tratto = "s" in (dr.get("type") or "") and not bianco(dr.get("color"))
        pieno = "f" in (dr.get("type") or "") and dr.get("fill") is not None and not bianco(dr.get("fill"))
        if not (tratto or pieno):
            continue                         # linee bianche o invisibili: non si vedono, non contano
        for it in dr["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.8 and abs(a.x - b.x) > 8:
                    oriz.append([min(a.x, b.x), max(a.x, b.x), (a.y + b.y) / 2])
                elif abs(a.x - b.x) < 0.8 and abs(a.y - b.y) > 4:
                    vert.append([(a.x + b.x) / 2, min(a.y, b.y), max(a.y, b.y)])
            elif it[0] == "re":
                r = it[1]
                if r.height <= 1.6 and r.width > 8:
                    oriz.append([r.x0, r.x1, (r.y0 + r.y1) / 2])
                elif r.width <= 1.6 and r.height > 4:
                    vert.append([(r.x0 + r.x1) / 2, r.y0, r.y1])
                elif 5 <= r.width <= 18 and abs(r.width - r.height) <= 1.5 and tratto:
                    quadrati.append(r)
                elif r.width > 8 and r.height > 4 and tratto:
                    # rettangolo con il bordo: i suoi 4 lati contano come linee (tabelle fatte di riquadri)
                    oriz += [[r.x0, r.x1, r.y0], [r.x0, r.x1, r.y1]]
                    vert += [[r.x0, r.y0, r.y1], [r.x1, r.y0, r.y1]]
            elif it[0] == "qu":
                q = it[1].rect
                if 5 <= q.width <= 18 and abs(q.width - q.height) <= 1.5 and tratto:
                    quadrati.append(q)
    vert = [[x, a, b] for a, b, x in _unisci_segmenti([[a, b, x] for x, a, b in vert])]
    return _unisci_segmenti(oriz), vert, quadrati


def _unisci_segmenti(seg):
    """[inizio, fine, posizione]: pezzi sulla stessa linea e attaccati -> un segmento solo."""
    out = []
    for s in sorted(seg, key=lambda s: (round(s[2]), s[0])):
        if out and abs(out[-1][2] - s[2]) < 0.8 and s[0] <= out[-1][1] + 1.5:
            out[-1][1] = max(out[-1][1], s[1])
        else:
            out.append(list(s))
    return out


def _celle_tabella(oriz, vert):
    """Celle formate da linee orizzontali e verticali (griglia)."""
    xs = sorted({round(v[0], 0) for v in vert})
    ys = sorted({round(o[2], 0) for o in oriz})

    def ha_oriz(y, x0, x1):
        return any(abs(o[2] - y) <= 1.5 and o[0] <= x0 + 2 and o[1] >= x1 - 2 for o in oriz)

    def ha_vert(x, y0, y1):
        return any(abs(v[0] - x) <= 1.5 and v[1] <= y0 + 2 and v[2] >= y1 - 2 for v in vert)

    celle = []
    for i, y0 in enumerate(ys):
        for y1 in ys[i + 1:]:
            if y1 - y0 < 9:
                continue
            trovata = False
            for j, x0 in enumerate(xs):
                if not ha_vert(x0, y0, y1):
                    continue
                for x1 in xs[j + 1:]:
                    if x1 - x0 < 12 or not ha_vert(x1, y0, y1):
                        continue
                    if ha_oriz(y0, x0, x1) and ha_oriz(y1, x0, x1):
                        celle.append([x0, y0, x1, y1])
                        trovata = True
                    break                    # la cella piu' stretta che parte da x0
            if trovata:
                break                        # la riga piu' bassa che chiude le celle
    return celle


def rileva(doc, esistenti=()):
    """Campi trovati da soli in tutte le pagine (senza quelli che coprono campi gia' presenti)."""
    tutti = []
    for page in doc:
        tutti += _rileva_pagina(page)
    occupati = [(e["pagina"], e["rect"]) for e in esistenti]
    out = [c for c in tutti if not any(pg == c["pagina"] and _sovrapposti(r, c["rect"]) for pg, r in occupati)]
    for c in out:
        if c["tipo"] == "spunta":
            c["bordo"] = False                  # il quadratino e' gia' stampato: non ne disegno un altro sopra
    _nomi_unici(out, {e["nome"] for e in esistenti})
    return out


def _sovrapposti(a, b, quota=0.3):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
    return ix * iy / area > quota


def _nomi_unici(campi, gia):
    usati = set(gia)
    for c in campi:
        base, n = c["nome"], 2
        while c["nome"] in usati:
            c["nome"] = f"{base} {n}"
            n += 1
        usati.add(c["nome"])


def _nuovo(pagina, rect, tipo, nome, dim=11, **altro):
    c = {"xref": None, "pagina": pagina, "rect": [round(v, 2) for v in rect], "tipo": tipo, "nome": nome,
         "font": "helv", "grassetto": False, "corsivo": False, "dim": dim, "colore": "#000000",
         "allinea": 0, "formato": "libero", "maxlen": 0, "obbligatorio": False}
    c.update(altro)
    return c


def _rileva_pagina(page):
    righe = _righe_visive(page)
    oriz, vert, quadrati = _segmenti(page)
    W, H = page.rect.width, page.rect.height
    campi, n = [], page.number

    def testo_sopra(x0, x1, y, distanza=80):
        """Testo della riga subito sopra (per i nomi dei campi senza etichetta a sinistra)."""
        for r in reversed(righe):
            if y - distanza < r["base"] < y - 4:
                parte = [c for c in r["car"] if c["x1"] > x0 - 4 and c["x0"] < x1 + 4]
                t = _testo(parte)
                if t and not set(t) <= set("_.… "):
                    return t
        return ""

    def spazio_sopra(x0, x1, fondo, altezza):
        """Altezza libera sopra a una riga da riempire (fino al testo della riga sopra)."""
        cima = fondo - altezza
        for r in righe:
            if fondo - altezza - 20 < r["base"] < fondo - 3:
                for c in r["car"]:
                    if c["x1"] > x0 and c["x0"] < x1 and not c["c"].isspace() and c["c"] not in "_.…":
                        cima = max(cima, c["base"] + 0.22 * c["dim"])
        return cima

    # 1) trattini bassi e puntini
    for r in righe:
        car = r["car"]
        corse, i = [], 0
        while i < len(car):
            c = car[i]
            if c["c"] in "_.…":
                j = i
                while j + 1 < len(car) and car[j + 1]["c"] in "_.… " and car[j + 1]["x0"] - car[j]["x1"] < 3:
                    j += 1
                pezzo = car[i:j + 1]
                while pezzo and pezzo[-1]["c"] == " ":
                    pezzo.pop()
                segni = [x for x in pezzo if x["c"] != " "]
                larg = pezzo[-1]["x1"] - pezzo[0]["x0"] if pezzo else 0
                sotto = sum(x["c"] == "_" for x in segni)
                punti = sum(x["c"] in ".…" for x in segni)
                if larg >= 18 and (sotto >= 3 or punti >= 6):
                    corse.append((i, i + len(pezzo) - 1))
                i = j + 1
            else:
                i += 1
        prima = 0
        for a, b in corse:
            x0, x1 = car[a]["x0"], car[b]["x1"]
            dim = car[a]["dim"]
            fondo = r["base"] + 0.2 * dim
            alt = min(max(dim * 1.7, 14), 22)
            cima = spazio_sopra(x0, x1, fondo, alt)
            etichetta = _testo([c for c in car[prima:a] if c["c"] not in "_"])
            prima = b + 1
            if not etichetta.strip(" .…:"):
                etichetta = ""
            campi.append({**_nuovo(n, [x0, max(cima, fondo - alt), x1, fondo], "testo",
                                   _nome_pulito(etichetta, ""), dim=round(min(max(r["dim"], 9), 12))),
                          "_riga": r, "_etichetta": bool(etichetta), "_inizio": a})

    # 2) celle vuote delle tabelle
    celle = _celle_tabella(oriz, vert)
    for cella in celle:
        x0, y0, x1, y1 = cella
        if x1 - x0 > 0.95 * W or y1 - y0 > 80:
            continue
        dentro = [c for r in righe for c in r["car"]
                  if c["x0"] >= x0 - 1 and c["x1"] <= x1 + 1 and y0 - 1 <= c["base"] <= y1 + 1 and not c["c"].isspace()]
        if dentro and not all(c["c"] in "_.…" for c in dentro):
            # cella con solo un'etichetta che finisce con «:» e tanto spazio a destra
            fine = max(c["x1"] for c in dentro)
            t = _testo(sorted(dentro, key=lambda c: c["x0"]))
            if t.endswith(":") and x1 - fine > max(60, 0.45 * (x1 - x0)):
                campi.append(_nuovo(n, [fine + 3, y0 + 1, x1 - 1, y1 - 1], "testo", _nome_pulito(t, "Campo")))
            continue
        if any(_sovrapposti(cella, c["rect"], 0.2) for c in campi):
            continue
        # nome: intestazione della colonna (cella sopra con testo) + etichetta della riga (prima cella a sinistra)
        colonna = ""
        for r in reversed(righe):
            if r["base"] < y0:
                t = _testo([c for c in r["car"] if c["x0"] >= x0 - 1 and c["x1"] <= x1 + 1])
                if t and not set(t) <= set("_.… "):
                    colonna = t
                    break
        riga = _testo([c for r in righe if y0 <= r["base"] <= y1 for c in r["car"] if c["x1"] <= x0 + 1][-12:])
        nome = _nome_pulito((colonna + " " + riga).strip(), "Cella")
        campi.append({**_nuovo(n, [x0 + 1, y0 + 1, x1 - 1, y1 - 1], "testo", nome,
                               dim=11 if y1 - y0 >= 18 else max(7, round((y1 - y0) * 0.6))), "_cella": True})

    # 3) linee disegnate con lo spazio libero sopra
    for x0, x1, y in oriz:
        if x1 - x0 < 36 or y < 0.04 * H or y > 0.97 * H:
            continue
        if any(x0 - 2 <= c[0] and c[2] <= x1 + 2 and
               min(abs(c[1] - y), abs(c[3] - y)) <= 2 for c in celle):
            continue                                       # e' il bordo di una cella
        if any(abs(v[0] - x0) < 2 and v[1] < y - 2 and v[2] >= y - 1 for v in vert) and \
                any(abs(v[0] - x1) < 2 and v[1] < y - 2 and v[2] >= y - 1 for v in vert):
            continue                                       # fondo di un riquadro chiuso
        alt = 18
        sopra = [c for rr in righe for c in rr["car"]
                 if c["x1"] > x0 and c["x0"] < x1 and y - alt < c["base"] <= y + 1 and not c["c"].isspace()]
        if sum(c["x1"] - c["x0"] for c in sopra) > 0.2 * (x1 - x0):
            continue                                       # e' una sottolineatura di testo
        if any(_sovrapposti([x0, y - alt, x1, y], c["rect"], 0.3) for c in campi):
            continue
        cima = spazio_sopra(x0, x1, y, alt)
        eti = [rr for rr in righe if abs(rr["base"] - y) < 6]
        etichetta = _testo([c for rr in eti for c in rr["car"] if c["x1"] <= x0 + 1][-30:])
        # Separatore subito sotto un titolo grande, senza etichetta né righe successive.
        if (not etichetta.strip() and x1 - x0 > W * .6
                and any(16 <= y - r["base"] <= 32 and r["dim"] >= 15
                        and r["car"] and abs(r["car"][0]["x0"] - x0) < 6 for r in righe)
                and not any(abs(a - x0) < 4 and abs(b - x1) < 4 and 8 < yy - y < 50
                            for a, b, yy in oriz)):
            continue
        campi.append({**_nuovo(n, [x0, max(cima, y - alt), x1, y - 0.5], "testo", _nome_pulito(etichetta, "")),
                      "_etichetta": bool(etichetta.strip())})

    # 4) caselle da spuntare
    for r in righe:
        for k, c in enumerate(r["car"]):
            if _casella(c):
                lato = max(c["x1"] - c["x0"], 8)
                cx, cy = (c["x0"] + c["x1"]) / 2, r["base"] - 0.35 * c["dim"]
                destra = _testo([d for d in r["car"][k + 1:k + 60] if not _casella(d)])
                sinistra = _testo(_vicini_a_sinistra(r["car"][:k]))
                campi.append(_nuovo(n, [cx - lato / 2, cy - lato / 2, cx + lato / 2, cy + lato / 2], "spunta",
                                    _nome_pulito(destra or sinistra, "Casella")))
    for q in quadrati:
        if any(_sovrapposti([q.x0, q.y0, q.x1, q.y1], c["rect"], 0.2) for c in campi):
            continue
        rr = [x for x in righe if q.y0 - 3 < x["base"] < q.y1 + 4]
        fine = min((z.x0 for z in quadrati if z.x0 > q.x1 and abs(z.y0 - q.y0) < 5), default=W)
        destra = _testo([d for x in rr for d in x["car"] if q.x1 < d["x0"] < fine][:40])
        sinistra = _testo(_vicini_a_sinistra(sorted([d for x in rr for d in x["car"] if d["x1"] < q.x0], key=lambda d: d["x0"])))
        campi.append(_nuovo(n, [q.x0, q.y0, q.x1, q.y1], "spunta", _nome_pulito(destra or sinistra, "Casella")))

    # 5) elenchi di scelte: righe che iniziano con lo stesso punto elenco e hanno uno spazio da riempire
    per_punto = {}
    for c in campi:
        r = c.get("_riga")
        if c["tipo"] != "testo" or not r:
            continue
        primi = [x for x in r["car"] if not x["c"].isspace()]
        if primi and primi[0]["c"] in PUNTI_ELENCO and primi[0]["x1"] < c["rect"][0]:
            per_punto.setdefault(primi[0]["c"], {})[id(r)] = (r, primi[0])
    for punto, gruppo in per_punto.items():
        if len(gruppo) < 2:
            continue
        for r, p in gruppo.values():
            cy_riga = r["base"] - 0.35 * p["dim"]
            if any(c["tipo"] == "spunta" and c["rect"][1] - 4 <= cy_riga <= c["rect"][3] + 4 and c["rect"][2] <= p["x1"] + 30
                   for c in campi):
                continue                     # la casella c'e' gia' (disegnata o carattere)
            lato = min(max(p["dim"] * 1.1, 9), 13)
            cx, cy = (p["x0"] + p["x1"]) / 2, r["base"] - 0.35 * p["dim"]
            testo = _testo([x for x in r["car"] if x["x0"] > p["x1"] and x["c"] not in "_"])
            campi.append(_nuovo(n, [cx - lato / 2, cy - lato / 2, cx + lato / 2, cy + lato / 2], "spunta",
                                _nome_pulito(testo, "Scelta")))

    # 6) righe vuote una sotto l'altra (stessa larghezza, passo regolare) -> paragrafo
    campi = _paragrafi(campi)

    # nomi mancanti: testo sopra (o il nome del campo subito sopra nella stessa colonna), altrimenti «Campo»
    for c in sorted(campi, key=lambda c: c["rect"][1]):
        if not c["nome"]:
            sopra = [d for d in campi if d["nome"] and d is not c and abs(d["rect"][0] - c["rect"][0]) < 8
                     and abs(d["rect"][2] - c["rect"][2]) < 8 and 0 < c["rect"][1] - d["rect"][1] < 50]
            if sopra:
                c["nome"] = max(sopra, key=lambda d: d["rect"][1])["nome"]
                continue
            c["nome"] = _nome_pulito(testo_sopra(c["rect"][0], c["rect"][2], c.get("_cima", c["rect"][1])), "Campo")
        for k in [k for k in c if k.startswith("_")]:
            del c[k]
    campi.sort(key=lambda c: (round(c["rect"][1] / 4), c["rect"][0]))
    return campi


def _paragrafi(campi):
    linee = sorted([c for c in campi if c["tipo"] == "testo"], key=lambda c: c["rect"][3])
    usate, nuovi = set(), []
    for i, a in enumerate(linee):
        if id(a) in usate or a.get("_cella"):
            continue
        gruppo = [a]
        for b in linee[i + 1:]:
            if id(b) in usate or b.get("_etichetta") or b.get("_cella"):
                continue
            ult = gruppo[-1]
            passo = b["rect"][3] - ult["rect"][3]
            if abs(b["rect"][0] - a["rect"][0]) > 8 or abs(b["rect"][2] - a["rect"][2]) > 8:
                continue
            if not 11 <= passo <= 30:
                if passo > 30:
                    break
                continue
            if len(gruppo) >= 2 and abs(passo - (gruppo[1]["rect"][3] - gruppo[0]["rect"][3])) > 3:
                break
            gruppo.append(b)
        if len(gruppo) < 2:
            continue
        for g in gruppo:
            usate.add(id(g))
        passo = (gruppo[-1]["rect"][3] - gruppo[0]["rect"][3]) / (len(gruppo) - 1)
        x0 = min(g["rect"][0] for g in gruppo)
        x1 = max(g["rect"][2] for g in gruppo)
        fondo = gruppo[-1]["rect"][3]
        nuovi.append({**_nuovo(a["pagina"], [x0, fondo - passo * len(gruppo), x1, fondo], "paragrafo",
                               a["nome"], dim=a["dim"]), "righe": len(gruppo), "interlinea": round(passo, 2),
                      "_cima": a["rect"][1]})
    return [c for c in campi if id(c) not in usate] + nuovi


# ---------------------------------------------------------------- creazione

def _js_paragrafo(prefisso, i, n, dim, larghezza, famiglia, stile, blocco=False):
    """Script per la riga i (1..n) di un paragrafo fatto di righe separate.

    Restituisce (tasti, convalida):
      tasti     mentre scrivi in fondo alla riga e la riga e' piena: l'ultima parola passa alla riga
                sotto (se e' vuota) e il cursore la segue;
      convalida quando lasci la riga (anche dopo un «incolla», una cancellazione o una modifica in mezzo):
                ridistribuisce il testo di questa riga e di quelle sotto come un paragrafo continuo
                (le righe sotto risalgono se c'e' posto). Se non ci sta tutto, l'ultima riga tiene il resto
                cosi' com'e' (senza spazi aggiunti) e il lettore fa un bip.
    Con «blocco» (riquadro libero, per esempio sopra una tabella) ogni riga resta al suo posto: quelle sotto
    non risalgono mai e si spostano solo le parole che non entrano.
    """
    import pymupdf
    f = pymupdf.Font(FAMIGLIE[famiglia][stile][2])
    larg = {}
    for b in range(32, 256):
        try:
            ch = bytes([b]).decode("cp1252")
        except UnicodeDecodeError:
            continue
        larg[ord(ch)] = round(f.glyph_advance(ord(ch)) * 1000)
    medio = round(f.glyph_advance(ord("n")) * 1000)
    comune = (
        "var P=%s,N=%d,I=%d,FS=%s,MAX=%s,L=%s;"
        "function w(s){var t=0;for(var k=0;k<s.length;k++){var v=L[s.charCodeAt(k)];t+=(v===undefined?%d:v);}return t*FS/1000;}"
        # Memoria del solo separatore fra righe, locale al documento e alla sessione.
        "var sep=this.__anonSep||(this.__anonSep={});"
        "function capo(s,n){var out=[],k=I;while(k<N&&w(s)>MAX){"
        "var j=0,t=0,sp=-1;while(j<s.length){var u=s.charAt(j);"
        "if(u===' '&&j>0){sp=j;}t+=w(u);if(t>MAX){break;}j++;}"
        "if(sp>0&&s.slice(0,sp).replace(/ /g,'')!==''){j=sp;sep[P+k]=' ';}"
        "else{j=Math.max(1,j);sep[P+k]='';}"
        "out.push(s.slice(0,j));s=s.slice(j+sep[P+k].length);k++;}"
        "out.push(s);if(w(s)>MAX){app.beep(0);}return out;}"
    ) % (json.dumps(prefisso), n, i, round(dim, 2), round(larghezza, 2), json.dumps(larg, separators=(",", ":")), medio)
    tasti = comune + (
        # la riga sotto ha appena ricevuto la parola spostata e il lettore PDF l'ha selezionata tutta:
        # il primo tasto va aggiunto in fondo invece di sostituirla
        "var pc=this.__anonCoda;"
        # chi scrive veloce: il tasto arriva ancora qui mentre il cursore sta passando alla riga sotto
        "if(!event.willCommit&&pc&&pc.da===event.target.name&&event.value===pc.r&&event.change.length===1"
        "&&event.selStart>=event.value.length&&new Date().getTime()-pc.q<400){"
        "var gs=this.getField(pc.f);if(gs&&gs.valueAsString===pc.t){"
        "pc.t+=event.change;pc.q=new Date().getTime();event.change='';gs.value=pc.t;return;}}"
        "if(!event.willCommit&&pc&&pc.f===event.target.name){this.__anonCoda=null;"
        "if(event.value===pc.t&&event.selStart===0&&event.selEnd===event.value.length&&event.change.length===1)"
        "{event.selStart=event.value.length;event.selEnd=event.value.length;}}"
        "if(!event.willCommit&&I<N){var nuovo=AFMergeChange(event);"
        "if(w(nuovo)>MAX&&event.change.length>0&&event.change.length<=2&&event.selStart>=event.value.length){"
        "var g=this.getField(P+(I+1));if(g&&g.valueAsString===''){"
        "var a=capo(nuovo,N);if(a.length>1){var coda=a[1];"
        "for(var h=2;h<a.length;h++){coda+=sep[P+(I+h-1)]+a[h];}"
        "event.selStart=0;event.selEnd=event.value.length;event.change=a[0];"
        "if(coda!==''){g.value=coda;this.__anonCoda={f:P+(I+1),t:coda,da:event.target.name,r:a[0],q:new Date().getTime()};}g.setFocus();}}}}"
    )
    convalida = comune + (
        # __parOcc: mentre questa riga scrive in quelle sotto, la loro convalida non deve ripartire
        "if(this.__anonOcc){return;}"
        "var v=String(event.value).replace(/[\\r\\n\\t]+/g,' '),tutto=v,last=I;"
        "for(var k=I+1;k<=N;k++){var f=this.getField(P+k);if(f&&f.valueAsString!==''){"
        "var div=' ';"
        "if(k===last+1&&sep[P+last]===''){div='';}"
        "tutto+=(tutto===''?'':div)+f.valueAsString;last=k;}}"
        "if(last===I&&w(v)<=MAX){if(v!==event.value){event.value=v;}return;}"
        "var righe=capo(tutto,N);"
        "for(var k=I+righe.length-1;k<N;k++){delete sep[P+k];}"
        "this.__anonOcc=true;try{event.value=righe[0];"
        "for(var k=I+1;k<=N;k++){var f=this.getField(P+k);if(f){var nv=righe[k-I]||'';if(f.valueAsString!==nv){f.value=nv;}}}}"
        "finally{this.__anonOcc=false;}"
    )
    if blocco:
        convalida = comune + (
            # taglia: [quello che sta nella riga r, tutto il resto]
            "function taglia(s,r){I=r;var a=capo(s,N);I=%d;var t=a.length>1?a[1]:'';"
            "for(var h=2;h<a.length;h++){t+=sep[P+(r+h-1)]+a[h];}return [a[0],t];}"
            "if(this.__anonOcc){return;}"
            "var v=String(event.value).replace(/[\\r\\n\\t]+/g,' ');"
            "if(w(v)<=MAX||I===N){if(w(v)>MAX){app.beep(0);}if(v!==event.value){event.value=v;}return;}"
            "this.__anonOcc=true;try{var a=taglia(v,I);event.value=a[0];var resto=a[1];"
            "for(var r=I+1;r<=N&&resto!=='';r++){var f=this.getField(P+r);if(!f){break;}var c=f.valueAsString;"
            "var s=resto+(c===''?'':' '+c);if(r===N||w(s)<=MAX){if(w(s)>MAX){app.beep(0);}f.value=s;break;}"
            "a=taglia(s,r);f.value=a[0];resto=a[1];}}"
            "finally{this.__anonOcc=false;}" % i
        )
    # ogni script nella sua funzione: nei lettori PDF le «var» in cima sono condivise tra gli script e scrivere
    # f.value fa partire la convalida della riga sotto, che cambierebbe I e k allo script della riga sopra
    return "(function(){" + tasti + "}).call(this);", "(function(){" + convalida + "}).call(this);"


def _da(c):
    if str(c.get("font", "")).startswith("orig:"):
        risorsa = c["font"][5:]
    else:
        stile = (1 if c.get("grassetto") else 0) + (2 if c.get("corsivo") else 0)
        risorsa = FAMIGLIE.get(c.get("font"), FAMIGLIE["helv"])[stile][0]
    col = c.get("colore") or "#000000"
    rgb = [int(col[k:k + 2], 16) / 255 for k in (1, 3, 5)] if re.fullmatch(r"#[0-9a-fA-F]{6}", col) else [0, 0, 0]
    return "%s rg /%s %s Tf" % (" ".join(f"{v:.3g}" for v in rgb), risorsa, f"{float(c.get('dim') or 0):g}")


def _risorse_font(doc):
    """Mette nell'AcroForm /DR tutti i 12 caratteri standard (serve a chi compila per disegnare il testo)."""
    obj, percorso = doc.pdf_catalog(), ""
    for chiave in ("AcroForm", "DR", "Font"):            # seguo i riferimenti indiretti lungo il percorso
        t, v = doc.xref_get_key(obj, percorso + chiave)
        if t == "xref":
            obj, percorso = int(v.split()[0]), ""
        else:
            if t == "null":
                doc.xref_set_key(obj, percorso + chiave, "<<>>")
            percorso += chiave + "/"
    for fam in FAMIGLIE.values():
        for risorsa, base, _ in fam:
            if doc.xref_get_key(obj, percorso + risorsa)[0] != "null":
                continue
            x = doc.get_new_xref()
            doc.update_object(x, f"<</Type/Font/Subtype/Type1/BaseFont/{base}/Encoding/WinAnsiEncoding>>")
            doc.xref_set_key(obj, percorso + risorsa, f"{x} 0 R")


def _campo_pdf(doc, xref):
    """Il dizionario del campo (il padre, se il widget e' un «figlio» senza nome proprio)."""
    t, par = doc.xref_get_key(xref, "Parent")
    if doc.xref_get_key(xref, "T")[0] == "null" and t == "xref":
        return int(par.split()[0])
    return xref


def _imposta_testo(doc, xref, c, multilinea=False, nonscorre=False):
    campo = _campo_pdf(doc, xref)
    doc.xref_set_key(campo, "DA", "(%s)" % _da(c))
    if doc.xref_get_key(xref, "DA")[0] != "null":
        doc.xref_set_key(xref, "DA", "(%s)" % _da(c))
    doc.xref_set_key(xref, "Q", str(int(c.get("allinea") or 0)))
    t, ff = doc.xref_get_key(campo, "Ff")
    ff = int(ff) if t == "int" else 0
    ff = (ff | FF_MULTILINE) if multilinea else (ff & ~FF_MULTILINE)
    ff = (ff | FF_DONOTSCROLL) if nonscorre else (ff & ~FF_DONOTSCROLL)
    ff = (ff | FF_REQUIRED) if c.get("obbligatorio") else (ff & ~FF_REQUIRED)
    doc.xref_set_key(campo, "Ff", str(ff))


FF_CASELLE = 1 << 24


def _imposta_obbligatorio(doc, xref, si):
    campo = _campo_pdf(doc, xref)
    t, ff = doc.xref_get_key(campo, "Ff")
    ff = int(ff) if t == "int" else 0
    doc.xref_set_key(campo, "Ff", str((ff | FF_REQUIRED) if si else (ff & ~FF_REQUIRED)))


def _azione(doc, js):
    import pymupdf
    return f"<</S/JavaScript/JS {pymupdf.get_pdf_str(js)}>>"


def _imposta_formato(doc, xref, formato, dec=2):
    """Mette o toglie il formato; gli altri script del campo restano."""
    ora = _formato_letto(doc, xref)
    if ora[0] == formato and (formato not in NUMERICI or ora[1] == dec and MIGLIAIA in _script(doc, xref, "F")):
        return                                  # gia' cosi' (anche una data con un altro ordine non si tocca)
    campo = _campo_pdf(doc, xref)
    for x in {xref, campo}:
        voci = {}
        for k in ("E", "X", "D", "U", "Fo", "Bl", "PO", "PC", "PV", "PI", "V", "C"):
            t, v = doc.xref_get_key(x, "AA/" + k)
            if t in ("xref", "dict"):
                voci[k] = v
        if x == campo:
            for k, js in zip("FK", _script_formato(formato, dec)):
                if js:
                    voci[k] = _azione(doc, js)
        doc.xref_set_key(x, "AA", "<<" + "".join(f"/{k} {v}" for k, v in voci.items()) + ">>" if voci else "null")


def _rinomina(doc, richieste, nomi_usati):
    """richieste: {campo: (nome attuale, nome nuovo)}. Tutte insieme, cosi' due campi possono scambiarsi il nome."""
    import pymupdf
    for campo, (vecchio, nuovo) in richieste.items():
        prefisso = vecchio.rpartition(".")[0]   # campo dentro un gruppo: cambia solo l'ultima parte del nome
        prefisso += "." if prefisso else ""
        nome, k = nuovo, 2
        while prefisso + nome in nomi_usati:
            nome = f"{nuovo} {k}"
            k += 1
        doc.xref_set_key(campo, "T", pymupdf.get_pdf_str(nome))
        nomi_usati.add(prefisso + nome)


def _rinomina_paragrafi(doc, richieste, nomi_usati):
    """Le righe di un paragrafo si cercano per nome («Note riga 2»): se ne cambia una, rinomino tutto il paragrafo
    e aggiorno gli script, altrimenti il testo non andrebbe piu' a capo da una riga all'altra."""
    nuovi = {}                                  # prefisso vecchio -> prefisso nuovo
    for campo, (vecchio, nuovo) in list(richieste.items()):
        m = re.fullmatch(r"(.* riga )\d+", vecchio)
        if m and ("var P=" + json.dumps(m[1]) + ",") in _script(doc, campo, "K"):
            del richieste[campo]
            nomi_usati.add(vecchio)
            base = re.sub(r" riga \d+$", "", nuovo)
            if m[1] != base + " riga ":
                nuovi.setdefault(m[1], base)
    for prefisso, base in nuovi.items():
        righe = {}
        for p in doc:
            for w in p.widgets():
                if re.fullmatch(re.escape(prefisso) + r"\d+", w.field_name or ""):
                    righe[_campo_pdf(doc, w.xref)] = w.field_name[len(prefisso):]
        nome, k = base, 2
        while nome in nomi_usati or any(u.startswith(nome + " riga ") for u in nomi_usati):
            nome = f"{base} {k}"
            k += 1
        for campo, numero in righe.items():
            js = {e: _script(doc, campo, e).replace("var P=" + json.dumps(prefisso) + ",", "var P=" + json.dumps(nome + " riga ") + ",")
                  for e in ("K", "V")}
            altre = {e: doc.xref_get_key(campo, "AA/" + e) for e in ("F", "C")}
            doc.xref_set_key(campo, "AA", "<<" + "".join(f"/{e} {_azione(doc, s)}" for e, s in js.items() if s)
                             + "".join(f"/{e} {v}" for e, (t, v) in altre.items() if t in ("xref", "dict")) + ">>")
            nomi_usati.discard(prefisso + numero)
            richieste[campo] = (prefisso + numero, f"{nome} riga {numero}")


def _testo_in_righe(c, n, larghezza, famiglia, stile):
    """Divide il testo iniziale fra le n righe di un paragrafo, con le stesse misure dello script del PDF."""
    import pymupdf
    f = pymupdf.Font(FAMIGLIE[famiglia][stile][2])
    valore = str(c.get("valore") or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    if not valore.strip():
        return [""] * n

    def dividi(testo):
        righe = []
        for par in testo.split("\n"):
            r = None
            for p in par.split(" "):
                prova = p if r is None else r + " " + p
                if f.text_length(prova, float(c["dim"])) <= larghezza:
                    r = prova
                elif f.text_length(p, float(c["dim"])) > larghezza:
                    raise ValueError(f"In «{c['nome']}» c'è una parola più lunga della riga: "
                                     "allarga il campo o riduci il carattere.")
                else:
                    righe.append(r)
                    r = p
            righe.append(r or "")
        return righe
    righe = dividi(valore)
    if len(righe) > n and not c.get("_blocco"):  # tolgo gli a capo prima di arrendermi
        righe = dividi(re.sub(r"\s*\n\s*", " ", valore))
    if len(righe) > n:
        raise ValueError(f"Il testo di «{c['nome']}» ha bisogno di {len(righe)} righe, ma ce ne sono {n}: "
                         "aumenta le righe o accorcia il testo.")
    return righe + [""] * (n - len(righe))


def _prepara(w, c):
    valore = str(c.get("valore", "")).replace("\r\n", "\n").replace("\r", "\n")
    n = int(c.get("maxlen") or 0)
    if c["tipo"] == "caselle":
        if not 1 <= n <= 9999 or "\n" in valore or len(valore) > n:
            raise ValueError("Scegli da 1 a 9999 caselle e inserisci al massimo un carattere per casella.")
        w.field_flags = (w.field_flags & ~(FF_MULTILINE | (1 << 13) | (1 << 20))) | FF_CASELLE
        w.border_color = (.25, .28, .36)
        w.border_width = .6
    if c["tipo"] == "riquadro":
        w.field_flags |= FF_MULTILINE
    if "valore" in c:
        w.field_value = valore.replace("\n", "\r" if c["tipo"] == "riquadro" else " ")


def _aspetto(doc, pagina, w, c):
    """Aspetto iniziale del campo. I lettori possono rigenerarlo alla compilazione."""
    import pymupdf
    import math
    comb = c["tipo"] == "caselle"
    if c["tipo"] in ("testo", "paragrafo"):
        _aspetto_riga(doc, pagina, w, c)
        return
    passo = float(c.get("interlinea") or 0)
    if not comb and (c["tipo"] != "riquadro" or not passo):
        return
    x0, y0, x1, y1 = c["rect"]
    L, H = x1 - x0, y1 - y0
    n = int(c.get("maxlen") or 0)
    testo = str(c.get("valore", "")).replace("\r\n", "\n").replace("\r", "\n")
    fisso = w is None
    if n and len(testo) > n and not fisso:
        raise ValueError("Il testo supera il limite del campo " + c["nome"])
    if fisso and not testo.strip():
        raise ValueError("Inserisci il testo da fissare nel riquadro.")
    if not comb and (not math.isfinite(passo) or passo < 1 or passo > 1000):
        raise ValueError("Interlinea non valida.")
    stile = int(bool(c.get("grassetto"))) + 2 * int(bool(c.get("corsivo")))
    font = FAMIGLIE.get(c.get("font"), FAMIGLIE["helv"])[stile][2]
    dim = float(c.get("dim") or (min(H*.7, L/n*.85) if comb else 11))
    if not math.isfinite(dim) or dim <= 0 or L <= 4 or H <= 0:
        raise ValueError("Verifica le dimensioni del campo.")
    colore = _da(c).split(" rg")[0]
    metrica = pymupdf.Font(font)                # get_text_length sbaglia la larghezza di €, – e virgolette curve
    def misura(s):
        return metrica.text_length(s, dim)
    try:
        testo.encode("cp1252")
    except UnicodeEncodeError:
        raise ValueError("Usa caratteri compatibili con il font occidentale nel campo " + c["nome"])
    ops = [f"q 0 0 {L} {H} re W n"]
    posizioni = []
    if comb:
        cella = L/n
        ops.append(f".25 .28 .36 RG .6 w .3 .3 {L-.6} {H-.6} re S")
        ops.extend(f"{i*cella} 0 m {i*cella} {H} l S" for i in range(1,n))
        inizio = int((n-len(testo)) * int(c.get("allinea") or 0)/2)
        for i, ch in enumerate(testo, inizio):
            if misura(ch) > cella or dim > H:
                raise ValueError("Allarga le caselle o riduci il carattere in " + c["nome"])
            posizioni.append(((i+.5)*cella-misura(ch)/2, H/2+.34*dim, ch))
    else:
        righe = []
        for par in testo.split("\n"):
            r = ""
            larg = 0
            for ch in par:
                if larg + misura(ch) > L-4:
                    parti = r.rsplit(" ", 1)
                    righe.append(parti[0])
                    r = parti[-1] if len(parti)>1 else ""
                    larg = misura(r)
                    if larg + misura(ch) > L-4:
                        raise ValueError("Riquadro troppo stretto.")
                r += ch
                larg += misura(ch)
            righe.append(r)
        quanti = int(c.get("righeLibere") or 0)
        scarto = float(c.get("scarto") or 0)
        if not math.isfinite(scarto) or not 0 <= quanti <= 1000:
            raise ValueError("Verifica righe e posizione verticale.")
        if quanti and len(righe)>quanti:
            raise ValueError(f"{c['nome']} richiede {len(righe)} righe. Ne hai impostate {quanti}.")
        # Centra l'intero blocco, poi applica lo spostamento manuale.
        inizio = ((H-quanti*passo)/2 if quanti else 0) + scarto
        alto = inizio + passo/2 - .56*dim
        basso = inizio + ((quanti or len(righe))-.5)*passo + .56*dim
        if (testo or quanti) and (dim > passo or alto < -.05 or basso > H+.05):
            raise ValueError("Testo fuori dal riquadro " + c["nome"] + ". Aumenta lo spazio o riduci dimensione e interlinea.")
        for i, r in enumerate(righe):
            x = 2 + (L-4-misura(r))*int(c.get("allinea") or 0)/2
            posizioni.append((x, inizio+(i+.5)*passo+.34*dim, r))
    if fisso:
        for x,y,r in posizioni:
            if r:
                # insert_text accetta solo codici fino a 255: passo quelli di Windows (€, –, virgolette curve...)
                # (in una lista, altrimenti «…» verrebbe preso per un a capo)
                pagina.insert_text((x0+x,y0+y),[r.encode("cp1252").decode("latin1")],fontname=font,fontsize=dim,color=tuple(map(float,colore.split())))
        return
    campo = _campo_pdf(doc,w.xref)
    if comb:
        doc.xref_set_key(campo, "MaxLen", str(n))
    if "valore" in c:
        doc.xref_set_key(campo,"V",pymupdf.get_pdf_str(testo.replace("\n","\r")))
    if not comb:
        doc.xref_set_key(campo, "AnonPasso", f"{passo:.8f}")
        doc.xref_set_key(campo, "AnonRighe", str(quanti))
        doc.xref_set_key(campo, "AnonOffset", f"{scarto:.6f}")
        doc.xref_set_key(campo, "AnonUnico", "true" if c.get("unico") else "null")
    risorsa = pagina.insert_font(fontname=font)
    ops.append(f"BT /F0 {dim} Tf {colore} rg")
    for x,y,r in posizioni:
        ops.append(f"1 0 0 1 {x:.5f} {H-y:.5f} Tm <{r.encode('cp1252').hex()}> Tj")
    ops.append("ET Q")
    ref = doc.get_new_xref()
    doc.update_object(ref, f"<</Type/XObject/Subtype/Form/BBox[0 0 {L} {H}]/Resources<</Font<</F0 {risorsa} 0 R>>>>>>")
    doc.update_stream(ref, "\n".join(ops).encode("ascii"))
    doc.xref_set_key(w.xref, "AP", f"<</N {ref} 0 R>>")



def _aspetto_riga(doc, pagina, w, c):
    """Il testo iniziale di un campo a una riga, disegnato col carattere scelto (MuPDF sa usare solo quelli normali)."""
    import pymupdf
    testo = _valore_formattato(c).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    if not testo or str(c.get("font", "")).startswith("orig:") or pagina.rotation:
        return
    try:
        codici = testo.encode("cp1252")
    except UnicodeEncodeError:
        return                                  # alfabeti non occidentali: lascio l'aspetto fatto da MuPDF
    stile = int(bool(c.get("grassetto"))) + 2 * int(bool(c.get("corsivo")))
    font = FAMIGLIE.get(c.get("font"), FAMIGLIE["helv"])[stile][2]
    L, H = w.rect.width, w.rect.height
    metrica = pymupdf.Font(font)
    dim = float(c.get("dim") or 0) or max(4, min(12, H * .7, (L - 4) / max(metrica.text_length(testo, 1), .01)))
    x = max(2, 2 + (L - 4 - metrica.text_length(testo, dim)) * int(c.get("allinea") or 0) / 2)
    risorsa = pagina.insert_font(fontname=font)
    ref = doc.get_new_xref()
    doc.update_object(ref, f"<</Type/XObject/Subtype/Form/BBox[0 0 {L} {H}]/Resources<</Font<</F0 {risorsa} 0 R>>>>>>")
    doc.update_stream(ref, (f"/Tx BMC q 1 1 {L-2} {H-2} re W n BT /F0 {dim} Tf {_da(c).split(' rg')[0]} rg "
                            f"{x:.3f} {H/2-.34*dim:.3f} Td <{codici.hex()}> Tj ET Q EMC").encode("ascii"))
    doc.xref_set_key(w.xref, "AP", f"<</N {ref} 0 R>>")


def _scelta(page, c, nome):
    import pymupdf
    opzioni = [s.strip() for s in c.get("opzioni", []) if s.strip()]
    if not opzioni or len(set(opzioni)) != len(opzioni):
        raise ValueError("Inserisci opzioni diverse per " + nome)
    w = pymupdf.Widget()
    w.field_name = nome
    w.rect = pymupdf.Rect(c["rect"])
    w.field_type = pymupdf.PDF_WIDGET_TYPE_COMBOBOX if c["tipo"] == "menu" else pymupdf.PDF_WIDGET_TYPE_LISTBOX
    w.choice_values = opzioni
    w.field_flags = (1 << 17 if c["tipo"] == "menu" else 0) | (FF_REQUIRED if c.get("obbligatorio") else 0)
    w.text_fontsize = 11
    w.border_color = (.3,.35,.45)
    w.border_width = .6
    if c.get("valore"):
        if c["valore"] not in opzioni:
            raise ValueError("Scegli un valore presente tra le opzioni di " + nome)
        w.field_value = c["valore"]
    page.add_widget(w)
    _rifinisci(page.parent, w.xref, c)
    return w


def _gruppi(doc, gruppi, usati):
    # Ciascun gruppo è un unico /Btn con più widget, anche su pagine diverse.
    import pymupdf
    for gruppo, campi in gruppi.items():
        nomi = [nome_valido(c["nome"]) for c in campi]
        if not gruppo or gruppo in usati or len(campi)<2 or len(set(nomi)) != len(nomi) or not all(nomi):
            raise ValueError("Per ogni gruppo di opzioni usa un nome di gruppo libero e almeno due risposte con nomi diversi.")
        usati.add(gruppo)
        padre = doc.get_new_xref()
        doc.update_object(padre,"<<>>")
        figli, radici = [], []
        attivo = next((str(i) for i,c in enumerate(campi) if c.get("selezionato")), "Off")
        for i,c in enumerate(campi):
            page = doc[int(c["pagina"])]
            w = _aggiungi(doc,page,dict(tipo="spunta"),c["rect"],gruppo+"_"+str(i))
            x = w.xref
            figli.append(x)
            c["_riquadri"] = [x]
            radici.append(_campo_pdf(doc,x))
            for chiave in ("FT","Ff","T","V","MK","BS"):
                doc.xref_set_key(x,chiave,"null")
            doc.xref_set_key(x,"Parent",f"{padre} 0 R")
            # bordo e simbolo «l» = cerchio: senza, alcuni lettori PDF ridisegnano il pulsante senza contorno
            doc.xref_set_key(x,"MK","<</BC[0 0 0]/CA(l)>>")
            doc.xref_set_key(x,"BS","<</W 1/S/S>>")
            doc.xref_set_key(x,"AS","/"+(attivo if str(i)==attivo else "Off"))
            doc.xref_set_key(x,"Contents",pymupdf.get_pdf_str(nomi[i]))
            def cerchio(r):
                k = .552285*r
                return (f"{10+r} 10 m {10+r} {10+k} {10+k} {10+r} 10 {10+r} c "
                        f"{10-k} {10+r} {10-r} {10+k} {10-r} 10 c "
                        f"{10-r} {10-k} {10-k} {10-r} 10 {10-r} c "
                        f"{10+k} {10-r} {10+r} {10-k} {10+r} 10 c ")
            def icona(on):
                ref=doc.get_new_xref()
                doc.update_object(ref,"<</Type/XObject/Subtype/Form/BBox[0 0 20 20]/Resources<<>>>>")
                doc.update_stream(ref,("q 1 w "+cerchio(9)+"S "+(cerchio(5)+"f " if on else "")+"Q").encode())
                return ref
            doc.xref_set_key(x,"AP",f"<</N<</Off {icona(False)} 0 R /{i} {icona(True)} 0 R>>>>")
        flags = (1<<15) | (1<<14) | (FF_REQUIRED if any(c.get("obbligatorio") for c in campi) else 0) \
            | (FF_SOLO_LETTURA if any(c.get("soloLettura") for c in campi) else 0)
        aiuto = next((str(c["suggerimento"]) for c in campi if c.get("suggerimento")), "")
        kids = " ".join(f"{x} 0 R" for x in figli)
        opt = " ".join(map(pymupdf.get_pdf_str,nomi))
        doc.update_object(padre,f"<</FT/Btn/Ff {flags}/T {pymupdf.get_pdf_str(gruppo)} /Opt[{opt}]/Kids[{kids}]/V/{attivo}/AnonGruppo true"
                          + (f"/TU {pymupdf.get_pdf_str(aiuto[:300])}" if aiuto else "") + ">>")
        obj, key = doc.pdf_catalog(), "AcroForm"
        tipo, v = doc.xref_get_key(obj,key)
        if tipo=="xref":
            obj,key=int(v.split()[0]),"Fields"
        else:
            key+="/Fields"
        tipo, v=doc.xref_get_key(obj,key)
        if tipo=="xref":
            v=doc.xref_object(int(v.split()[0]))
        refs = re.findall(r"(\d+)\s+(\d+)\s+R",v)
        if not set(radici).issubset({int(x) for x,g in refs}):
            raise ValueError("Struttura del modulo non compatibile con i gruppi.")
        altri = " ".join(f"{x} {g} R" for x,g in refs if int(x) not in radici)
        doc.xref_set_key(obj,key,f"[{altri} {padre} 0 R]")



def _bordo_spunta(doc, w, visibile, segno="v"):
    """Disegna la casella con o senza bordo, con la spunta o con la X. Mantiene il nome dello stato di esportazione e il valore corrente."""
    x = w.xref
    stato = w.on_state() or "Yes"
    nome = "".join(chr(b) if 33 <= b <= 126 and chr(b) not in "#%()/<>[]{}"
                   else "#%02X" % b for b in stato.encode("utf8"))
    lato = max(1., min(w.rect.width, w.rect.height))
    tratto = min(.8, lato/10)
    def simbolo(attivo):
        ref = doc.get_new_xref()
        doc.update_object(ref, f"<</Type/XObject/Subtype/Form/BBox[0 0 {lato} {lato}]/Resources<<>>>>")
        ops = ["q 0 G"]
        if visibile:
            ops.append(f"{tratto} w {tratto/2} {tratto/2} {lato-tratto} {lato-tratto} re S")
        if attivo and segno == "x":
            a, b = lato*.2, lato*.8
            ops.append(f"1 J {lato*.11} w {a} {a} m {b} {b} l S {a} {b} m {b} {a} l S")
        elif attivo:
            ops.append(f"1 J 1 j {lato*.12} w {lato*.18} {lato*.51} m {lato*.42} {lato*.25} l {lato*.83} {lato*.78} l S")
        doc.update_stream(ref, (" ".join(ops)+" Q").encode())
        return ref
    doc.xref_set_key(x, "BS", f"<</S/S/W {tratto if visibile else 0}>>")
    doc.xref_set_key(x, "Border", "[0 0 0]")
    doc.xref_set_key(x, "MK/BC", "[0 0 0]" if visibile else "null")
    doc.xref_set_key(x, "MK/CA", "(8)" if segno == "x" else "(4)")     # se il lettore la ridisegna, usa lo stesso segno
    doc.xref_set_key(x, "AP", f"<</N<</Off {simbolo(False)} 0 R /{nome} {simbolo(True)} 0 R>>>>")



def _aggiungi(doc, page, c, rect, nome, script=None):
    import pymupdf
    w = pymupdf.Widget()
    w.rect = pymupdf.Rect(rect)
    w.field_name = nome
    w.border_color = None
    w.fill_color = None
    if c["tipo"] == "spunta":
        w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
        w.field_value = bool(c.get("selezionato"))
        w.border_color = (0, 0, 0)
        w.border_width = 0.8
    else:
        w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        w.text_font = "Helv"
        w.text_fontsize = float(c.get("dim") or 0)
        if c.get("maxlen"):
            w.text_maxlen = int(c["maxlen"])
        _prepara(w,c)
        if c["tipo"] == "testo":
            f, k = _script_formato(c.get("formato"), _decimali(c))
            if f:
                w.script_format = f
            if k:
                w.script_stroke = k
        if script:
            w.script_stroke, w.script_change = script[:2]
            if len(script) > 2:
                w.script_format = script[2]
    page.add_widget(w)
    if c["tipo"] != "spunta":
        _imposta_testo(doc, w.xref, c, multilinea=c["tipo"] == "riquadro")
        _aspetto(doc,page,w,c)
    elif c.get("obbligatorio"):
        _imposta_obbligatorio(doc, w.xref, True)
    if c["tipo"]=="spunta" and (c.get("bordo") is False or c.get("segno")=="x"):
        _bordo_spunta(doc,page.load_widget(w.xref),c.get("bordo") is not False,c.get("segno"))
    _rifinisci(doc, w.xref, c)
    return w


# ---------------------------------------------------------------- formati, calcoli, campi ripetuti, firme

FF_SOLO_LETTURA = 1
NUMERICI = ("numero", "euro", "percento")
CODA_NUMERO = {"numero": "", "euro": " \\u20ac", "percento": "%"}
LEGABILI = ("testo", "caselle", "spunta", "menu", "lista")
OPERAZIONI = {"somma": "SUM", "media": "AVG", "prodotto": "PRD", "differenza": "DIF", "minimo": "MIN", "massimo": "MAX"}


def _decimali(c):
    try:
        return min(6, max(0, int(c.get("decimali", 0 if c.get("formato") == "percento" else 2))))
    except (TypeError, ValueError):
        return 2


# «1.000» e' mille anche per la funzione standard, che altrimenti legge il punto come virgola e mostra 1,00
MIGLIAIA = r"if(/^\s*-?\d{1,3}(\.\d{3})+(,\d*)?\s*$/.test(event.value))event.value=String(event.value).replace(/\./g,'');"

# il controllo standard rifiuta «1.250,50»
TASTI_NUMERO = (r"if(event.willCommit){if(event.value!==''&&!/^\s*[-+]?(\d{1,3}(\.\d{3})+(,\d*)?|\d+([.,]\d*)?|[.,]\d+)\s*$/.test(event.value))"
                r"{app.alert('Scrivi un numero, per esempio 1.250,50.');event.rc=false;}}"
                r"else if(!/^\s*[-+]?[\d.]*,?\d*\s*$/.test(AFMergeChange(event))){event.rc=false;}")


def _script_formato(formato, dec=2):
    """(script di formato, script dei tasti) del campo: sono le funzioni standard dei lettori PDF, con la virgola italiana."""
    if formato == "data":
        return 'AFDate_FormatEx("dd/mm/yyyy");', 'AFDate_KeystrokeEx("dd/mm/yyyy");'
    if formato in NUMERICI:
        arg = f'({dec}, 2, 0, 0, "{CODA_NUMERO[formato]}", false);'
        return MIGLIAIA + "AFNumber_Format" + arg, TASTI_NUMERO
    if formato in ("cap", "telefono"):
        intero, parziale, testo = ((r"/^\d{5}$/", r"/^\d{0,5}$/", "Il CAP ha 5 cifre.") if formato == "cap" else
                                   (r"/^\+?[\d ().\/-]{5,24}$/", r"/^\+?[\d ().\/-]{0,24}$/", "Scrivi un numero di telefono."))
        return None, ("/*Anon:%s*/if(event.willCommit){if(event.value!==''&&!%s.test(event.value)){app.alert('%s');event.rc=false;}}"
                      "else if(!%s.test(AFMergeChange(event))){event.rc=false;}") % (formato, intero, testo, parziale)
    return None, None


def _formato_letto(doc, xref):
    """(formato, decimali) di un campo gia' nel PDF; i formati che non conosco risultano «libero» e non si toccano."""
    f, k = _script(doc, xref, "F"), _script(doc, xref, "K")
    if "AFDate" in f:
        return "data", 2
    m = re.search(r'AFNumber_Format\((\d), 2, 0, 0, "([^"]*)", false\)', f)
    if m:
        for nome, coda in CODA_NUMERO.items():
            if m[2] == coda:
                return nome, int(m[1])
    m = re.search(r"/\*Anon:(cap|telefono)\*/", k)
    return (m[1], 2) if m else ("libero", 2)


def _numero(testo):
    """«1.234,50 €» -> Decimal; None se non e' un numero."""
    from decimal import Decimal, InvalidOperation
    s = re.sub(r"[\s€%]", "", str(testo or ""))
    if "," in s or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)", s):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _valore_formattato(c):
    """Come si vede il valore iniziale (il lettore PDF lo formatta da solo solo quando si scrive)."""
    from decimal import Decimal, ROUND_HALF_UP
    v = str(c.get("valore") or "")
    if c.get("tipo") != "testo" or c.get("formato") not in NUMERICI or not v.strip():
        return v
    x = _numero(v)
    if x is None:
        raise ValueError(f"In «{c['nome']}» il testo iniziale deve essere un numero.")
    s = f"{x.quantize(Decimal(1).scaleb(-_decimali(c)), ROUND_HALF_UP):,}"
    return s.replace(",", "#").replace(".", ",").replace("#", ".") + {"euro": " €", "percento": "%"}.get(c["formato"], "")


def _controlla_iniziale(c):
    v = str(c.get("valore") or "").strip()
    if c["tipo"] == "testo" and v:
        _valore_formattato(c)
        if c.get("formato") == "cap" and not re.fullmatch(r"\d{5}", v):
            raise ValueError(f"In «{c['nome']}» il CAP iniziale deve avere 5 cifre.")


def _js_calcolo(op, nomi, pesi):
    """I campi vuoti non contano (la media dei voti non deve abbassarsi); il risultato ha la virgola."""
    return ("/*AnonCalcolo:%s*/(function(){var N=%s,P=%s,v=[],pieni=0;"
            "for(var i=0;i<N.length;i++){var f=this.getField(N[i]);var s=f?String(f.valueAsString).replace(/[\\s\\u20ac%%]/g,''):'';"
            "if(s.indexOf(',')>=0||/^-?\\d{1,3}(\\.\\d{3})+$/.test(s)){s=s.replace(/\\./g,'').replace(',','.');}"
            "if(/^[-+]?(\\d+\\.?\\d*|\\.\\d+)$/.test(s)){v.push(parseFloat(s)*P[i]);pieni++;}else if('%s'==='DIF'){v.push(0);}}"
            "if(!pieni){event.value='';return;}var r=v[0];for(var k=1;k<v.length;k++){%s}%s"
            "event.value=String(Math.round(r*1e8)/1e8).replace('.',',');}).call(this);") % (
        op, json.dumps(nomi), json.dumps(pesi), op,
        {"SUM": "r+=v[k];", "AVG": "r+=v[k];", "PRD": "r*=v[k];", "DIF": "r-=v[k];", "MIN": "r=Math.min(r,v[k]);", "MAX": "r=Math.max(r,v[k]);"}[op],
        "r/=v.length;" if op == "AVG" else "")


def _calcolo_letto(doc, xref):
    m = re.match(r"/\*AnonCalcolo:(\w+)\*/\(function\(\)\{var N=(\[.*?\]),P=\[", _script(doc, xref, "C"), re.S)
    op = next((k for k, v in OPERAZIONI.items() if m and v == m[1]), None)
    return {"op": op, "nomi": json.loads(m[2])} if op else None


def _collega_calcoli_letti(doc, campi):
    """Dai nomi scritti nello script ai campi dell'elenco (le righe di un riquadro sono un campo solo)."""
    if not any(c.get("calcolo") for c in campi):
        return campi
    nome_di = {w.xref: w.field_name for p in doc for w in p.widgets()}
    chi = {}
    for c in campi:
        for x in c.get("membri") or [c["xref"]]:
            chi.setdefault(nome_di.get(x), c["xref"])
    for c in campi:
        if c.get("calcolo"):
            c["calcolo"] = {"op": c["calcolo"]["op"], "fonti": list(dict.fromkeys(chi[n] for n in c["calcolo"]["nomi"] if n in chi))}
    return campi


def _ordine_calcoli(campi):
    """I campi calcolati, prima quelli che servono agli altri. I riferimenti sono gli «uid» dell'editor."""
    per_uid = {c["uid"]: c for c in campi if c.get("uid") is not None}
    calcolati, stato = [], {}

    def visita(c):
        u = c["uid"]
        if stato.get(u) == 2:
            return
        if stato.get(u) == 1:
            raise ValueError(f"Il calcolo di «{c['nome']}» gira in tondo: un campo non può dipendere da sé stesso.")
        stato[u] = 1
        for f in c["calcolo"]["fonti"]:
            if per_uid[f].get("calcolo"):
                visita(per_uid[f])
        stato[u] = 2
        calcolati.append(c)
    for c in campi:
        k = c.get("calcolo")
        if not k:
            continue
        if c["tipo"] != "testo" or k.get("op") not in OPERAZIONI:
            c["calcolo"] = None
            continue
        c["calcolo"] = {"op": k["op"], "fonti": [f for f in k.get("fonti") or [] if f in per_uid and f != c["uid"]]}
        if not c["calcolo"]["fonti"]:
            raise ValueError(f"«{c['nome']}» è un campo calcolato: scegli quali campi usare, oppure togli il calcolo.")
    for c in campi:
        if c.get("calcolo"):
            visita(c)
    return calcolati, per_uid


def _peso(c, op):
    return .01 if op == "prodotto" and c["tipo"] == "testo" and c.get("formato") == "percento" else 1


def _calcola_iniziali(calcolati, per_uid):
    """Il risultato con i valori iniziali: il lettore ricalcola solo quando si scrive."""
    from decimal import Decimal
    for c in calcolati:
        op, v, pieni = c["calcolo"]["op"], [], 0
        for f in c["calcolo"]["fonti"]:
            s = per_uid[f]
            for riga in str(s.get("valore") or "").split("\n"):
                x = _numero(riga)
                if x is not None:
                    v.append(x * Decimal(str(_peso(s, op))))
                    pieni += 1
                elif op == "differenza":
                    v.append(Decimal(0))
        r = ""
        if pieni:
            t = v[0]
            for x in v[1:]:
                t = {"somma": t + x, "media": t + x, "prodotto": t * x, "differenza": t - x, "minimo": min(t, x), "massimo": max(t, x)}[op]
            if op == "media":
                t /= len(v)
            r = f"{round(t, 8):f}"
            r = (r.rstrip("0").rstrip(".") if "." in r else r).replace(".", ",")
        if r != str(c.get("valore") or ""):
            c["valore"], c["cambiato"] = r, True


def _acroform(doc, chiave):
    """(oggetto, percorso) di una voce dell'AcroForm, diretto o indiretto che sia."""
    t, v = doc.xref_get_key(doc.pdf_catalog(), "AcroForm")
    return (int(v.split()[0]), chiave) if t == "xref" else (doc.pdf_catalog(), "AcroForm/" + chiave)


def _elenco_acroform(doc, chiave):
    obj, key = _acroform(doc, chiave)
    t, v = doc.xref_get_key(obj, key)
    if t == "xref":
        v = doc.xref_object(int(v.split()[0]))
    return [int(x) for x in re.findall(r"(\d+)\s+\d+\s+R", v)] if t in ("xref", "array") else []


def _scrivi_elenco(doc, chiave, xref):
    obj, key = _acroform(doc, chiave)
    doc.xref_set_key(obj, key, "[" + " ".join(f"{x} 0 R" for x in xref) + "]")


def _scrivi_calcoli(doc, calcolati, per_uid):
    nome_di = {w.xref: w.field_name for p in doc for w in p.widgets()}
    ordine = []
    for c in calcolati:
        op = c["calcolo"]["op"]
        nomi, pesi = [], []
        for f in c["calcolo"]["fonti"]:
            s = per_uid[f]
            for x in s.get("_riquadri") or s.get("membri") or [s.get("xref")]:
                if nome_di.get(x) and nome_di[x] not in nomi:
                    nomi.append(nome_di[x])
                    pesi.append(_peso(s, op))
        campo = _campo_pdf(doc, (c.get("_riquadri") or [c["xref"]])[0])
        js = _js_calcolo(OPERAZIONI[op], nomi, pesi)
        if _script(doc, campo, "C") != js:
            if doc.xref_get_key(campo, "AA")[0] != "dict":
                doc.xref_set_key(campo, "AA", "<<>>")
            doc.xref_set_key(campo, "AA/C", _azione(doc, js))
        ordine.append(campo)
    vecchi = [x for x in _elenco_acroform(doc, "CO") if x not in ordine and doc.xref_object(x) != "null"
              and doc.xref_get_key(x, "AA/C")[0] != "null"]
    if ordine or _elenco_acroform(doc, "CO"):
        _scrivi_elenco(doc, "CO", vecchi + list(dict.fromkeys(ordine)))


def _togli_calcolo(doc, xref):
    for x in {xref, _campo_pdf(doc, xref)}:
        if "/*AnonCalcolo:" in _script(doc, x, "C"):
            doc.xref_set_key(x, "AA/C", "null")


def _rifinisci(doc, xref, c):
    """Suggerimento e sola lettura: valgono per tutti i tipi di campo."""
    import pymupdf
    campo = _campo_pdf(doc, xref)
    aiuto = re.sub(r"\s+", " ", str(c.get("suggerimento") or "")).strip()[:300]
    doc.xref_set_key(campo, "TU", pymupdf.get_pdf_str(aiuto) if aiuto else "null")
    t, ff = doc.xref_get_key(campo, "Ff")
    ff = int(ff) if t == "int" else 0
    doc.xref_set_key(campo, "Ff", str(ff | FF_SOLO_LETTURA if c.get("soloLettura") else ff & ~FF_SOLO_LETTURA))


def _unisci_ripetuti(doc, xref):
    """Lo stesso campo in piu' punti: un solo campo «padre» con un riquadro per pagina, cosi' il valore e' uno."""
    padre = _campo_pdf(doc, xref[0])
    if padre == xref[0]:                        # campo e riquadro nello stesso oggetto: li divido
        padre = doc.get_new_xref()
        voci = []
        for k in ("FT", "Ff", "T", "V", "DA", "Q", "MaxLen", "Opt", "TU", "AA"):
            t, v = doc.xref_get_key(xref[0], k)
            if t != "null":
                voci.append(f"/{k} {_testo_pdf(v) if t == 'string' else v}")
                doc.xref_set_key(xref[0], k, "null")
        doc.update_object(padre, f"<<{' '.join(voci)}>>")
    vecchi = {x for w in xref for x in (w, _campo_pdf(doc, w))} - {padre}
    for x in xref:
        for k in ("FT", "Ff", "T", "V", "MaxLen", "Opt", "TU", "AA"):
            doc.xref_set_key(x, k, "null")
        doc.xref_set_key(x, "Parent", f"{padre} 0 R")
    doc.xref_set_key(padre, "Kids", "[" + " ".join(f"{x} 0 R" for x in xref) + "]")
    doc.xref_set_key(padre, "AnonRipetuto", "true")
    campi = [x for x in _elenco_acroform(doc, "Fields") if x not in vecchi and x != padre]
    _scrivi_elenco(doc, "Fields", campi + [padre])


def _testo_pdf(v):
    import pymupdf
    return pymupdf.get_pdf_str(v)


def _ripetuti_da_rifare(doc, campi):
    """Legami da ricostruire: ci sono riquadri nuovi, cambiati, tolti o staccati. Restituisce (legami, padri vecchi, xref)."""
    gruppi, padri = {}, {}
    for c in campi:
        if c.get("legame") and c["tipo"] in LEGABILI:
            gruppi.setdefault(c["legame"], []).append(c)
    for p in doc:
        for w in p.widgets():
            x = _campo_pdf(doc, w.xref)
            if x != w.xref and doc.xref_get_key(x, "AnonRipetuto")[1] == "true":
                padri.setdefault(x, []).append(w.xref)
    per_xref = {c["xref"]: c for c in campi if c.get("xref")}
    rifare, vecchi, toccati = set(), set(), set()
    for legame, lista in gruppi.items():
        if any(c.get("cambiato") or not c.get("xref") for c in lista):
            rifare.add(legame)
    for padre, figli in padri.items():
        presenti = [per_xref.get(x) for x in figli]
        legami = {c.get("legame") if c else None for c in presenti}
        if len(legami) != 1 or None in legami or legami & rifare:
            vecchi.add(padre)
            rifare |= legami - {None}
            toccati.update(figli)
    for legame in rifare:
        toccati.update(c["xref"] for c in gruppi.get(legame, []) if c.get("xref"))
    return rifare, vecchi, toccati


def _immagine_firma(dati):
    """La firma arriva dalla pagina come PNG: la controllo prima di metterla nel PDF."""
    import binascii
    import pymupdf
    try:
        png = base64.b64decode(str(dati).split(",", 1)[-1], validate=True)
        if len(png) > 12 * 1024 * 1024 or png[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError
        pix = pymupdf.Pixmap(png)
        if pix.width * pix.height > 20_000_000:
            raise ValueError
    except (binascii.Error, ValueError, RuntimeError):
        raise ValueError("L'immagine della firma non è valida: ricaricala.") from None
    return png


CODA_IMMAGINE = "_af_image"        # i lettori PDF riconoscono da qui i campi in cui si puo' caricare un'immagine


def _campo_firma(doc, page, c, nome):
    """Campo vuoto da firmare: «carica» = chi compila ci clicca e sceglie l'immagine; «digitale» = firma con certificato."""
    import pymupdf
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_name = nome
    w.rect = pymupdf.Rect(c["rect"])
    w.border_color = w.fill_color = None
    page.add_widget(w)
    x, L, H = w.xref, w.rect.width, w.rect.height
    campo = _campo_pdf(doc, x)
    for o in {x, campo}:
        for k in ("V", "DA", "Q", "MaxLen", "AA", "AP", "MK", "BS", "Border"):
            doc.xref_set_key(o, k, "null")
    obbligatorio = FF_REQUIRED if c.get("obbligatorio") else 0
    digitale = c.get("modo") == "digitale"
    doc.xref_set_key(campo, "FT", "/Sig" if digitale else "/Btn")
    doc.xref_set_key(campo, "Ff", str(obbligatorio if digitale else obbligatorio | 1 << 16))
    ref = doc.get_new_xref()
    if digitale:
        doc.update_object(ref, f"<</Type/XObject/Subtype/Form/BBox[0 0 {L} {H}]/Resources<<>>>>")
        doc.update_stream(ref, b"q Q")
    else:
        scritta = "Clicca per inserire la firma"
        f = pymupdf.Font("helv")
        dim = max(4, min(10, H * .5, (L - 8) / f.text_length(scritta, 1)))
        risorsa = page.insert_font(fontname="helv")
        doc.update_object(ref, f"<</Type/XObject/Subtype/Form/BBox[0 0 {L} {H}]/Resources<</Font<</F0 {risorsa} 0 R>>>>>>")
        doc.update_stream(ref, (f"q .45 .5 .6 RG .6 w [3 2] 0 d .5 .5 {L-1} {H-1} re S Q BT /F0 {dim} Tf .35 .4 .5 rg "
                                f"{(L-f.text_length(scritta, dim))/2:.3f} {H/2-.34*dim:.3f} Td ({scritta}) Tj ET").encode("ascii"))
        doc.xref_set_key(x, "MK", f"<</TP 1/I {ref} 0 R/IF<</SW/A/S/P/A[.5 .5]/FB true>>>>")
        doc.xref_set_key(x, "H", "/N")
        doc.xref_set_key(x, "A", _azione(doc, "event.target.buttonImportIcon();"))
    doc.xref_set_key(x, "AP", f"<</N {ref} 0 R>>")
    return w


def _ordine_tab(doc, campi):
    """Il tasto TAB segue l'ordine dei campi nell'elenco: nel PDF e' l'ordine dei riquadri in /Annots."""
    per_pagina = {}
    for c in campi:
        for x in c.get("_riquadri") or (c.get("membri") or [c["xref"]] if c.get("xref") else []):
            per_pagina.setdefault(int(c["pagina"]), []).append(x)
    for n, voluti in per_pagina.items():
        pagina = doc[n].xref
        t, v = doc.xref_get_key(pagina, "Annots")
        if t == "xref":
            v = doc.xref_object(int(v.split()[0]))
        attuali = [int(x) for x in re.findall(r"(\d+)\s+\d+\s+R", v)]
        nuovi = [x for x in voluti if x in attuali]
        posti = iter(nuovi)
        messi = set(nuovi)
        finali = [next(posti) if x in messi else x for x in attuali]
        if finali == attuali and not any(c.get("_riquadri") for c in campi if int(c["pagina"]) == n):
            continue                            # niente di nuovo: la pagina resta com'era
        doc.xref_set_key(pagina, "Annots", "[" + " ".join(f"{x} 0 R" for x in finali) + "]")
        if doc.xref_get_key(pagina, "Tabs")[0] != "null":
            doc.xref_set_key(pagina, "Tabs", "null")     # un ordine «per righe/struttura» avrebbe la precedenza


def righe_paragrafo(c):
    """Rettangoli delle righe di un paragrafo: ognuna finisce sul fondo della sua «riga»."""
    x0, y0, x1, y1 = c["rect"]
    n = max(1, int(c.get("righe") or 1))
    passo = float(c.get("interlinea") or (y1 - y0) / n)
    alt = passo if c.get("_blocco") else min(passo, max(float(c.get("dim") or 11), 8) * 1.75)
    return [[x0, y0 + passo * (k + 1) - alt, x1, y0 + passo * (k + 1)] for k in range(n)]


def _riquadro_in_righe(c):
    """I lettori PDF ignorano l'interlinea dei campi a piu' righe: appena si scrive, il testo scivola rispetto al foglio.
    Percio' il riquadro diventa una riga per campo, alla distanza scelta (se non si chiede un campo unico)."""
    if c["tipo"] != "riquadro" or c.get("fisso") or c.get("unico"):
        return c
    auto = not c.get("interlinea")
    if auto and c.get("xref") and not c.get("righeLibere"):
        return c                                 # riquadro fatto con un altro programma: resta com'e'
    if c.get("membri") and not c.get("cambiato"):
        return c
    x0, y0, x1, y1 = [float(v) for v in c["rect"]]
    H, dim = y1 - y0, float(c.get("dim") or 11)
    passo = float(c.get("interlinea") or dim * 1.2)
    libere, scarto = int(c.get("righeLibere") or 0), float(c.get("scarto") or 0)
    if not (math.isfinite(passo) and math.isfinite(scarto) and 1 <= passo <= 1000 and 0 <= libere <= 1000 and x1 - x0 > 10):
        raise ValueError(f"Verifica misure, righe e interlinea di «{c['nome']}».")
    n = libere or max(1, int((H - max(0, scarto) + .5) / passo))
    if n > 1000:
        raise ValueError(f"Troppe righe in «{c['nome']}»: aumenta l'interlinea.")
    alto = ((H - n * passo) / 2 if libere else 0) + scarto
    if dim > passo or alto + passo / 2 < .56 * dim - .05 or alto + (n - .5) * passo + .56 * dim > H + .05:
        if auto and not libere:
            return c
        raise ValueError(f"In «{c['nome']}» il testo uscirebbe dal riquadro: aumenta lo spazio o riduci carattere, righe o interlinea.")
    blocco = f"[{x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} {passo:.6f} {libere} {scarto:.4f} {n}]"
    return {**c, "tipo": "paragrafo", "cambiato": True, "dim": dim, "righe": n, "interlinea": passo, "maxlen": 0,
            "rect": [x0, y0 + alto, x1, y0 + alto + n * passo], "_blocco": blocco}


def crea(id_, campi, firme=None, *, blocca_calcoli=False):
    import pymupdf
    import salva_pdf
    info = file_caricati.get(id_)
    if info is None:
        raise salva_pdf.Scaduto()
    info["caricato"] = time.time()
    doc = pymupdf.open(stream=info["pdf"], filetype="pdf")
    rotazioni = [p.rotation for p in doc]
    for p in doc:
        p.set_rotation(0)
    calcolati, per_uid = _ordine_calcoli(campi)
    if blocca_calcoli:
        _calcola_iniziali(calcolati, per_uid)
        for c in calcolati:
            c["soloLettura"] = True
            for uid in c["calcolo"]["fonti"]:
                per_uid[uid]["soloLettura"] = True
    else:
        for c in calcolati:
            c.update(valore="", cambiato=True, soloLettura=True)
    for c in campi:
        _controlla_iniziale(c)
    campi = [_riquadro_in_righe(c) for c in campi]
    calcolati = [c for c in calcolati if 0 <= int(c["pagina"]) < len(doc)]
    per_uid = {c["uid"]: c for c in campi if c.get("uid") is not None}      # i riquadri ora sono divisi in righe
    legami, padri_vecchi, staccati = _ripetuti_da_rifare(doc, campi)
    tenuti = {x: c for c in campi if c.get("xref") for x in (c.get("membri") or [c["xref"]])}
    radio_presenti = {w.xref for p in doc for w in p.widgets() if w.field_type==pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON
                      and doc.xref_get_key(_campo_pdf(doc,w.xref),"AnonGruppo")[1]=="true"}
    ricrea_radio = radio_presenti != {c.get("xref") for c in campi if c["tipo"]=="radio"} or any(
        c.get("cambiato") and c.get("xref") in radio_presenti for c in campi)
    nomi_usati, rinomina = set(), {}
    con_valore, da_rifare = False, []
    # 1) campi gia' presenti: tolgo quelli cancellati o da rifare, aggiorno quelli cambiati
    for p in doc:
        for w in list(p.widgets()):
            c = tenuti.get(w.xref)
            if c is None:
                p.delete_widget(w)
                continue
            if c.get("membri") and not c.get("cambiato"):
                nomi_usati.add(w.field_name)
                continue
            rifare = w.xref in staccati or c.get("cambiato") and (c.get("membri") or c["tipo"] in ("paragrafo","menu","lista","firma") or c.get("fisso") or c.get("tipo_originale", c["tipo"]) != c["tipo"]
                                             or c["pagina"] != p.number)
            if rifare or (ricrea_radio and w.xref in radio_presenti):
                p.delete_widget(w)
                da_rifare.append(c)
                continue
            nuovo_nome = nome_valido(c.get("nome"))
            if c.get("cambiato") and nuovo_nome and c["tipo"] != "radio" and c["nome"] != w.field_name:
                rinomina[_campo_pdf(doc, w.xref)] = (w.field_name or "", nuovo_nome)
            elif _campo_pdf(doc, w.xref) not in rinomina:
                nomi_usati.add(w.field_name)
            if not c.get("cambiato"):
                if c["tipo"] == "spunta" and c.get("segno") == "x":
                    # Alcuni editor rigenerano la spunta pur conservando MK/CA.
                    _bordo_spunta(doc, w, c.get("bordo") is not False, "x")
                continue
            if c["tipo"] not in ("testo", "riquadro", "caselle"):
                mossa = max(abs(a - b) for a, b in zip(w.rect, c["rect"])) > 0.01
                if mossa:
                    w.rect = pymupdf.Rect(c["rect"])
                    w.update()
                if c["tipo"]=="spunta" and (c.get("bordoModificato") or c.get("segno")=="x" or (mossa and c.get("bordo") is False)):
                    _bordo_spunta(doc,w,c.get("bordo") is not False,c.get("segno"))
                if bool(w.field_flags & FF_REQUIRED) != bool(c.get("obbligatorio")):
                    _imposta_obbligatorio(doc, w.xref, c.get("obbligatorio"))
                if c["tipo"] != "altro":
                    _rifinisci(doc, w.xref, c)
                continue
            w.rect = pymupdf.Rect(c["rect"])
            if c["tipo"] in ("testo", "riquadro", "caselle"):
                w.text_fontsize = float(c.get("dim") or 0)
                w.text_maxlen = int(c.get("maxlen") or 0)
                _prepara(w,c)
            w.update()
            _imposta_testo(doc, w.xref, c, multilinea=c["tipo"] == "riquadro")
            _imposta_formato(doc, w.xref, c.get("formato") or "libero" if c["tipo"] == "testo" else "libero", _decimali(c))
            if not c.get("calcolo"):
                _togli_calcolo(doc, w.xref)
            _rifinisci(doc, w.xref, c)
            _aspetto(doc,p,w,c)
            con_valore = con_valore or bool(w.field_value)
    for c in da_rifare:
        c["xref"] = c["membri"] = None
    if padri_vecchi:
        _scrivi_elenco(doc, "Fields", [x for x in _elenco_acroform(doc, "Fields") if x not in padri_vecchi])
    _rinomina_paragrafi(doc, rinomina, nomi_usati)
    _rinomina(doc, rinomina, nomi_usati)
    _risorse_font(doc)
    # 2) campi nuovi
    gruppi, ripetuti, immagini = {}, {}, {}
    creati = 0
    for c in campi:
        if c.get("xref") or c["tipo"] == "altro":
            continue
        if not 0 <= int(c["pagina"]) < len(doc):
            continue
        page = doc[int(c["pagina"])]
        if c["tipo"] == "firma" and c.get("modo") == "immagine":
            chiave = str(c.get("immagine"))
            if not page.is_wrapped:
                page.wrap_contents()             # altrimenti la firma seguirebbe le trasformazioni lasciate aperte dalla pagina
            if chiave not in immagini:
                immagini[chiave] = page.insert_image(pymupdf.Rect(c["rect"]), stream=_immagine_firma((firme or {}).get(chiave)), keep_proportion=False)
            else:
                page.insert_image(pymupdf.Rect(c["rect"]), xref=immagini[chiave], keep_proportion=False)
            creati += 1
            continue
        base = nome_valido(c.get("nome")) or "Campo"
        if c["tipo"] == "firma" and c.get("modo") != "digitale":
            base += CODA_IMMAGINE
        nome, k = base, 2
        while nome in nomi_usati or any(u.startswith(nome + " riga ") for u in nomi_usati):
            nome = f"{base} {k}" if not base.endswith(CODA_IMMAGINE) else f"{base[:-len(CODA_IMMAGINE)]} {k}{CODA_IMMAGINE}"
            k += 1
        nomi_usati.add(nome)
        if c.get("legame") in legami and c["tipo"] in LEGABILI:
            ripetuti.setdefault(c["legame"], []).append(c)
        if c["tipo"] == "radio":
            gruppi.setdefault(nome_valido(c.get("gruppo","")),[]).append(c)
            creati += 1
        elif c["tipo"] == "firma":
            c["_riquadri"] = [_campo_firma(doc, page, c, nome).xref]
            _rifinisci(doc, c["_riquadri"][0], c)
            creati += 1
        elif c["tipo"] in ("menu","lista"):
            c["_riquadri"] = [_scelta(page,c,nome).xref]
            creati += 1
        elif c["tipo"] == "riquadro" and c.get("fisso"):
            if not c.get("interlinea"):
                raise ValueError("Scegli l’interlinea per il testo fisso.")
            _aspetto(doc,page,None,c)
        elif c["tipo"] == "paragrafo":
            r_righe = righe_paragrafo(c)
            if not c.get("dim"):
                c["dim"] = 11
            stile = (1 if c.get("grassetto") else 0) + (2 if c.get("corsivo") else 0)
            fam = c.get("font") if c.get("font") in FAMIGLIE else "helv"
            testi = _testo_in_righe(c, len(r_righe), r_righe[0][2] - r_righe[0][0] - 6, fam, stile)
            c["_riquadri"] = []
            for k, rr in enumerate(r_righe, 1):
                js = _js_paragrafo(nome + " riga ", k, len(r_righe), float(c["dim"]), (rr[2] - rr[0]) - 6, fam, stile, bool(c.get("_blocco")))
                if c.get("_blocco") and k < len(r_righe):      # Invio passa alla riga sotto
                    js += ("if(event.commitKey===2){var g=this.getField(%s);if(g){g.setFocus();}}" % json.dumps(f"{nome} riga {k + 1}"),)
                w = _aggiungi(doc, page, {**c, "valore": testi[k - 1]}, rr, f"{nome} riga {k}", js)
                c["_riquadri"].append(w.xref)
                if c.get("_blocco"):
                    doc.xref_set_key(_campo_pdf(doc, w.xref), "AnonBlocco", c["_blocco"])
                nomi_usati.add(f"{nome} riga {k}")
            creati += 1
        else:
            c["_riquadri"] = [_aggiungi(doc, page, c, c["rect"], nome).xref]
            creati += 1
    _gruppi(doc,gruppi,nomi_usati)
    for lista in ripetuti.values():
        if len(lista) > 1:
            _unisci_ripetuti(doc, [c["_riquadri"][0] for c in lista])
    _scrivi_calcoli(doc, calcolati, per_uid)
    if blocca_calcoli:
        # Anche i widget importati e rimasti invariati saltano _rifinisci.
        for c in calcolati:
            for uid in [c["uid"], *c["calcolo"]["fonti"]]:
                fonte = per_uid[uid]
                for x in fonte.get("_riquadri") or fonte.get("membri") or [fonte.get("xref")]:
                    if x:
                        campo = _campo_pdf(doc, x)
                        tipo, valore = doc.xref_get_key(campo, "Ff")
                        flags = int(valore) if tipo == "int" else 0
                        doc.xref_set_key(campo, "Ff", str(flags | FF_SOLO_LETTURA))
    if calcolati and not blocca_calcoli:
        for c in calcolati:
            x = _campo_pdf(doc, (c.get("_riquadri") or [c["xref"]])[0])
            doc.xref_set_key(x, "DV", "null")
            doc.xref_set_key(x, "V", "()")
        # Conserva eventuali destinazioni e azioni di apertura già presenti.
        if doc.xref_get_key(doc.pdf_catalog(), "OpenAction")[0] == "null":
            doc.xref_set_key(doc.pdf_catalog(), "OpenAction", _azione(doc, "this.calculateNow();"))
    _ordine_tab(doc, campi)
    for p, rot in zip(doc, rotazioni):
        p.set_rotation(rot)
    if any(c["tipo"] in ("caselle", "spunta") or (c["tipo"]=="riquadro" and c.get("interlinea") and not c.get("fisso")) for c in campi):
        obj = doc.pdf_catalog()
        tipo, v = doc.xref_get_key(obj,"AcroForm")
        if tipo=="xref":
            doc.xref_set_key(int(v.split()[0]),"NeedAppearances","false")
        else:
            doc.xref_set_key(obj,"AcroForm/NeedAppearances","false")
    elif con_valore:
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/NeedAppearances", "true")
    totale = sum(1 for p in doc for _ in p.widgets())
    dati = salva_pdf.salva(doc)
    return dati, {"campi": len(campi), "nuovi": creati, "widget": totale}
