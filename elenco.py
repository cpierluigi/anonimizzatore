"""Moduli «Da elenco»: un PDF per ogni riga di un foglio Excel o CSV (attestati, autorizzazioni...).

1) leggi(): apre .xlsx, .xlsm, .csv e .txt senza librerie in piu'. Restituisce i valori COME SI VEDONO in Excel
   (date, zeri davanti, virgola dei decimali) e segnala le righe nascoste da un filtro.
2) crea(): prepara una volta sola il PDF di base (moduli.crea, senza i campi da riempire), poi per ogni riga ci scrive
   i dati con un carattere incorporato: cosi' vanno bene anche lettere come ș, ł, đ, che i campi dei moduli non hanno.
   Un testo troppo lungo viene rimpicciolito fino a META'; sotto, la riga si ferma con un messaggio chiaro.
"""
import csv
import datetime
import io
import os
import re
import shutil
import unicodedata
import zipfile
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

MAX_RIGHE = 1000
MAX_COLONNE = 100
MINIMO = .5                    # quanto si puo' rimpicciolire un testo per farlo stare
CARATTERI = {"helv": "Arial", "times": "Times New Roman", "cour": "Courier New"}
RIMEDIO = {"helv": "helv", "times": "tiro", "cour": "cour"}
VERI = {"si", "sì", "x", "1", "vero", "true", "yes", "ok", "✓", "✔"}
TIPI = ("testo", "riquadro", "caselle", "paragrafo", "menu", "lista", "spunta", "radio")


# ---------------------------------------------------------------- lettura dell'elenco

