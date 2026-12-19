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
  riquadro   campo unico a piu' righe (interlinea decisa dal lettore PDF)
  spunta     casella da spuntare
  altro      campi gia' presenti di altri tipi (scelte, pulsanti, firme): si possono spostare o togliere

Caratteri: Helvetica (= Arial), Times (= Times New Roman), Courier, con grassetto e corsivo.
Sono i 12 caratteri standard dei PDF: si vedono uguali su ogni computer e telefono senza incorporarli.
MuPDF sa disegnare solo Helv/TiRo/Cour: per gli altri scrivo io il /DA e le risorse /DR; i campi nuovi
sono vuoti, quindi l'aspetto lo disegna il lettore PDF quando si scrive.
"""
import base64
import json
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

def carica(nome, dati):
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
                       "img": base64.b64encode(pix.tobytes("jpg", jpg_quality=85)).decode()})
    esistenti = _campi_esistenti(doc)
    trovati = rileva(doc, esistenti)
    id_ = uuid.uuid4().hex[:12]
    file_caricati[id_] = {"nome": nome, "pdf": dati, "caricato": time.time()}
    return {"id": id_, "nome": nome, "pagine": pagine, "esistenti": esistenti, "trovati": trovati,
            "caratteri": sorted({p_font for p_font in _caratteri_documento(doc)})}


def _caratteri_documento(doc):
    """Solo per informazione: i caratteri usati dal documento (per suggerire la famiglia piu' simile)."""
    nomi = set()
    for p in doc:
        for f in p.get_fonts():
            nomi.add(re.sub(r"^[A-Z]{6}\+", "", f[3]))
    return nomi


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


def _campi_esistenti(doc):
    import pymupdf
    campi = []
    for p in doc:
        for w in p.widgets():
            r = w.rect
            base = {"xref": w.xref, "pagina": p.number, "rect": [r.x0, r.y0, r.x1, r.y1],
                    "nome": w.field_name or "", "obbligatorio": bool(w.field_flags & FF_REQUIRED)}
            if w.field_type == pymupdf.PDF_WIDGET_TYPE_TEXT:
                risorsa, dim, colore = _leggi_da(_da_del_campo(doc, w.xref))
                fam, stile = DA_A_FONT.get(risorsa, (None, 0))
                t, q = doc.xref_get_key(w.xref, "Q")
                fmt = doc.xref_get_key(w.xref, "AA/F")[1]
                base.update({
                    "tipo": "riquadro" if w.field_flags & FF_MULTILINE else "testo",
                    "font": fam or "orig:" + risorsa, "grassetto": stile in (1, 3), "corsivo": stile in (2, 3),
                    "dim": dim, "colore": colore, "allinea": int(q) if t == "int" else 0,
                    "formato": "data" if "AFDate" in (doc.xref_object(int(fmt.split()[0])) if fmt.endswith("R") else fmt) else "libero",
                    "maxlen": w.text_maxlen or 0, "valore": w.field_value or ""})
            elif w.field_type == pymupdf.PDF_WIDGET_TYPE_CHECKBOX:
                base.update({"tipo": "spunta"})
            else:
                base.update({"tipo": "altro", "descrizione": w.field_type_string})
            campi.append(base)
    return campi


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
        if any(x0 - 2 <= c[0] and c[2] <= x1 + 2 and abs(c[3] - y) <= 2 for c in celle):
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
        destra = _testo([d for x in rr for d in x["car"] if d["x0"] > q.x1][:40])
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

def _js_paragrafo(prefisso, i, n, dim, larghezza, famiglia, stile):
    """Script per la riga i (1..n) di un paragrafo fatto di righe separate.

    Restituisce (tasti, convalida):
      tasti     mentre scrivi in fondo alla riga e la riga e' piena: l'ultima parola passa alla riga
                sotto (se e' vuota) e il cursore la segue;
      convalida quando lasci la riga (anche dopo un «incolla», una cancellazione o una modifica in mezzo):
                ridistribuisce il testo di questa riga e di quelle sotto come un paragrafo continuo
                (le righe sotto risalgono se c'e' posto). Se non ci sta tutto, l'ultima riga tiene il resto
                cosi' com'e' (senza spazi aggiunti) e il lettore fa un bip.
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
        "function capo(s){var out=[],r='',p=s.split(' ');for(var k=0;k<p.length;k++){var x=r===''?p[k]:r+' '+p[k];"
        "if(w(x)<=MAX){r=x;}else{if(r!==''){out.push(r);}r=p[k];while(w(r)>MAX){var j=r.length;while(j>1&&w(r.substring(0,j))>MAX){j--;}"
        "out.push(r.substring(0,j));r=r.substring(j);}}}out.push(r);return out;}"
    ) % (json.dumps(prefisso), n, i, round(dim, 2), round(larghezza, 2), json.dumps(larg, separators=(",", ":")), medio)
    tasti = comune + (
        # la riga sotto ha appena ricevuto la parola spostata e il lettore PDF l'ha selezionata tutta:
        # il primo tasto va aggiunto in fondo invece di sostituirla
        "var pc=global.__parCoda;if(!event.willCommit&&pc&&pc.f===event.target.name){global.__parCoda=null;"
        "if(event.value===pc.t&&event.selStart===0&&event.selEnd===event.value.length&&event.change.length===1)"
        "{event.selStart=event.value.length;event.selEnd=event.value.length;}}"
        "if(!event.willCommit&&I<N){var nuovo=AFMergeChange(event);"
        "if(w(nuovo)>MAX&&event.change.length<=2&&event.selStart>=event.value.length){"
        "var g=this.getField(P+(I+1));if(g&&g.valueAsString===''){"
        "var sp=nuovo.lastIndexOf(' ');"
        "if(sp>=event.value.length){var cd=nuovo.substring(sp+1);event.change='';"
        "if(cd!==''){g.value=cd;global.__parCoda={f:P+(I+1),t:cd};}g.setFocus();}"
        "else if(sp>0){var coda=nuovo.substring(sp+1);event.selStart=sp;event.selEnd=event.value.length;event.change='';"
        "g.value=coda;global.__parCoda={f:P+(I+1),t:coda};g.setFocus();}"
        "else{g.value=event.change;global.__parCoda={f:P+(I+1),t:event.change};event.change='';g.setFocus();}}}}"
    )
    convalida = comune + (
        # __parOcc: mentre questa riga scrive in quelle sotto, la loro convalida non deve ripartire
        "if(global.__parOcc){return;}"
        "var v=String(event.value).replace(/[\\r\\n\\t]+/g,' ');var dopo=[];"
        "for(var k=I+1;k<=N;k++){var f=this.getField(P+k);if(f&&f.valueAsString!==''){dopo.push(f.valueAsString);}}"
        "if(w(v)<=MAX&&!dopo.length){if(v!==event.value){event.value=v;}return;}"
        "var tutto=dopo.length?v.replace(/ +$/,'')+' '+dopo.join(' '):v;"
        "var pre=tutto.match(/^ */)[0];tutto=tutto.substring(pre.length);"
        "var righe=capo(tutto),posto=N-I+1;"
        "if(righe.length>posto){var pos=0;for(var k=0;k<posto-1;k++){pos=tutto.indexOf(righe[k],pos)+righe[k].length;}"
        "righe=righe.slice(0,posto-1).concat([tutto.substring(pos).replace(/^ /,'')]);app.beep(0);}"
        "righe[0]=pre+righe[0];"
        "global.__parOcc=true;try{event.value=righe[0];"
        "for(var k=I+1;k<=N;k++){var f=this.getField(P+k);if(f){var nv=righe[k-I]||'';if(f.valueAsString!==nv){f.value=nv;}}}}"
        "finally{global.__parOcc=false;}"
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


def _aggiungi(doc, page, c, rect, nome, script=None):
    import pymupdf
    w = pymupdf.Widget()
    w.rect = pymupdf.Rect(rect)
    w.field_name = nome
    w.border_color = None
    w.fill_color = None
    if c["tipo"] == "spunta":
        w.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
        w.field_value = False
        w.border_color = (0, 0, 0)
        w.border_width = 0.8
    else:
        w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        w.text_font = "Helv"
        w.text_fontsize = float(c.get("dim") or 0)
        if c.get("maxlen"):
            w.text_maxlen = int(c["maxlen"])
        if c.get("formato") == "data":
            w.script_format = 'AFDate_FormatEx("dd/mm/yyyy");'
            w.script_stroke = 'AFDate_KeystrokeEx("dd/mm/yyyy");'
        if script:
            w.script_stroke, w.script_change = script
    page.add_widget(w)
    if c["tipo"] != "spunta":
        _imposta_testo(doc, w.xref, c, multilinea=c["tipo"] == "riquadro")
    elif c.get("obbligatorio"):
        campo = _campo_pdf(doc, w.xref)
        t, ff = doc.xref_get_key(campo, "Ff")
        doc.xref_set_key(campo, "Ff", str((int(ff) if t == "int" else 0) | FF_REQUIRED))
    return w


def righe_paragrafo(c):
    """Rettangoli delle righe di un paragrafo: ognuna finisce sul fondo della sua «riga»."""
    x0, y0, x1, y1 = c["rect"]
    n = max(1, int(c.get("righe") or 1))
    passo = float(c.get("interlinea") or (y1 - y0) / n)
    alt = min(passo, max(float(c.get("dim") or 11), 8) * 1.75)
    return [[x0, y0 + passo * (k + 1) - alt, x1, y0 + passo * (k + 1)] for k in range(n)]


def crea(id_, campi):
    import pymupdf
    import salva_pdf
    if id_ not in file_caricati:
        raise ValueError("Il file non è più in memoria (passata un'ora o programma riavviato): ricaricalo.")
    info = file_caricati[id_]
    doc = pymupdf.open(stream=info["pdf"], filetype="pdf")
    rotazioni = [p.rotation for p in doc]
    for p in doc:
        p.set_rotation(0)
    tenuti = {c["xref"]: c for c in campi if c.get("xref")}
    nomi_usati = set()
    con_valore = False
    # 1) campi gia' presenti: tolgo quelli cancellati o da rifare, aggiorno quelli cambiati
    for p in doc:
        for w in list(p.widgets()):
            c = tenuti.get(w.xref)
            if c is None:
                p.delete_widget(w)
                continue
            rifare = c.get("cambiato") and (c["tipo"] == "paragrafo" or c.get("tipo_originale", c["tipo"]) != c["tipo"]
                                             or c["pagina"] != p.number)
            if rifare:
                p.delete_widget(w)
                c["xref"] = None
                continue
            nomi_usati.add(w.field_name)
            if not c.get("cambiato"):
                continue
            w.rect = pymupdf.Rect(c["rect"])
            if c["tipo"] in ("testo", "riquadro"):
                w.text_fontsize = float(c.get("dim") or 0)
                w.text_maxlen = int(c.get("maxlen") or 0)
            nuovo_nome = nome_valido(c.get("nome"))
            if nuovo_nome and nuovo_nome != w.field_name and nuovo_nome not in nomi_usati:
                w.field_name = nuovo_nome
                nomi_usati.add(nuovo_nome)
            w.update()
            if c["tipo"] in ("testo", "riquadro"):
                _imposta_testo(doc, w.xref, c, multilinea=c["tipo"] == "riquadro")
                con_valore = con_valore or bool(w.field_value)
    _risorse_font(doc)
    # 2) campi nuovi
    creati = 0
    for c in campi:
        if c.get("xref") or c["tipo"] == "altro":
            continue
        if not 0 <= int(c["pagina"]) < len(doc):
            continue
        page = doc[int(c["pagina"])]
        base = nome_valido(c.get("nome")) or "Campo"
        nome, k = base, 2
        while nome in nomi_usati or any(u.startswith(nome + " riga ") for u in nomi_usati):
            nome = f"{base} {k}"
            k += 1
        nomi_usati.add(nome)
        if c["tipo"] == "paragrafo":
            r_righe = righe_paragrafo(c)
            if not c.get("dim"):
                c["dim"] = 11
            stile = (1 if c.get("grassetto") else 0) + (2 if c.get("corsivo") else 0)
            fam = c.get("font") if c.get("font") in FAMIGLIE else "helv"
            for k, rr in enumerate(r_righe, 1):
                js = _js_paragrafo(nome + " riga ", k, len(r_righe), float(c["dim"]), (rr[2] - rr[0]) - 6, fam, stile)
                _aggiungi(doc, page, c, rr, f"{nome} riga {k}", js)
                nomi_usati.add(f"{nome} riga {k}")
            creati += 1
        else:
            _aggiungi(doc, page, c, c["rect"], nome)
            creati += 1
    for p, rot in zip(doc, rotazioni):
        p.set_rotation(rot)
    if con_valore:
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm/NeedAppearances", "true")
    totale = sum(1 for p in doc for _ in p.widgets())
    dati = salva_pdf.salva(doc)
    return dati, {"campi": len(campi), "nuovi": creati, "widget": totale}