def leggi(nome, dati):
    """{"fogli": [{"nome", "righe": [[testo...]], "nascoste": [indici]}]}"""
    minuscolo = nome.lower()
    if dati[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError(f"«{nome}» è un Excel vecchio (.xls) oppure ha una password: aprilo e salvalo come .xlsx senza password.")
    if dati[:2] == b"PK" and minuscolo.endswith((".xlsx", ".xlsm")):
        fogli = _xlsx(nome, dati)
    elif minuscolo.endswith((".csv", ".txt", ".tsv")):
        fogli = [{"nome": "Elenco", "righe": _csv(dati), "nascoste": []}]
    else:
        raise ValueError(f"«{nome}»: serve un Excel (.xlsx) o un CSV. Se è un altro tipo di foglio, aprilo e salvalo come .xlsx.")
    fogli = [f for f in (_pulisci(f) for f in fogli) if f["righe"]]
    if not fogli:
        raise ValueError(f"«{nome}» non contiene dati.")
    return {"nome": nome, "fogli": fogli}


def _pulisci(f):
    """Via le righe vuote e le colonne vuote in fondo e a sinistra."""
    tenute = [i for i, r in enumerate(f["righe"]) if any(v.strip() for v in r)]
    if not tenute:
        return {**f, "righe": []}
    if len(tenute) > MAX_RIGHE + 20:
        raise ValueError(f"Nel foglio «{f['nome']}» ci sono {len(tenute)} righe: il massimo è {MAX_RIGHE}. Dividi l'elenco.")
    piene = [c for i in tenute for c, v in enumerate(f["righe"][i]) if v.strip()]
    da, a = min(piene), max(piene) + 1
    if a - da > MAX_COLONNE:
        raise ValueError(f"Nel foglio «{f['nome']}» ci sono troppe colonne: il massimo è {MAX_COLONNE}.")
    righe = [[unicodedata.normalize("NFC", v).strip() for v in (f["righe"][i] + [""] * a)[da:a]] for i in tenute]
    return {**f, "righe": righe, "nascoste": [k for k, i in enumerate(tenute) if i in f["nascoste"]]}


def _csv(dati):
    if dati[:2] in (b"\xff\xfe", b"\xfe\xff"):
        testo = dati.decode("utf-16", "replace")
    else:
        try:
            testo = dati.decode("utf-8-sig")
        except UnicodeDecodeError:
            testo = dati.decode("cp1252", "replace")
    testo = testo.replace("\0", "")
    if testo.lower().startswith("sep="):                 # riga speciale di Excel
        testo = testo.partition("\n")[2]
    prime = [r for r in testo.splitlines() if r.strip()][:10]

    def voto(d):                                         # il separatore che da' piu' spesso lo stesso numero di colonne
        conti = [len(r) for r in csv.reader(prime, delimiter=d)]
        return (sum(n == conti[0] for n in conti) if conti and conti[0] > 1 else 0, conti[0] if conti else 0)
    separatore = max(";\t,|", key=voto)
    try:
        return list(csv.reader(io.StringIO(testo, newline=""), delimiter=separatore))
    except csv.Error:
        raise ValueError("Il CSV è rovinato: aprilo con Excel e salvalo come .xlsx.")


def _loc(e):
    return e.tag.rsplit("}", 1)[-1]


def _testo(e):
    """Testo di una cella o di una stringa condivisa, senza le note di pronuncia."""
    if _loc(e) == "t":
        return e.text or ""
    return "" if _loc(e) in ("rPh", "phoneticPr", "rPr") else "".join(_testo(x) for x in e)


def _xlsx(nome, dati):
    import posixpath
    from xml.etree import ElementTree as ET
    try:
        z = zipfile.ZipFile(io.BytesIO(dati))
        if sum(i.file_size for i in z.infolist()) > 400 * 1024 * 1024:
            raise ValueError(f"«{nome}» è troppo grande: copia l'elenco in un foglio nuovo.")
        nomi = set(z.namelist())

        def xml(p):
            return ET.fromstring(z.read(p))
        libro = xml("xl/workbook.xml")
        legami = {r.get("Id"): r.get("Target") for r in xml("xl/_rels/workbook.xml.rels")}
        condivise = [_testo(si) for si in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in nomi else []
        formati = _formati(xml("xl/styles.xml")) if "xl/styles.xml" in nomi else []
        base = datetime.datetime(1904, 1, 1) if any(_loc(e) == "workbookPr" and e.get("date1904") in ("1", "true") for e in libro) \
            else datetime.datetime(1899, 12, 30)
        fogli = []
        for s in (s for e in libro if _loc(e) == "sheets" for s in e):
            if s.get("state") in ("hidden", "veryHidden"):
                continue
            meta = next((legami.get(v) for k, v in s.attrib.items() if k.endswith("}id")), None)
            p = posixpath.normpath(posixpath.join("xl", meta or "")) if not (meta or "").startswith("/") else meta[1:]
            if p not in nomi or "worksheets" not in p:
                continue                                 # un foglio con solo un grafico
            fogli.append({"nome": s.get("name") or "Foglio", **_foglio(z.open(p), condivise, formati, base)})
        return fogli
    except (zipfile.BadZipFile, KeyError, ET.ParseError, IndexError, UnicodeDecodeError):
        raise ValueError(f"«{nome}» è rovinato: aprilo con Excel, salvalo di nuovo e riprova.")


_DATE = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))
_PRONTI = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 18: "h:mm", 19: "h:mm", 20: "h:mm", 21: "h:mm:ss", 22: "d/m/yy h:mm",
           37: "#,##0", 38: "#,##0", 39: "#,##0.00", 40: "#,##0.00", 45: "mm:ss", 46: "h:mm:ss", 47: "mm:ss"}


def _formati(stili):
    """Per ogni stile di cella: (codice del formato, e' una data?)."""
    codici = {int(n.get("numFmtId")): n.get("formatCode") or "" for e in stili if _loc(e) == "numFmts" for n in e}
    fuori = []
    for x in (x for e in stili if _loc(e) == "cellXfs" for x in e):
        n = int(x.get("numFmtId") or 0)
        codice = codici.get(n, _PRONTI.get(n, "d/m/y" if n in _DATE else ""))
        simboli = re.findall(r"\[\$([^\]-]*)", codice)   # [$€-410]
        nudo = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|_.|\*.', "", codice.split(";")[0])
        data = n in _DATE or bool(re.search("[dmyhsDMYHS]", nudo)) and not re.search("general", nudo, re.I)
        euro = "€" in codice.split(";")[0] or "€" in simboli
        fuori.append((nudo, data, euro))
    return fuori


def _numero_visto(v, formato, base):
    """Il numero come lo mostra Excel."""
    nudo, data, euro = formato
    try:
        x = Decimal(v)
    except InvalidOperation:
        return v
    if not x.is_finite():
        return v
    if data:
        try:
            # al secondo: i decimali di Excel non sono esatti
            q = base + datetime.timedelta(seconds=round(float(x) * 86400))
        except OverflowError:
            return v
        ora = bool(re.search("[hH]", nudo))
        giorno = bool(re.search("[dDyY]", nudo)) or not ora and x >= 1
        return " ".join(([f"{q:%d/%m/%Y}"] if giorno else []) + ([f"{q:%H:%M}"] if ora or not giorno else []))
    per = "%" in nudo
    if per:
        x *= 100
    cifre = re.sub(r"[^0#?.,]", "", nudo)
    if cifre and "E" not in nudo.upper():
        intero, _, dec = cifre.partition(".")
        x = x.quantize(Decimal(1).scaleb(-len(re.sub("[^0#?]", "", dec))), ROUND_HALF_UP)
        s = f"{x:,f}" if "," in intero else f"{x:f}"
        if "#" in dec:
            s = s.rstrip("0").rstrip(".")
        zeri = intero.count("0")
        if "," not in intero and zeri > 1:               # «00123»: gli zeri davanti restano
            segno, s = ("-", s[1:]) if s.startswith("-") else ("", s)
            a, p, b = s.partition(".")
            s = segno + a.zfill(zeri) + p + b
    else:
        s = f"{Decimal(f'{float(x):.15g}'):f}"
        s = s.rstrip("0").rstrip(".") if "." in s else s
    s = s.replace(",", "#").replace(".", ",").replace("#", ".")
    return s + ("%" if per else " €" if euro else "")


def _foglio(f, condivise, formati, base):
    from xml.etree import ElementTree as ET
    righe, nascoste, n = [], set(), -1
    for _, e in ET.iterparse(f):
        if _loc(e) != "row":
            continue
        n = int(e.get("r") or n + 2) - 1
        celle, c = [], -1
        for x in e:
            if _loc(x) != "c":
                continue
            m = re.match("[A-Z]+", x.get("r") or "")
            if m:
                c = 0
                for ch in m.group():
                    c = c * 26 + ord(ch) - 64
                c -= 1
            else:
                c += 1
            if c > 16383:
                break
            tipo, v = x.get("t") or "n", next((y.text or "" for y in x if _loc(y) == "v"), "")
            if tipo == "inlineStr":
                v = "".join(_testo(y) for y in x if _loc(y) == "is")
            elif tipo == "s":
                v = condivise[int(v)] if v else ""
            elif tipo == "b":
                v = "Sì" if v == "1" else "No"
            elif tipo == "e":
                v = ""                                   # #N/D e simili
            elif tipo == "d":
                m = re.match(r"(\d{4})-(\d\d)-(\d\d)", v)
                v = f"{m[3]}/{m[2]}/{m[1]}" if m else v
            elif tipo == "n" and v:
                s = int(x.get("s") or 0)
                v = _numero_visto(v, formati[s] if s < len(formati) else ("", False, False), base)
            if v:
                celle += [""] * (c + 1 - len(celle))
                celle[c] = v
        if celle:
            if len(righe) > 100_000:
                raise ValueError("Il foglio ha troppe righe: copia solo l'elenco in un foglio nuovo.")
            if e.get("hidden") in ("1", "true"):
                nascoste.add(len(righe))
            righe.append(celle)
        e.clear()
    return {"righe": righe, "nascoste": nascoste}


# ---------------------------------------------------------------- un PDF per riga

def _sostituisci(modello, riga):
    """«Cognome» «Nome» -> Rossi Maria. Il resto del testo rimane."""
    def uno(m):
        if m.group(1) not in riga:
            raise ValueError(f"Nell'elenco non c'è la colonna «{m.group(1)}».")
        return riga[m.group(1)]
    t = re.sub("«([^«»]*)»", uno, str(modello))
    return "\n".join(re.sub(r"[ \t]+", " ", r).strip() for r in t.replace("\r\n", "\n").split("\n")).strip()


class _Penna:
    """Scrive nei riquadri con caratteri di Windows incorporati, rimpicciolendo se serve."""

    def __init__(self, doc, famiglia):
        import modifica
        self.modifica, self.font, self.famiglia, self.ridotti = modifica, modifica._Caratteri(doc), famiglia, []

    def scegli(self, c, testo):
        fam = str(c.get("font") or "helv")
        if fam.startswith("orig:"):
            fam = "helv"
        scelto = self.famiglia or CARATTERI.get(fam, "Arial")
        lettere = {ch for ch in testo if not ch.isspace()}
        for nome in (scelto, RIMEDIO.get(fam, "helv"), "Segoe UI", "Arial"):
            f = self.font.famiglia(nome, c.get("grassetto"), c.get("corsivo"))
            mancano = {ch for ch in lettere if not f.has_glyph(ord(ch))}
            if not mancano:
                return f
        raise ValueError(f"In «{c['nome']}» c'è un segno che non so scrivere: {' '.join(sorted(mancano))}")

    def _metti(self, p, c, f, dim, pezzi):
        import pymupdf
        tw = pymupdf.TextWriter(p.rect)
        for x, y, t in pezzi:
            if t:
                tw.append((x, y), t, font=f, fontsize=dim)
        col = c.get("colore") if re.fullmatch("#[0-9a-fA-F]{6}", str(c.get("colore"))) else "#000000"
        if any(t for _, _, t in pezzi):
            tw.write_text(p, color=tuple(int(col[k:k + 2], 16) / 255 for k in (1, 3, 5)))

    def riga(self, p, c, testo, r=None):
        import pymupdf
        testo = " ".join(testo.split())
        x0, y0, x1, y1 = r or c["rect"]
        L, H, f = x1 - x0 - 4, y1 - y0, self.scegli(c, testo)
        dim = float(c.get("dim") or 0) or max(4, min(12, H * .7))
        largo = f.text_length(testo, dim)
        if largo > L:
            nuova = dim * L / largo * .999
            if nuova < max(3, dim * MINIMO):
                raise ValueError(f"«{testo}» è troppo lungo per «{c['nome']}»: allarga il campo o riduci il carattere.")
            if c.get("dim"):
                self.ridotti.append(c["nome"])
            dim = nuova
        x = x0 + 2 + (L - f.text_length(testo, dim)) * int(c.get("allinea") or 0) / 2
        self._metti(p, c, f, dim, [(x, y0 + H / 2 + .34 * dim, testo)])

    def piu_righe(self, p, c, testo):
        import moduli
        c = moduli._riquadro_in_righe({**c, "valore": "", "xref": None, "membri": None})
        f = self.scegli(c, testo)
        x0, y0, x1, y1 = c["rect"]
        L, piena = x1 - x0 - (6 if c["tipo"] == "paragrafo" else 4), float(c.get("dim") or 11)
        dim = piena
        while True:
            if c["tipo"] == "paragrafo":                 # stesse righe che userebbe il modulo
                centri = [(r[1] + r[3]) / 2 for r in moduli.righe_paragrafo(c)]
            else:
                passo = float(c.get("interlinea") or dim * 1.2)
                quante = int(c.get("righeLibere") or 0) or max(1, int((y1 - y0 + .5) / passo))
                inizio = ((y1 - y0 - quante * passo) / 2 if c.get("righeLibere") else 0) + float(c.get("scarto") or 0)
                centri = [y0 + inizio + (i + .5) * passo for i in range(quante)]
            righe = self._dividi(f, dim, L, testo)
            if righe and len(righe) <= len(centri):
                break
            dim *= .96
            if dim < max(3, piena * MINIMO):
                raise ValueError(f"Il testo è troppo lungo per «{c['nome']}»: ingrandisci il riquadro o riduci il carattere.")
        if dim < piena:
            self.ridotti.append(c["nome"])
        self._metti(p, c, f, dim, [(x0 + (x1 - x0 - L) / 2 + (L - f.text_length(t, dim)) * int(c.get("allinea") or 0) / 2, y + .34 * dim, t)
                                   for t, y in zip(righe, centri)])

    @staticmethod
    def _dividi(f, dim, largo, testo):
        """None se una parola da sola non ci sta."""
        fuori = []
        for par in testo.split("\n"):
            r = ""
            for parola in par.split():
                if f.text_length(parola, dim) > largo:
                    return None
                prova = f"{r} {parola}".strip()
                if f.text_length(prova, dim) > largo:
                    fuori.append(r)
                    r = parola
                else:
                    r = prova
            fuori.append(r)
        return fuori

    def caselle(self, p, c, testo):
        import pymupdf
        n = int(c.get("maxlen") or 0)
        testo = " ".join(testo.split())
        if n < 1 or len(testo) > n:
            raise ValueError(f"«{testo}» ha {len(testo)} caratteri, ma «{c['nome']}» ha {n} caselle.")
        x0, y0, x1, y1 = c["rect"]
        cella, H, f = (x1 - x0) / n, y1 - y0, self.scegli(c, testo)
        grigio = {"color": (.25, .28, .36), "width": .6}
        p.draw_rect(pymupdf.Rect(x0 + .3, y0 + .3, x1 - .3, y1 - .3), **grigio)
        for i in range(1, n):
            p.draw_line((x0 + i * cella, y0), (x0 + i * cella, y1), **grigio)
        dim = float(c.get("dim") or 0) or min(H * .7, cella * .85)
        larghe = max((f.text_length(ch, dim) for ch in testo), default=0)
        dim *= min(1, cella / larghe if larghe else 1, H / dim)
        da = int((n - len(testo)) * int(c.get("allinea") or 0) / 2)
        self._metti(p, c, f, dim, [(x0 + (i + .5) * cella - f.text_length(ch, dim) / 2, y0 + H / 2 + .34 * dim, ch)
                                   for i, ch in enumerate(testo, da) if ch != " "])

    @staticmethod
    def spunta(p, c, si):
        import pymupdf
        r = pymupdf.Rect(c["rect"])
        lato = max(1., min(r.width, r.height))
        q = lambda x, y: (r.x0 + r.width / 2 + (x - .5) * lato, r.y0 + r.height / 2 + (.5 - y) * lato)   # noqa: E731
        if c.get("bordo") is not False:
            t = min(.8, lato / 10)
            p.draw_rect(pymupdf.Rect(*q(0, 1), *q(1, 0)) + (t / 2, t / 2, -t / 2, -t / 2), color=(0, 0, 0), width=t)
        if si and c.get("segno") == "x":
            p.draw_line(q(.2, .2), q(.8, .8), width=lato * .11, lineCap=1)
            p.draw_line(q(.2, .8), q(.8, .2), width=lato * .11, lineCap=1)
        elif si:
            p.draw_polyline([q(.18, .51), q(.42, .25), q(.83, .78)], width=lato * .12, lineCap=1, lineJoin=1)

    @staticmethod
    def radio(p, c, si):
        import pymupdf
        r = pymupdf.Rect(c["rect"])
        centro, raggio = (r.tl + r.br) / 2, min(r.width, r.height) / 2
        p.draw_circle(centro, raggio * .9, color=(0, 0, 0), width=raggio * .1)
        if si:
            p.draw_circle(centro, raggio * .5, color=None, fill=(0, 0, 0))

    def scrivi(self, p, c, testo):
        import moduli
        import pymupdf
        if c["tipo"] == "testo":
            # nei campi con un formato (numero, euro...) il testo si vede come nel modulo
            moduli._controlla_iniziale({**c, "valore": testo})
            testo = moduli._valore_formattato({**c, "valore": testo})
            self.riga(p, c, testo)
        elif c["tipo"] in ("riquadro", "paragrafo"):
            self.piu_righe(p, c, testo)
        elif c["tipo"] == "caselle":
            self.caselle(p, c, testo)
        elif c["tipo"] in ("menu", "lista"):
            p.draw_rect(pymupdf.Rect(c["rect"]), color=(.3, .35, .45), width=.6)
            self.riga(p, {"dim": 11, **c}, testo)


def _nome_file(testo, usati):
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", testo)
    n = re.sub(r"\s+", " ", n).strip(" .")[:120].strip(" .") or "documento"
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", n):
        n = "_" + n
    nome, k = n, 2
    while nome.lower() in usati:
        nome, k = f"{n} ({k})", k + 1
    usati.add(nome.lower())
    return nome + ".pdf"


# ---------------------------------------------------------------- PDF sciolti in una cartella

DOVE = {"download": "{374DE290-123F-4565-9164-39C4925E467B}", "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
        "documenti": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}"}
ultima_cartella = None                                   # l'unica che la pagina puo' far aprire


def _posto(dove):
    """Download, Desktop o Documenti: chiesti a Windows, perche' possono essere stati spostati (OneDrive, altro disco)."""
    if dove not in DOVE:
        raise ValueError("Scegli dove salvare: Download, Desktop o Documenti.")
    prova = os.environ.get("ANONIMIZZATORE_USCITA")      # solo per i test
    if prova:
        return Path(prova)
    posto = Path.home() / {"download": "Downloads", "desktop": "Desktop", "documenti": "Documents"}[dove]
    if os.name == "nt":
        import ctypes
        import uuid
        guid, testo = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(DOVE[dove]).bytes_le), ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(testo)) == 0:
            posto = Path(testo.value)
        ctypes.windll.ole32.CoTaskMemFree(testo)
    if not posto.is_dir():
        raise ValueError(f"Non trovo la cartella {dove.capitalize()}: scegline un'altra.")
    return posto


def _cartella_nuova(dove, nome):
    """Sempre una cartella nuova: non mescolo e non sovrascrivo niente."""
    posto, nome = _posto(dove), _nome_file(nome[:60], set())[:-4]
    for k in range(1, 1000):
        c = posto / (nome if k == 1 else f"{nome} ({k})")
        try:
            c.mkdir()
            return c
        except FileExistsError:
            continue
        except OSError:
            break
    raise ValueError(f"Non riesco a scrivere in {dove.capitalize()}: scegli un altro posto.")


def apri_cartella():
    if not ultima_cartella or not ultima_cartella.is_dir():
        raise ValueError("La cartella non c'è più.")
    if os.environ.get("ANONIMIZZATORE_USCITA") is None:
        os.startfile(ultima_cartella)


def crea(id_, r):
    import modifica
    with modifica._blocco_pdf:                           # un lavoro alla volta sul motore PDF
        if r.get("uscita") != "cartella":
            return _crea(id_, r)
        global ultima_cartella
        base = re.sub("_compilabile$", "", (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0])
        c = _cartella_nuova(r.get("dove"), (base or "documento") + " compilati")
        try:
            esito = _crea(id_, r, c)
        except BaseException as e:                       # o tutti o nessuno: niente cartelle a meta'
            shutil.rmtree(c, ignore_errors=True)
            if isinstance(e, OSError):
                raise ValueError("Non riesco a scrivere i PDF: controlla lo spazio sul disco o scegli un altro posto.") from e
            raise
        ultima_cartella = c
        return esito


def _crea(id_, r, cartella=None):
    """r: campi, firme, abbina {uid: «Colonna»}, gruppi {gruppo: «Colonna»}, colonne, righe, nomi, uscita (cartella | zip | unico | prova),
    compilabile, carattere. Restituisce (dati, info, estensione, tipo)."""
    import copy
    import modifica
    import moduli
    import pymupdf
    import salva_pdf
    campi = copy.deepcopy(r.get("campi") or [])
    colonne, righe = [str(x) for x in r.get("colonne") or []], r.get("righe") or []
    uscita, base_nome = r.get("uscita") or "zip", (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0] or "documento"
    if not righe:
        raise ValueError("Scegli almeno una riga dell'elenco.")
    if len(righe) > MAX_RIGHE:
        raise ValueError(f"Al massimo {MAX_RIGHE} righe per volta.")
    compilabile = bool(r.get("compilabile")) and uscita != "unico"

    # --- chi riceve cosa: i campi ripetuti su piu' pagine seguono il primo
    modelli = {str(k): str(v) for k, v in (r.get("abbina") or {}).items() if str(v).strip()}
    gruppi = {str(k): str(v) for k, v in (r.get("gruppi") or {}).items() if str(v).strip()}
    legami = {c["legame"]: modelli[str(c.get("uid"))] for c in campi if c.get("legame") and str(c.get("uid")) in modelli}
    scritti = []
    for c in campi:
        m = gruppi.get(str(c.get("gruppo"))) if c["tipo"] == "radio" else modelli.get(str(c.get("uid"))) or legami.get(c.get("legame"))
        if m and c["tipo"] in TIPI and not c.get("fisso") and not c.get("calcolo"):
            scritti.append((c, m))
    if not scritti:
        raise ValueError("Scegli almeno una colonna da scrivere in un campo.")
    toccati = {c["uid"] for c, _ in scritti}
    calcolati = [c for c in campi if c.get("calcolo")]
    if compilabile:
        dipende = set(toccati)
        for _ in calcolati:
            dipende |= {c["uid"] for c in calcolati if dipende & set(c["calcolo"].get("fonti") or [])}
        if dipende - toccati:
            raise ValueError("Ci sono calcoli che usano i dati dell'elenco: togli la spunta «Lascia compilabili gli altri campi».")
        calcolati = []
    fuori = toccati | {c["uid"] for c in calcolati}

    # --- il PDF di base, uguale per tutti
    base = moduli.crea(id_, [copy.deepcopy(c) for c in campi if c.get("uid") not in fuori], r.get("firme") or {})[0]
    with pymupdf.open(stream=base, filetype="pdf") as d:
        if not compilabile:
            d.bake()
        rotazioni = [p.rotation for p in d]
        for p in d:
            p.set_rotation(0)
            if not p.is_wrapped:
                p.wrap_contents()
        base = d.tobytes(garbage=1)
        primi = d.xref_length() if uscita != "unico" else 1
    quante = len(rotazioni)

    def scrivi(doc, penna, riga, da):
        valori = {c["uid"]: _sostituisci(m, riga) for c, m in scritti}
        for c, _ in scritti:
            if not 0 <= int(c["pagina"]) < quante:
                continue
            p, v = doc[da + int(c["pagina"])], valori[c["uid"]]
            if c["tipo"] == "spunta":
                penna.spunta(p, c, v.lower() in VERI)
            elif c["tipo"] == "radio":
                penna.radio(p, c, v.lower() == str(c.get("nome") or "").strip().lower())
            elif v or c["tipo"] in ("caselle", "menu", "lista"):
                penna.scrivi(p, c, v)
        if calcolati:
            copie = [{**c, "calcolo": c.get("calcolo") and dict(c["calcolo"]), "valore": valori.get(c["uid"], c.get("valore"))} for c in campi]
            ordinati, per_uid = moduli._ordine_calcoli(copie)
            moduli._calcola_iniziali(ordinati, per_uid)
            for c in ordinati:
                if str(c.get("valore") or "") and 0 <= int(c["pagina"]) < quante:
                    penna.scrivi(doc[da + int(c["pagina"])], c, str(c["valore"]))
        return [c["nome"] for c, _ in scritti if c["tipo"] not in ("spunta", "radio") and not valori[c["uid"]]]

    def finisci(doc):
        for i, p in enumerate(doc):
            p.set_rotation(rotazioni[i % quante])
        doc = modifica._riduci_caratteri(doc)
        modifica._spazi_veri(doc, primi)
        return salva_pdf.salva(doc)

    ridotti, vuoti, usati, uno = [], [], set(), None
    modello_nome = str(r.get("nomi") or "").strip() or base_nome
    buf = io.BytesIO()
    if uscita == "unico":
        uno, origine = pymupdf.open(), pymupdf.open(stream=base, filetype="pdf")
        for _ in righe:
            uno.insert_pdf(origine)                      # le immagini di sfondo restano in una copia sola
        primi = uno.xref_length()
        penna = _Penna(uno, r.get("carattere"))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, valori in enumerate(righe, 1):
            riga = dict(zip(colonne, [unicodedata.normalize("NFC", str(v)) for v in valori] + [""] * len(colonne)))
            chi = _sostituisci(modello_nome, riga) if "«" in modello_nome else next((v for v in riga.values() if v), "")
            doc = uno or pymupdf.open(stream=base, filetype="pdf")
            if not uno:
                penna = _Penna(doc, r.get("carattere"))
            prima = len(penna.ridotti)
            try:
                mancano = scrivi(doc, penna, riga, (n - 1) * quante if uno else 0)
            except ValueError as e:
                raise ValueError(f"Riga {n} ({chi}): {e}" if chi else f"Riga {n}: {e}")
            if len(penna.ridotti) > prima:
                ridotti.append(chi)
            if mancano:
                vuoti.append(chi)
            if uno:
                continue
            dati = finisci(doc)
            doc.close()
            if uscita == "prova":
                return dati, {"ridotti": ridotti, "vuoti": vuoti}, base_nome + "_prova.pdf", "application/pdf"
            nome = _nome_file(_sostituisci(modello_nome, riga), usati)
            if cartella:
                (cartella / nome).write_bytes(dati)
            else:
                z.writestr(nome, dati)
    info = {"quanti": len(righe), "ridotti": ridotti[:5], "n_ridotti": len(ridotti), "vuoti": vuoti[:5], "n_vuoti": len(vuoti)}
    if cartella:
        return None, {**info, "cartella": str(cartella), "nome": cartella.name}, None, None
    if uno:
        return finisci(uno), info, base_nome + "_tutti.pdf", "application/pdf"
    return buf.getvalue(), info, base_nome + "_compilati.zip", "application/zip"
