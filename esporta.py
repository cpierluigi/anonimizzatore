"""Da PDF a Word (.docx) e a Excel (.xlsx), tutto in locale e senza librerie in piu'.

Come funziona: leggo ogni pagina una volta sola (`_leggi`) e ne ricavo
  - i pezzi di testo, con carattere, dimensione, colore e posizione;
  - le tabelle, dalle linee disegnate (celle unite, bordi e sfondi compresi);
  - tutto il resto (foto, loghi, disegni, testo storto) come figure.
Word: paragrafi veri con rientri e interlinea del PDF, tabelle vere, colonne affiancate in una tabella senza bordi,
figure ancorate nel punto in cui erano. Excel: le colonne del foglio sono quelle delle tabelle, i numeri sono numeri.
Le pagine scansionate si leggono con l'OCR: li' le tabelle non si riconoscono.
"""
import io
import re
import zipfile
from datetime import date
from statistics import median
from xml.sax.saxutils import escape

PUNTI = re.compile(r"^([•●○◦▪■□▫–—\-*·‣✓✔➢➤o§]|\d{1,3}[.)]|[a-zA-Z][.)]|\(\w{1,3}\))$")
SIMBOLI = {"\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "➢", "\uf0fc": "✓", "\uf076": "❖", "\uf0a8": "□", "\uf06f": "□", "\uf0fe": "☒", "\uf02d": "-", "\xa0": " ", "\xad": "-"}
NOMI = {"helv": "Arial", "tiro": "Times New Roman", "cour": "Courier New"}


# ---------------------------------------------------------------- lettura della pagina

class _Pezzo:
    """Testo sulla stessa riga, senza grandi vuoti in mezzo."""
    __slots__ = ("x0", "x1", "base", "dim", "parti", "dir")

    def __init__(self, x0, x1, base, dim, parti, dir_=0):
        self.x0, self.x1, self.base, self.dim, self.parti, self.dir = x0, x1, base, dim, parti, dir_

    alto = property(lambda s: s.base - .8 * s.dim)
    basso = property(lambda s: s.base + .22 * s.dim)
    testo = property(lambda s: "".join(t for t, _ in s.parti))


class _Tabella:
    def __init__(self, xs, ys, celle, libera=False):
        self.libera = libera                                     # senza linee verticali
        self.xs, self.ys, self.celle = xs, ys, celle          # celle: {(r0, c0, r1, c1): dati}
        self.x0, self.x1, self.alto, self.basso = xs[0], xs[-1], ys[0], ys[-1]


def _stile(s, vicino):
    nome = re.sub(r"^[A-Z]{6}\+", "", s["font"])
    return (vicino(nome, s["flags"]), round(s["size"] * 2) / 2, s["color"],
            bool(s["flags"] & 16 or re.search("bold|black|heavy", nome, re.I)),
            bool(s["flags"] & 2 or re.search("italic|oblique", nome, re.I)), False, 0)       # ..., sottolineato, apice/pedice


def _pezzi(p, verticali, vicino, tp=None, invisibile=False):
    """Le righe di testo, spezzate dove c'e' un vuoto grande o una linea verticale di una tabella."""
    import pymupdf
    uscita = []
    f = pymupdf.TEXT_PRESERVE_WHITESPACE
    dati = p.get_text("rawdict", textpage=tp) if tp else p.get_text("rawdict", flags=f)
    for b in dati["blocks"]:
        for riga in b.get("lines", []):
            dx, dy = riga["dir"]
            giro = 0 if abs(dx - 1) < .02 else 90 if abs(dy + 1) < .02 else 270 if abs(dy - 1) < .02 else None
            if giro is None:
                continue                                         # testo storto: resta nella figura
            car = []
            for s in riga["spans"]:
                visibile = s.get("alpha", 255) != 0 and s.get("char_flags", 16) & 48
                if tp is None and bool(visibile) == invisibile:
                    continue
                st = _stile(s, vicino)
                for c in s["chars"]:
                    l = SIMBOLI.get(c["c"], c["c"])              # i simboli speciali diventano caratteri normali
                    st1 = ("Arial", *st[1:]) if l != c["c"] and l not in " -" or l in "•▪" and st[0].startswith("Symbol") else st
                    car.append((l, c["bbox"], c["origin"], st1, s["size"], bool(s["flags"] & 1)))
            pieni = [c for c in car if c[0].strip()]
            if not pieni:
                continue
            if giro:
                xs = [c[1] for c in pieni]
                r = (min(x[0] for x in xs), min(x[1] for x in xs), max(x[2] for x in xs), max(x[3] for x in xs))
                testo = "".join(c[0] for c in car).strip()
                q = _Pezzo(r[0], r[2], r[3], pieni[0][4], [(testo, pieni[0][3])], giro)
                q.parti.append(("", r))
                uscita.append(q)
                continue
            incerto = tp is not None or invisibile                 # testo dell'OCR: le misure delle parole ballano
            dim = median(c[4] for c in pieni) if incerto else max(c[4] for c in pieni)
            base = median(c[2][1] for c in pieni if incerto or c[4] > dim - .6)
            gruppo, prima = [], None

            def chiudi():
                while gruppo and not gruppo[-1][0].strip():
                    gruppo.pop()
                if not gruppo:
                    return
                parti = []
                for c, _, o, st, z, _ in gruppo:
                    if not incerto and z < dim * .8 and abs(o[1] - base) > .08 * dim:          # apici e pedici: piccoli e fuori dalla riga
                        st = (st[0], round(dim * 2) / 2, *st[2:6], 1 if o[1] < base else -1)
                    if not c.strip() and parti:
                        st = parti[-1][1]
                    if parti and parti[-1][1] == st:
                        parti[-1][0] += c
                    else:
                        parti.append([c, st])
                uscita.append(_Pezzo(gruppo[0][1][0], gruppo[-1][1][2], base, max(c[4] for c in gruppo), [tuple(x) for x in parti]))
                gruppo.clear()
            for c in car:
                if not c[0].strip():
                    if gruppo:
                        gruppo.append(c)
                    continue
                if prima:
                    a, z = prima[1][2], c[1][0]
                    centro, centro1 = (prima[1][0] + a) / 2, (z + c[1][2]) / 2
                    if z - a > 1.25 * dim or z < prima[1][0] - dim or any(centro < x < centro1 and y0 < base - .3 * dim < y1 for x, y0, y1 in verticali):
                        chiudi()
                    elif gruppo and gruppo[-1][0].strip() and z - a > .2 * dim:
                        gruppo.append((" ", (a, c[1][1], z, c[1][3]), c[2], c[3], c[4], False))
                gruppo.append(c)
                prima = c
            chiudi()
    return _giustificate(uscita)


def _giustificate(pezzi):
    """Una riga giustificata con poche parole ha vuoti larghi: se comincia e finisce come la riga vicina e' una riga sola."""
    intere = [z for z in pezzi if not z.dir and len(z.testo.split()) > 2 and z.x1 - z.x0 > 8 * z.dim]
    via = set()
    for m in intere:
        riga = sorted((z for z in pezzi if not z.dir and id(z) not in via and 0 < abs(z.base - m.base) < 2.6 * m.dim
                       and abs(z.dim - m.dim) < .6 and m.x0 - 1.5 < z.x0 and z.x1 < m.x1 + 1.5), key=lambda z: (round(z.base), z.x0))
        for base in {round(z.base) for z in riga}:
            g = [z for z in riga if round(z.base) == base]
            vuoti = [b.x0 - a.x1 for a, b in zip(g, g[1:])]
            if vuoti and abs(g[0].x0 - m.x0) < 1.5 and abs(g[-1].x1 - m.x1) < 1.5 and max(vuoti) < 1.6 * min(vuoti) + 1:
                for z in g[1:]:
                    g[0].parti += [(" ", g[0].parti[-1][1])] + z.parti
                    g[0].x1 = z.x1
                    via.add(id(z))
    return [z for z in pezzi if id(z) not in via]


def _linee(p):
    """Linee orizzontali e verticali disegnate (anche come rettangoli sottilissimi) e zone colorate."""
    H, V, pieni = [], [], []
    for d in p.get_drawings():
        col, pieno = d.get("color"), d.get("fill")
        spesso = d.get("width") or .5
        for it in d["items"]:
            if it[0] == "l" and col is not None:
                a, b = it[1], it[2]
                if abs(a.y - b.y) < .6 and abs(a.x - b.x) > 2:
                    H.append((a.y, min(a.x, b.x), max(a.x, b.x), spesso, col))
                elif abs(a.x - b.x) < .6 and abs(a.y - b.y) > 2:
                    V.append((a.x, min(a.y, b.y), max(a.y, b.y), spesso, col))
            elif it[0] in ("re", "qu"):
                r = it[1] if it[0] == "re" else it[1].rect
                r = (min(r.x0, r.x1), min(r.y0, r.y1), max(r.x0, r.x1), max(r.y0, r.y1))
                w, h = r[2] - r[0], r[3] - r[1]
                if pieno is not None:
                    if h <= 2.2 and w > h:
                        H.append(((r[1] + r[3]) / 2, r[0], r[2], max(h, .25), pieno))
                    elif w <= 2.2 and h > w:
                        V.append(((r[0] + r[2]) / 2, r[1], r[3], max(w, .25), pieno))
                    else:
                        pieni.append((r, pieno))
                if col is not None and w > 2 and h > 2:
                    H += [(r[1], r[0], r[2], spesso, col), (r[3], r[0], r[2], spesso, col)]
                    V += [(r[0], r[1], r[3], spesso, col), (r[2], r[1], r[3], spesso, col)]
    return _unisci(H), _unisci(V), pieni


def _unisci(linee):
    """Attacca i pezzetti della stessa linea (le celle la disegnano spesso un tratto alla volta)."""
    uscita = []
    for q, a, b, s, c in sorted(linee, key=lambda x: (round(x[0]), x[1])):
        for u in reversed(uscita[-60:]):
            if abs(u[0] - q) < 1.1 and a <= u[2] + 2.5 and b >= u[1] - 2.5:
                u[1], u[2], u[3] = min(u[1], a), max(u[2], b), max(u[3], s)
                break
        else:
            uscita.append([q, a, b, s, c])
    return uscita


def _gruppi(valori, vicino=2.6):
    uscita = []
    for v in sorted(valori):
        if uscita and v - uscita[-1][-1] < vicino:
            uscita[-1].append(v)
        else:
            uscita.append([v])
    return [sum(g) / len(g) for g in uscita]


def _tabelle(H, V, pieni, pezzi_senza, area):
    """Gruppi di linee che si toccano -> griglia -> celle (unite dove la linea in mezzo manca)."""
    linee = [("h", *h) for h in H] + [("v", *v) for v in V]
    padre = list(range(len(linee)))

    def capo(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    for i, h in enumerate(H):
        for j, v in enumerate(V, len(H)):
            if h[1] - 2.5 <= v[0] <= h[2] + 2.5 and v[1] - 2.5 <= h[0] <= v[2] + 2.5:
                padre[capo(i)] = capo(j)
    insiemi = {}
    for i in range(len(linee)):
        insiemi.setdefault(capo(i), []).append(linee[i])
    tabelle, sole = [], []
    for g in insiemi.values():
        hh, vv = [x[1:] for x in g if x[0] == "h"], [x[1:] for x in g if x[0] == "v"]
        if not vv:
            sole += hh
            continue
        xs, ys = _gruppi([v[0] for v in vv]), _gruppi([h[0] for h in hh])
        if len(xs) >= 2 and len(ys) >= 2 and (len(xs) - 1) * (len(ys) - 1) >= 2 and (len(xs) - 1) * (len(ys) - 1) <= 20000:
            t = _griglia(xs, ys, hh, vv, pieni, area)
            if t:
                tabelle.append(t)
    # tabelle con le sole righe orizzontali: le colonne si ricavano dai vuoti tra i testi
    sole.sort()
    while sole:
        h = sole.pop(0)
        g = [h] + [x for x in sole if abs(x[1] - h[1]) < 4 and abs(x[2] - h[2]) < 4]
        if len(g) < 3 or h[2] - h[1] < 80 or any(t.alto < g[-1][0] and h[0] < t.basso and t.x0 < h[2] and h[1] < t.x1 for t in tabelle):
            continue
        dentro = [z for z in pezzi_senza if not z.dir and h[1] - 2 <= z.x0 and z.x1 <= h[2] + 2 and h[0] < z.base < g[-1][0] + 1]
        occupati = []
        for a, b in sorted((z.x0, z.x1) for z in dentro):
            if occupati and a < occupati[-1][1] + 4:
                occupati[-1][1] = max(occupati[-1][1], b)
            else:
                occupati.append([a, b])
        if len(occupati) < 2 or len(dentro) < 2 * len(occupati):
            continue
        xs = [h[1]] + [(a[1] + b[0]) / 2 for a, b in zip(occupati, occupati[1:])] + [h[2]]
        t = _griglia(xs, _gruppi([x[0] for x in g]), g, [], pieni, area, tutte=True)
        if t:
            tabelle.append(t)
            sole = [x for x in sole if x not in g]
    tabelle.sort(key=lambda t: -(t.x1 - t.x0) * (t.basso - t.alto))
    buone = []
    for t in tabelle:                                            # una griglia dentro un'altra: tengo quella grande
        if not any(b.x0 - 2 < t.x0 and t.x1 < b.x1 + 2 and b.alto - 2 < t.alto and t.basso < b.basso + 2 for b in buone):
            buone.append(t)
    return buone


def _griglia(xs, ys, hh, vv, pieni, area, tutte=False):
    def lato(linee, q, a, b):
        coperto, trovata = 0, None
        for l in linee:
            if abs(l[0] - q) < 2.6:
                c = min(b, l[2]) - max(a, l[1])
                if c > 0:
                    coperto += c
                    trovata = l if trovata is None or l[3] > trovata[3] else trovata
        return (round(trovata[3], 2), _esa(trovata[4])) if trovata and coperto >= .55 * (b - a) else None
    R, C = len(ys) - 1, len(xs) - 1
    su = [[lato(hh, ys[r], xs[c], xs[c + 1]) for c in range(C)] for r in range(R + 1)]
    sx = [[lato(vv, xs[c], ys[r], ys[r + 1]) for c in range(C + 1)] for r in range(R)]
    padre = {(r, c): (r, c) for r in range(R) for c in range(C)}

    def capo(k):
        while padre[k] != k:
            k = padre[k]
        return k
    for r in range(R):
        for c in range(C):
            if c + 1 < C and not sx[r][c + 1] and not tutte:
                padre[capo((r, c + 1))] = capo((r, c))
            if r + 1 < R and not su[r + 1][c]:
                padre[capo((r + 1, c))] = capo((r, c))
    insiemi = {}
    for k in padre:
        insiemi.setdefault(capo(k), []).append(k)
    celle = {}
    for g in insiemi.values():
        r0, r1 = min(k[0] for k in g), max(k[0] for k in g)
        c0, c1 = min(k[1] for k in g), max(k[1] for k in g)
        intere = [(r0, c0, r1, c1)] if len(g) == (r1 - r0 + 1) * (c1 - c0 + 1) else [(r, c, r, c) for r, c in g]
        for q in intere:
            celle[q] = {"su": su[q[0]][q[1]], "giu": su[q[2] + 1][q[1]], "sx": sx[q[0]][q[1]], "dx": sx[q[0]][q[3] + 1], "fondo": None, "pezzi": []}
    if len(celle) < 2:
        return None
    for (r0, c0, r1, c1), d in celle.items():
        x, y, piccolo = (xs[c0] + xs[c1 + 1]) / 2, (ys[r0] + ys[r1 + 1]) / 2, (xs[c1 + 1] - xs[c0]) * (ys[r1 + 1] - ys[r0])
        for r, col in pieni:
            if r[0] < x < r[2] and r[1] < y < r[3] and (r[2] - r[0]) * (r[3] - r[1]) < .85 * area and (r[2] - r[0]) * (r[3] - r[1]) > .25 * piccolo:
                d["fondo"] = _esa(col)
        if d["fondo"] == "FFFFFF":
            d["fondo"] = None
    return _Tabella(xs, ys, celle, tutte)


def _esa(c):
    c = tuple(c) if isinstance(c, (tuple, list)) else (c,)
    if len(c) == 1:
        c *= 3
    if len(c) == 4:
        c = tuple((1 - x) * (1 - c[3]) for x in c[:3])
    return "".join(f"{round(max(0, min(1, x)) * 255):02X}" for x in c[:3])


def _linee_foto(pix, scala):
    """Le linee di una tabella fotografata: file lunghe di punti scuri, sottili. Restituisce anche l'immagine senza linee,
    perche' l'OCR salta spesso le righe chiuse tra i bordi."""
    from PIL import Image, ImageDraw
    foto = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    scuro = foto.point(lambda v: 1 if v < 140 else 0)
    pulita, via = foto.copy(), []
    uscita = []
    for girata, minima in ((False, 30), (True, 24)):
        im = scuro.transpose(Image.Transpose.TRANSPOSE) if girata else scuro
        w, h, dati = im.width, im.height, im.tobytes()
        lontano, trovate = max(3, round(2.2 * scala)), []
        for y in range(h):
            for m in re.finditer(rb"\x01{%d,}" % round(minima * scala), dati[y * w:(y + 1) * w]):
                a, b = m.span()
                prove = [a + (b - a) * k // 10 for k in (1, 3, 5, 7, 9)]
                if all(sum(not (0 <= yy < h and dati[yy * w + x]) for x in prove) >= 3 for yy in (y - lontano, y + lontano)):
                    trovate.append((y / scala, a / scala, b / scala, .5, (0, 0, 0)))
                    via.append((y - 1, a - 2, y + 1, b + 2) if girata else (a - 2, y - 1, b + 2, y + 1))
            if len(trovate) > 20000:
                trovate = []                                     # una foto o un disegno fitto, non una tabella
                break
        uscita.append([l for l in _unisci(trovate)])
    d = ImageDraw.Draw(pulita)
    for r in via:
        d.rectangle(r, fill=255)
    return uscita[0], uscita[1], pulita


def _scansione(p, vicino):
    """Testo e linee di una pagina fotografata: il testo dell'OCR gia' nel file, oppure quello letto adesso."""
    import pymupdf
    import documenti
    scala = min(300 / 72, 5000 / max(p.rect.width, p.rect.height))
    pix = p.get_pixmap(matrix=pymupdf.Matrix(scala, scala), colorspace=pymupdf.csGRAY)
    H, V, pulita = _linee_foto(pix, scala)
    vert = [(v[0], v[1], v[2]) for v in V]
    pezzi = _pezzi(p, vert, vicino, invisibile=True)
    if len(pezzi) < 3 and documenti._ocr_pronto():
        buf = io.BytesIO()
        pulita.save(buf, "PNG")
        d = pymupdf.open()
        q = d.new_page(width=p.rect.width, height=p.rect.height)
        q.insert_image(q.rect, stream=buf.getvalue())
        pezzi = None
        if documenti._motore_nuovo():
            try:
                with documenti.lettore.pagina_scritta(q) as scritta:
                    s = scritta[0]
                    pezzi = _pezzi(s, vert, vicino, s.get_textpage(flags=pymupdf.TEXT_PRESERVE_WHITESPACE))
            except Exception:
                pezzi = None                                     # ci prova Tesseract
        if pezzi is None:
            tp = q.get_textpage_ocr(language=documenti._lingue(), dpi=300, full=True, tessdata=str(documenti.TESSDATA))
            pezzi = _pezzi(q, vert, vicino, tp)
    for z in pezzi:                                              # una «I» da sola l'OCR la legge spesso come una riga verticale
        if z.testo.strip() == "|" and any(q is not z and abs(q.base - z.base) < .5 * q.dim and min(abs(q.x0 - z.x1), abs(z.x0 - q.x1)) < 1.5 * q.dim for q in pezzi):
            z.parti = [("I", z.parti[0][1])]
    pezzi = [z for z in pezzi if not z.dir and not re.fullmatch(r"[\s|\[\]_—=~\\/'`.,]*", z.testo)]
    # la dimensione giusta e' quella che fa tornare la larghezza delle righe
    f = pymupdf.Font("helv")
    misura = {id(z): (z.x1 - z.x0) / max(.1, f.text_length(z.testo, 1)) for z in pezzi}
    lunghe = [misura[id(z)] for z in pezzi if len(z.testo) > 18] or list(misura.values()) or [11]
    corpo = min(40, max(5, median(lunghe)))
    for z in pezzi:
        k = misura[id(z)]
        z.dim = corpo if len(z.testo) < 4 or .78 < k / corpo < 1.28 else min(60, max(5, k))
        z.parti = [(z.testo, ("Arial", max(5, round(z.dim * 2) / 2), 0, False, False, False, 0))]
    uniti = []
    for r in _righe(pezzi):
        for k, z in enumerate(r):
            if k and z.x0 - uniti[-1].x1 < 1.1 * corpo and not any(uniti[-1].x1 - 2 < x < z.x0 + 2 and a < z.base - 2 < b for x, a, b in vert):
                u = uniti[-1]
                u.parti, u.x1 = [(u.testo + " " + z.testo, u.parti[0][1])], z.x1
            else:
                uniti.append(z)
    for r in _righe(uniti):                                      # il pallino degli elenchi l'OCR lo legge «e», «©», «°»…
        if len(r) > 1 and r[0].testo.strip() in ("e", "©", "°", "«", "*", "®", "¢", "o") and r[1].x0 - r[0].x1 < 4 * corpo:
            r[0].parti = [("•", r[0].parti[0][1])]
    return _giustificate(uniti), H, V


def _allinea(t):
    """Tabella senza linee verticali: se una colonna e' a sinistra, al centro o a destra lo dicono i testi stessi."""
    colonne = {}
    for (_, c0, _, c1), d in t.celle.items():
        if c0 == c1 and d["pezzi"]:
            colonne.setdefault(c0, []).append(d)
    for dd in colonne.values():
        a, b = [min(z.x0 for z in d["pezzi"]) for d in dd], [max(z.x1 for z in d["pezzi"]) for d in dd]
        come = _piu_fermo(a, b)
        for d in dd:
            d["come"] = come


def _piu_fermo(a, b):
    largo = {"left": max(a) - min(a), "right": max(b) - min(b) + .5, "center": max(x + y for x, y in zip(a, b)) / 2 - min(x + y for x, y in zip(a, b)) / 2 + 1}
    altro = min(("right", "center"), key=largo.get)
    return altro if largo[altro] * 2 + 1 < largo["left"] else "left"


def _leggi(doc, n, figure=True, excel=False):
    """Tutto quello che serve di una pagina."""
    import pymupdf
    from modifica import _famiglia
    note = {}

    def vicino(nome, flags):
        k = (nome, flags & 12)
        if k not in note:
            f = _famiglia(nome, flags)
            note[k] = NOMI.get(f, f)
        return note[k]
    p = doc[n]
    if p.rotation:
        import fogli
        p = fogli.raddrizza(p)
    W, H_ = p.rect.width, p.rect.height
    righe_h, righe_v, pieni = _linee(p)
    vert = [(v[0], v[1], v[2]) for v in righe_v]
    pezzi = _pezzi(p, vert, vicino)
    grande = any((r[2] - r[0]) * (r[3] - r[1]) > .6 * W * H_ for r in (i["bbox"] for i in p.get_image_info()))
    scansione = False
    if grande and len(pezzi) < 3:
        scansione = True
        pezzi, righe_h, righe_v = _scansione(p, vicino)
        pieni = []
    tabelle = _tabelle(righe_h, righe_v, pieni, pezzi, W * H_)
    liberi = []
    for z in pezzi:
        x, y = ((z.x0 + z.x1) / 2, z.base - .3 * z.dim) if not z.dir else \
               ((z.parti[1][1][0] + z.parti[1][1][2]) / 2, (z.parti[1][1][1] + z.parti[1][1][3]) / 2)
        for t in tabelle:
            if t.x0 < x < t.x1 and t.alto < y < t.basso:
                for (r0, c0, r1, c1), d in t.celle.items():
                    if t.xs[c0] <= x <= t.xs[c1 + 1] and t.ys[r0] <= y <= t.ys[r1 + 1]:
                        d["pezzi"].append(z)
                        break
                break
        else:
            if not z.dir:
                liberi.append(z)
    for t in tabelle:
        if t.libera:
            _allinea(t)
    # una sottolineatura e' una linea sottile subito sotto le lettere
    sotto = []
    for h in righe_h:
        if h[3] > 1.6 or any(t.alto - 2 < h[0] < t.basso + 2 and t.x0 - 2 < h[1] and h[2] < t.x1 + 2 and any(abs(h[0] - y) < 2 for y in t.ys) for t in tabelle):
            continue
        for z in pezzi:
            if not z.dir and 0 < h[0] - z.base < .28 * z.dim and h[1] > z.x0 - 2 and h[2] < z.x1 + 2:
                _sottolinea(z, h[1], h[2], p, pymupdf)
                sotto.append(pymupdf.Rect(h[1] - 1, h[0] - 1, h[2] + 1, h[0] + 1))
                break
    foto = []
    if figure and not scansione:
        foto = _figure(doc, n, liberi, tabelle, sotto, excel)
    if scansione and not pezzi:                                  # niente testo: in Word resta almeno la foto della pagina
        foto = [(0, 0, W, H_, p.get_pixmap(dpi=150).tobytes("jpg", jpg_quality=85))]
    return {"n": n, "w": W, "h": H_, "pezzi": liberi, "tabelle": tabelle, "figure": foto, "scansione": scansione}


def _sottolinea(z, a, b, p, pymupdf):
    """Il pezzo si divide dove comincia e finisce la linea: misuro le lettere in proporzione alla larghezza vera."""
    tot = sum(len(t) for t, _ in z.parti) or 1
    larghi = []
    for t, st in z.parti:
        try:
            f = pymupdf.Font("tiro" if st[0] in ("Times New Roman", "Georgia", "Cambria") else "helv", is_bold=st[3])
            larghi.append([max(.1, f.text_length(c, st[1])) for c in t])
        except Exception:
            larghi.append([(z.x1 - z.x0) / tot] * len(t))
    k = (z.x1 - z.x0) / (sum(map(sum, larghi)) or 1)
    x, nuove = z.x0, []
    for (t, st), ll in zip(z.parti, larghi):
        pezzo, stato = "", None
        for c, l in zip(t, ll):
            m = x + l * k / 2
            s = a - .5 <= m <= b + .5
            if stato is not None and s != stato:
                nuove.append((pezzo, (*st[:5], stato or st[5], st[6])))
                pezzo = ""
            pezzo, stato, x = pezzo + c, s, x + l * k
        if pezzo:
            nuove.append((pezzo, (*st[:5], stato or st[5], st[6])))
    # le parole si sottolineano intere: il confine scivola allo spazio piu' vicino
    for i in range(len(nuove) - 1):
        (t1, s1), (t2, s2) = nuove[i], nuove[i + 1]
        if s1[5] != s2[5] and t1 and t2 and t1[-1].isalnum() and t2[0].isalnum():
            c1, c2 = len(t1) - (t1.rfind(" ") + 1), (t2.find(" ") if " " in t2 else len(t2))
            if c1 <= c2 and c1 <= 3:
                nuove[i], nuove[i + 1] = (t1[:-c1], s1), (t1[-c1:] + t2, s2)
            elif c2 <= 3:
                nuove[i], nuove[i + 1] = (t1 + t2[:c2], s1), (t2[c2:], s2)
    z.parti = [q for q in nuove if q[0]]


def _figure(doc, n, liberi, tabelle, sotto, excel=False):
    """Foto, loghi e disegni, ritagliati dalla pagina senza il testo e senza le tabelle."""
    import pymupdf
    d = pymupdf.open()
    d.insert_pdf(doc, from_page=n, to_page=n)
    p = d[0]
    for a in list(p.annots() or []):
        if a.type[0] == pymupdf.PDF_ANNOT_REDACT:
            p.delete_annot(a)
    for z in liberi:
        m = min(.12 * z.dim, (z.x1 - z.x0) / 4)
        p.add_redact_annot(pymupdf.Rect(z.x0 + m, z.base - .30 * z.dim, z.x1 - m, z.base - .22 * z.dim), fill=False, cross_out=False)
    if liberi:
        p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=0, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    zone = [pymupdf.Rect(t.x0 - 2.5, t.alto - 2.5, t.x1 + 2.5, t.basso + 2.5) for t in tabelle] + sotto
    for r in zone:
        p.add_redact_annot(r, fill=False, cross_out=False)
    if zone:
        p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                           text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    rett = [pymupdf.Rect(i["bbox"]) & p.rect for i in p.get_image_info()]
    for q in p.get_drawings():
        r = pymupdf.Rect(q["rect"])
        s = (q.get("width") or 0) / 2 + .3
        r = pymupdf.Rect(min(r.x0, r.x1) - s, min(r.y0, r.y1) - s, max(r.x0, r.x1) + s, max(r.y0, r.y1) + s) & p.rect
        if q.get("fill") and all(v > .995 for v in q["fill"]) and not q.get("color"):
            continue                                             # sfondi bianchi: non si vedono
        rett.append(r)
    rett += [pymupdf.Rect(w.rect) for w in p.widgets() or []] + [pymupdf.Rect(a.rect) & p.rect for a in p.annots() or []]
    storte = [pymupdf.Rect(b[:4]) & p.rect for b in p.get_text("blocks") if b[4].strip()]       # testo storto rimasto
    rett = [r for r in rett + storte if r.width > .4 and r.height > .4]
    if len(rett) > 1500:
        r = pymupdf.Rect(rett[0])
        for x in rett:
            r |= x
        rett = [r]
    cambia = True
    while cambia:                                                # unisco quello che si tocca
        cambia, uniti = False, []
        for r in rett:
            for i, u in enumerate(uniti):
                if r.x0 <= u.x1 + 3 and u.x0 <= r.x1 + 3 and r.y0 <= u.y1 + 3 and u.y0 <= r.y1 + 3:
                    uniti[i] = u | r
                    cambia = True
                    break
            else:
                uniti.append(pymupdf.Rect(r))
        rett = uniti
    uscita = []
    for r in rett:
        z = min(200 / 72, 2400 / max(r.width, r.height))
        dentro = sum(r.x0 < (q.x0 + q.x1) / 2 < r.x1 and r.y0 < q.base - .3 * q.dim < r.y1 for q in liberi) if excel else 0
        if dentro > 3:
            continue                                             # una cornice o uno sfondo: coprirebbe le celle
        pix = (doc[n] if dentro else p).get_pixmap(matrix=pymupdf.Matrix(z, z), clip=r, alpha=not dentro)
        if dentro:                                               # un logo con la scritta sopra: la scritta resta nell'immagine
            uscita.append((r.x0, r.y0, r.x1, r.y1, pix.tobytes("png")))
            continue
        if pix.width < 1 or pix.height < 1 or pix.is_unicolor and pix.samples[-1] == 0:
            continue
        piena = min(pix.samples[3::4]) == 255
        if piena:
            pix = pymupdf.Pixmap(pix, 0)
            if pix.is_unicolor and min(pix.samples[:3]) > 253:
                continue
        dati = pix.tobytes("png")
        if piena and len(dati) > 200_000:
            dati = pix.tobytes("jpg", jpg_quality=88)
        uscita.append((r.x0, r.y0, r.x1, r.y1, dati))
    return uscita


# ---------------------------------------------------------------- dalle righe ai paragrafi

class _Par:
    """Un paragrafo: la prima riga puo' avere tabulazioni (elenchi, voci incolonnate)."""

    def __init__(self, riga):
        self.prima, self.righe = riga, [riga]
        self.basi = [riga[0].base]
        self.dim = max(z.dim for z in riga)
        self.elenco = len(riga) == 2 and PUNTI.match(riga[0].testo.strip()) is not None
        self.sinistra = riga[1].x0 if self.elenco else riga[0].x0
        if not self.elenco:
            m = re.match(r"(\S+)\s", riga[0].testo)
            self.numerato = bool(m and PUNTI.match(m[1]) and m[1] != "o")
        else:
            self.numerato = True


def _righe(pezzi):
    uscita = []
    for z in sorted(pezzi, key=lambda z: (z.base, z.x0)):
        for r in reversed(uscita[-4:]):
            if abs(r[0].base - z.base) < .35 * min(z.dim, r[0].dim) and all(z.x0 >= q.x1 - 1 or z.x1 <= q.x0 + 1 for q in r):
                r.append(z)
                break
        else:
            uscita.append([z])
    for r in uscita:
        r.sort(key=lambda z: z.x0)
    return uscita


def _prima_parola(z):
    t = z.testo
    return (z.x1 - z.x0) * len(t.split(" ")[0]) / max(1, len(t))


def _aspetto(z):
    s = max(z.parti, key=lambda q: len(q[0]))[1]
    return s[0], s[1], s[3]


def _paragrafi(pezzi, destra):
    uscita = []
    for r in _righe(pezzi):
        q = uscita[-1] if uscita else None
        z = r[0]
        if q and len(r) == 1 and (len(q.prima) == 1 or q.elenco):
            u = q.righe[-1][-1]
            passo = z.base - q.basi[-1]
            stesso = abs(z.dim - q.dim) < .7 and _aspetto(z)[:2] == _aspetto(u)[:2] and (_aspetto(z)[2] == _aspetto(u)[2] or len(q.righe) > 1 or u.x1 > destra - 25)
            ritmo = .85 * q.dim < passo < 2.1 * q.dim if len(q.basi) == 1 else abs(passo - (q.basi[1] - q.basi[0])) < .12 * q.dim + .3
            if len(q.righe) == 1 and not q.elenco:
                d = q.prima[0].x0 - z.x0                          # rientro della prima riga, o sporgente negli elenchi
                attacca = -1.5 < d < 60 or (q.numerato and -60 < d < 0)
            else:
                attacca = abs(z.x0 - q.sinistra) < 1.8
            piena = u.x1 + _prima_parola(z) + .25 * q.dim > destra - 3
            m = re.match(r"(\S+)\s", z.testo)
            nuova_voce = bool(m and PUNTI.match(m[1]) and m[1] not in "oaeiOAEI") and q.numerato
            if stesso and ritmo and attacca and piena and not nuova_voce:
                if len(q.righe) == 1 and not q.elenco:
                    q.sinistra = z.x0
                q.righe.append(r)
                q.basi.append(z.base)
                continue
        uscita.append(_Par(r))
    return uscita


def _blocchi(elementi, largo):
    """Divide gli elementi dall'alto in basso; due zone di testo affiancate diventano ("colonne", sinistra, destra, x)."""
    if len(elementi) < 4 or len(elementi) > 4000:
        return [("testo", elementi)] if elementi else []
    el = sorted(elementi, key=lambda e: (e.alto, e.x0))
    meglio = None
    for x in sorted({round(e.x1 / 2) * 2 for e in el if not isinstance(e, _Tabella)} | {round(e.x1 / 2) * 2 for e in el if isinstance(e, _Tabella)}):
        a, b = x + 1.5, x + 9.5
        gruppo = []
        for e in [*el, None]:
            if e is not None and (e.x1 <= a or e.x0 >= b):
                gruppo.append(e)
                continue
            s, d = [g for g in gruppo if g.x1 <= a], [g for g in gruppo if g.x0 >= b]
            if len(s) >= 2 and len(d) >= 2 or (s and d and any(isinstance(g, _Tabella) for g in s + d)):
                alto, basso = max(min(g.alto for g in s), min(g.alto for g in d)), min(max(g.basso for g in s), max(g.basso for g in d))
                s2, d2 = [g for g in s if g.basso > alto - 3 and g.alto < basso + 3], [g for g in d if g.basso > alto - 3 and g.alto < basso + 3]
                if basso > alto and s2 and d2 and _affiancate(s2, d2, largo):
                    # dentro la fascia tengo anche quello che continua subito sotto o sopra, con lo stesso ritmo
                    dentro = _allarga(s, s2) + _allarga(d, d2)
                    vuoto = min(g.x0 for g in d2) - max(g.x1 for g in s2)
                    voto = (len(dentro), vuoto)
                    if meglio is None or voto > meglio[0]:
                        meglio = (voto, dentro, (max(g.x1 for g in dentro if g.x1 <= a) + min(g.x0 for g in dentro if g.x0 >= b)) / 2)
            gruppo = []
    if not meglio:
        return [("testo", el)]
    _, dentro, x = meglio
    scelti = {id(g) for g in dentro}
    alto = min(g.alto for g in dentro)
    sopra = [e for e in el if id(e) not in scelti and e.alto < alto + .1]
    sotto = [e for e in el if id(e) not in scelti and e.alto >= alto + .1]
    s, d = [g for g in dentro if g.x1 <= x], [g for g in dentro if g.x1 > x]
    return _blocchi(sopra, largo) + [("colonne", s, d, x)] + _blocchi(sotto, largo)


def _allarga(tutti, dentro):
    tutti = sorted(tutti, key=lambda g: g.alto)
    i0, i1 = tutti.index(min(dentro, key=lambda g: g.alto)), tutti.index(max(dentro, key=lambda g: g.alto))
    passi = [b.alto - a.alto for a, b in zip(tutti[i0:i1 + 1], tutti[i0 + 1:i1 + 1])]
    passo = 1.3 * median(passi) if passi else 0
    while i1 + 1 < len(tutti) and tutti[i1 + 1].alto - tutti[i1].alto < passo:
        i1 += 1
    return tutti[i0:i1 + 1]


def _affiancate(s, d, largo):
    if any(isinstance(g, _Tabella) for g in s + d):
        return True
    basi = [g.base for g in d]
    pari = sum(any(abs(g.base - b) < 1.5 for b in basi) for g in s) / len(s)
    testi = all(median(g.x1 - g.x0 for g in q) > .25 * largo for q in (s, d))
    return len(s) + len(d) >= 5 and (testi and len(s) > 2 and len(d) > 2 or pari < .5)


# ---------------------------------------------------------------- Word

def _tw(v):
    return str(round(v * 20))


def _fissa(doc):
    """Campi compilati e note diventano testo e disegni della pagina: altrimenti uscirebbero due volte."""
    import pymupdf
    for p in doc:
        for a in list(p.annots() or []):
            if a.type[0] in (pymupdf.PDF_ANNOT_REDACT, pymupdf.PDF_ANNOT_POPUP):
                p.delete_annot(a)
    try:
        doc.bake()
    except Exception:
        pass                                                     # moduli rovinati: si esporta la pagina com'e'


def word(doc, avanti=None):
    import docx
    from docx.enum.section import WD_SECTION
    from docx.shared import Pt
    _fissa(doc)
    f = docx.Document()
    for x in list(f.element.body):
        if not x.tag.endswith("sectPr"):
            f.element.body.remove(x)
    s = f.styles["Normal"]
    s.font.name, s.font.size = "Arial", Pt(11)
    s.paragraph_format.space_after = s.paragraph_format.space_before = Pt(0)
    f.core_properties.author = f.core_properties.comments = f.core_properties.title = ""
    f.core_properties.language = "it-IT"
    W = _Word(f)
    conto = {"pagine": len(doc), "tabelle": 0, "scansioni": [], "vuote": []}
    prima = None
    for n in range(len(doc)):
        if avanti:
            avanti(n)
        pag = _leggi(doc, n)
        elementi = pag["pezzi"] + pag["tabelle"]
        conto["tabelle"] += len(pag["tabelle"])
        if pag["scansione"]:
            (conto["scansioni"] if elementi else conto["vuote"]).append(n + 1)
        sx = min([e.x0 for e in elementi] or [50])
        dx = max([e.x1 for e in elementi] or [pag["w"] - 50])
        sx, dx = max(0, min(sx, pag["w"] * .4)), min(pag["w"], max(dx, pag["w"] * .6))
        alto = min([e.alto for e in elementi] or [40])
        basso = max([e.basso for e in elementi] or [0])
        misure = (round(pag["w"], 1), round(pag["h"], 1))
        sez = f.sections[0] if prima is None else f.sections[-1]
        if prima is not None and prima != misure:
            sez = f.add_section(WD_SECTION.NEW_PAGE)
        if prima != misure:
            sez.page_width, sez.page_height = Pt(misure[0]), Pt(misure[1])
            sez.orientation = 1 if misure[0] > misure[1] else 0
            sez.left_margin = sez.right_margin = Pt(0)
            sez.top_margin = sez.header_distance = sez.footer_distance = Pt(0)
        # un margine basso piccolo: se Word va a capo una riga in piu', la pagina non ne genera un'altra
        sotto = max(0, min(18, pag["h"] - basso - 8))
        sez.bottom_margin = Pt(sotto if prima != misure else min(sotto, sez.bottom_margin.pt))
        W.pagina(pag, sx, dx, max(0, alto), nuova=prima is not None and prima == misure)
        prima = misure
    buf = io.BytesIO()
    f.save(buf)
    return buf.getvalue(), conto


class _Word:
    def __init__(self, f):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        self.f, self.E, self.qn, self.figure = f, OxmlElement, qn, 0

    def el(self, nome, **attr):
        e = self.E("w:" + nome)
        for k, v in attr.items():
            e.set(self.qn("w:" + k), str(v))
        return e

    def pagina(self, pag, sx, dx, alto, nuova):
        corpo = self.f.element.body
        self.bordo, self.destre = pag["w"], [z.x1 for z in pag["pezzi"]]
        prima = self.vuoto(1)
        if nuova:
            prima.pPr.insert(0, self.el("pageBreakBefore"))
        self._aggiungi(corpo, prima)
        for g in pag["figure"]:
            self.ancora(prima, g)
        self.zona(corpo, pag["pezzi"] + pag["tabelle"], sx, dx, 1, 0)
        if corpo[-2].tag == self.qn("w:tbl") if len(corpo) > 1 else False:
            self._aggiungi(corpo, self.vuoto(1))

    def _aggiungi(self, corpo, e):
        if len(corpo) and corpo[-1].tag == self.qn("w:sectPr"):
            corpo[-1].addprevious(e)
        else:
            corpo.append(e)

    def vuoto(self, alto):
        p = self.E("w:p")
        pr = p.get_or_add_pPr()
        pr.append(self.el("spacing", before=0, after=0, line=max(20, round(alto * 20)), lineRule="exact"))
        r = self.el("rPr")
        r.append(self.el("sz", val=2))
        pr.append(r)
        return p

    def zona(self, corpo, elementi, sx, dx, y, margine):
        """Scrive gli elementi uno sotto l'altro; y = dove sono arrivato. `margine` = spostamento delle tabelle."""
        for b in _blocchi(elementi, dx - sx):
            if b[0] == "colonne":
                y = self.colonne(corpo, b, sx, dx, y, margine)
                continue
            tab = sorted((e for e in b[1] if isinstance(e, _Tabella)), key=lambda t: t.alto)
            testo = [e for e in b[1] if not isinstance(e, _Tabella)]
            for t in [*tab, None]:
                qui = [z for z in testo if t is None or z.base < (t.alto + t.basso) / 2]
                testo = [z for z in testo if not (t is None or z.base < (t.alto + t.basso) / 2)]
                for q in _paragrafi(qui, max([z.x1 for z in b[1]] or [dx]) if len(b[1]) > 3 else dx):
                    y = self.paragrafo(corpo, q, sx, dx, y, margine)
                if t is not None:
                    y = self.prima_di_tabella(corpo, t.alto, y)
                    y = self.tabella(corpo, t, margine)
        return y

    def prima_di_tabella(self, corpo, alto, y):
        v = max(1, alto - y)
        self._aggiungi(corpo, self.vuoto(v))
        return y + v

    def colonne(self, corpo, b, sx, dx, y, margine):
        _, s, d, x = b
        alto = min(e.alto for e in s + d)
        y = self.prima_di_tabella(corpo, alto, y)
        basso = max(e.basso for e in s + d)
        xs = [sx, x, dx]
        t, righe = self.tbl(xs, margine + sx, None)
        tr = self.riga(basso - alto, False)
        fine, prima = y, self.cella_larga
        for k, q in enumerate((s, d)):
            self.cella_larga = (xs[k], xs[k + 1])
            tc, pr = self.cella(xs[k + 1] - xs[k])
            fine = max(fine, self.zona(tc, q, min(e.x0 for e in q), max(e.x1 for e in q), y, margine=-xs[k] if k else -sx))
            if tc[-1].tag != self.qn("w:p"):
                tc.append(self.vuoto(1))
            tr.append(tc)
        self.cella_larga = prima
        t.append(tr)
        self._aggiungi(corpo, t)
        return max(fine, y + basso - alto)

    # ---- testo
    def corsa(self, testo, st):
        r = self.E("w:r")
        pr = self.el("rPr")
        pr.append(self.el("rFonts", ascii=st[0], hAnsi=st[0], cs=st[0], eastAsia=st[0]))
        if st[3]:
            pr.append(self.E("w:b"))
        if st[4]:
            pr.append(self.E("w:i"))
        if st[2]:
            pr.append(self.el("color", val=f"{st[2]:06X}"))
        pr.append(self.el("sz", val=max(2, round(st[1] * 2))))
        if st[5]:
            pr.append(self.el("u", val="single"))
        if st[6]:
            pr.append(self.el("vertAlign", val="superscript" if st[6] > 0 else "subscript"))
        r.append(pr)
        t = self.E("w:t")
        t.text = re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff\ud800-\udfff]", "", testo)
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        r.append(t)
        return r

    def allineamento(self, q, sx, dx):
        sinistre, destre = [r[0].x0 for r in q.righe], [r[-1].x1 for r in q.righe]
        n = len(q.righe)
        if len(q.prima) > 1 and not q.elenco:
            return "left"
        if n > 1:
            uguali = sum(abs(v - max(destre)) < 1.6 for v in destre[:-1])
            if max(sinistre[1:]) - min(sinistre[1:]) < 1.6:
                return "both" if uguali == n - 1 and (n > 2 or abs(destre[0] - dx) < .8 and sum(abs(x - destre[0]) < .8 for x in self.destre) > 4) else "left"
            return "left"
        a, b, largo = sinistre[0] - sx, dx - destre[0], dx - sx
        if a > max(3, .03 * largo) and abs(a - b) < max(2.5, .012 * largo):
            return "center"
        if b < 4 and a > max(6, .35 * largo):
            return "right"
        return "left"

    def paragrafo(self, corpo, q, sx, dx, y, margine, allinea=None, fondo=None):
        n = len(q.righe)
        passo = (q.basi[-1] - q.basi[0]) / (n - 1) if n > 1 else 1.22 * q.dim
        sopra = q.basi[0] - .8 * passo - y
        if sopra < 0 and n == 1:                                 # riga stretta tra le altre: la abbasso quanto serve
            passo = max(q.dim * .95, passo + sopra / .8)
            sopra = q.basi[0] - .8 * passo - y
        sopra = max(0, sopra)
        if fondo is not None and y + sopra + passo * n > fondo:   # nelle celle: la riga non deve diventare piu' alta
            passo = max(q.dim, min(passo, (fondo - y) / n))
            sopra = max(0, min(sopra, fondo - y - passo * n))
        come = allinea or self.allineamento(q, sx, dx)
        destra = max(r[-1].x1 for r in q.righe)
        p = self.E("w:p")
        pr = p.get_or_add_pPr()
        if len(q.prima) > 1:
            tabs = self.E("w:tabs")
            for z in q.prima[1:]:
                tabs.append(self.el("tab", val="left", pos=_tw(z.x0 + margine)))
            pr.append(tabs)
        pr.append(self.el("spacing", before=_tw(sopra), after=0, line=_tw(passo), lineRule="exact"))
        larga = destra - min(r[0].x0 for r in q.righe)
        if come in ("center", "right"):
            pr.append(self.el("ind", left=_tw(sx + margine), right=_tw(self.bordo - dx if margine == 0 else 0)) if margine == 0 else self.el("ind", left=0, right=0))
        else:
            # un filo di spazio in piu' a destra: i caratteri di Word non sono larghi esattamente come nel PDF
            stacco = min([r[-1].x1 + .25 * q.dim + _prima_parola(s[0]) for r, s in zip(q.righe, q.righe[1:])] or [1e6])
            fine = destra + (.2 if come == "both" else max(.35 * q.dim, .02 * larga) if n > 1 else max(q.dim, .12 * larga))
            if come == "left" and fine > stacco - 1:             # la parola dopo non deve starci, come nel PDF
                fine = max(destra + .2, (destra + stacco) / 2)
            ind = {"left": _tw(q.sinistra + margine), "right": _tw(self.limite(margine) - fine)}
            primo = q.prima[0].x0 - q.sinistra
            if primo < -.4:
                ind["hanging"] = _tw(-primo)
            elif primo > .4:
                ind["firstLine"] = _tw(primo)
            pr.append(self.el("ind", **ind))
        if come != "left":
            pr.append(self.el("jc", val=come))
        for parti in self.parti(q):
            if parti == "\t":
                r = self.E("w:r")
                r.append(self.E("w:tab"))
                p.append(r)
            else:
                p.append(self.corsa(*parti))
        self._aggiungi(corpo, p)
        return y + sopra + passo * n

    bordo = 0                                                    # larghezza della pagina
    cella_larga = None                                           # (x inizio, x fine) della cella in cui scrivo

    def limite(self, margine):
        return self.cella_larga[1] if self.cella_larga else self.bordo

    def parti(self, q):
        uscita = []
        for i, riga in enumerate(q.righe):
            for j, z in enumerate(riga):
                if j:
                    uscita.append("\t")
                elif i and uscita:
                    t, st = uscita[-1]
                    if re.search(r"[a-zàèéìòù]-$", t) and re.match(r"[a-zàèéìòù]", z.testo):
                        uscita[-1] = (t[:-1], st)                 # parola spezzata a fine riga
                    elif not re.search(r"[/\s]$", t):
                        uscita[-1] = (t + " ", st)
                for t, st in z.parti:
                    if uscita and uscita[-1] != "\t" and uscita[-1][1] == st:
                        uscita[-1] = (uscita[-1][0] + t, st)
                    else:
                        uscita.append((t, st))
        return uscita

    # ---- tabelle
    def tbl(self, xs, rientro, t):
        tb = self.E("w:tbl")
        pr = self.el("tblPr")
        pr.append(self.el("tblW", w=_tw(xs[-1] - xs[0]), type="dxa"))
        pr.append(self.el("tblInd", w=_tw(rientro), type="dxa"))
        pr.append(self.el("tblLayout", type="fixed"))
        m = self.el("tblCellMar")
        for lato in ("top", "left", "bottom", "right"):
            m.append(self.el(lato, w=0, type="dxa"))
        pr.append(m)
        tb.append(pr)
        g = self.el("tblGrid")
        for a, b in zip(xs, xs[1:]):
            g.append(self.el("gridCol", w=_tw(b - a)))
        tb.append(g)
        return tb, g

    def riga(self, alta, intera=True):
        tr = self.E("w:tr")
        pr = self.el("trPr")
        if intera:
            pr.append(self.E("w:cantSplit"))
        pr.append(self.el("trHeight", val=_tw(alta), hRule="atLeast"))
        tr.append(pr)
        return tr

    def cella(self, larga, colonne=1, vmerge=None, dati=None, giro=0, centro=False):
        tc = self.E("w:tc")
        pr = self.el("tcPr")
        pr.append(self.el("tcW", w=_tw(larga), type="dxa"))
        if colonne > 1:
            pr.append(self.el("gridSpan", val=colonne))
        if vmerge:
            pr.append(self.el("vMerge", val=vmerge))
        if dati:
            b = self.el("tcBorders")
            for k, w in (("su", "top"), ("sx", "left"), ("giu", "bottom"), ("dx", "right")):
                if dati[k]:
                    b.append(self.el(w, val="single", sz=max(2, min(96, round(dati[k][0] * 8))), space=0, color=dati[k][1]))
                else:
                    b.append(self.el(w, val="nil"))
            pr.append(b)
            if dati["fondo"]:
                pr.append(self.el("shd", val="clear", color="auto", fill=dati["fondo"]))
        if giro:
            pr.append(self.el("textDirection", val="btLr" if giro == 90 else "tbRl"))
        if centro:
            pr.append(self.el("vAlign", val="center"))
        tc.append(pr)
        return tc, pr

    def tabella(self, corpo, t, margine):
        tb, _ = self.tbl(t.xs, t.x0 + margine, t)
        prima = self.cella_larga
        dove = {}
        for k in t.celle:
            for r in range(k[0], k[2] + 1):
                dove[r, k[1]] = k
        for r in range(len(t.ys) - 1):
            bordo = max([t.celle[k]["su"][0] for k in t.celle if k[0] == r and t.celle[k]["su"]] or [0])      # Word lo aggiunge all'altezza
            tr = self.riga(max(1, t.ys[r + 1] - t.ys[r] - bordo))
            c = 0
            while c < len(t.xs) - 1:
                k = dove.get((r, c))
                if k is None:
                    c += 1
                    continue
                r0, c0, r1, c1 = k
                d, x0, x1, y0, y1 = t.celle[k], t.xs[c0], t.xs[c1 + 1], t.ys[r0], t.ys[r1 + 1]
                unita = None if r0 == r1 else "restart" if r == r0 else "continue"
                giro = next((z.dir for z in d["pezzi"] if z.dir), 0)
                dritti = [z for z in d["pezzi"] if not z.dir]
                centro = False
                if dritti and not giro:
                    a, b = min(z.alto for z in dritti) - y0, y1 - max(z.basso for z in dritti)
                    centro = a > 2 and abs(a - b) < max(2.2, .14 * (y1 - y0))
                tc, _ = self.cella(x1 - x0, c1 - c0 + 1, unita, d, giro, centro)
                if r == r0 and giro:
                    for z in sorted((z for z in d["pezzi"] if z.dir), key=lambda z: z.x0 if giro == 90 else -z.x0):
                        p = self.E("w:p")
                        pp = p.get_or_add_pPr()
                        pp.append(self.el("spacing", before=0, after=0))
                        pp.append(self.el("jc", val="center"))
                        p.append(self.corsa(*z.parti[0]))
                        tc.append(p)
                elif r == r0 and dritti:
                    self.cella_larga = (x0, x1)
                    self.nella_cella(tc, dritti, x0, x1, y0, y1, centro, d.get("come"))
                if len(tc) < 2:
                    tc.append(self.vuoto(min(8, max(1, t.ys[r + 1] - t.ys[r] - 2))))
                tr.append(tc)
                c = c1 + 1
            tb.append(tr)
        self.cella_larga = prima
        self._aggiungi(corpo, tb)
        return t.basso

    def nella_cella(self, tc, pezzi, x0, x1, y0, y1, centro, fissato=None):
        sinistra = min(z.x0 for z in pezzi) - x0
        destra = x1 - max(z.x1 for z in pezzi)
        m = max(.5, min(sinistra, destra, 8))
        y = y0
        for q in _paragrafi(pezzi, x1 - m):
            a, b = q.prima[0].x0 - x0, x1 - max(r[-1].x1 for r in q.righe)
            come = None
            if len(q.prima) == 1:
                largo = x1 - x0
                centri = [(r[0].x0 + r[-1].x1) / 2 for r in q.righe]
                if len(q.righe) > 1 and max(abs(c - (x0 + x1) / 2) for c in centri) < 2.5 and max(r[0].x0 for r in q.righe) - min(r[0].x0 for r in q.righe) > 2:
                    come = "center"
                elif len(q.righe) == 1 and abs(a - b) < max(1.6, .03 * largo) and a > 8:
                    come = "center"
                elif len(q.righe) == 1 and b < 9 and a > b + 5:
                    come = "right"
                if fissato:                                      # la colonna ha il suo allineamento, anche se i bordi sono stimati
                    come = "right" if fissato == "right" else None
            primo = y
            if centro and y == y0:
                n = len(q.righe)
                passo = (q.basi[-1] - q.basi[0]) / (n - 1) if n > 1 else 1.22 * q.dim
                primo = q.basi[0] - .8 * passo
            y = self.paragrafo(tc, q, x0, x1, primo, -x0, come, y1 - 1.3)
            if come == "right":
                ind = tc[-1].pPr.find(self.qn("w:ind"))
                ind.set(self.qn("w:right"), _tw(b))
            elif come is None and len(q.righe) == 1:             # riga sola: puo' usare tutta la cella
                ind = tc[-1].pPr.find(self.qn("w:ind"))
                if ind is not None:
                    ind.set(self.qn("w:right"), _tw(min(0, b - .12 * (x1 - x0 - a - b) - 1)))

    # ---- figure
    def ancora(self, p, g):
        from docx.oxml import parse_xml
        from docx.shared import Pt
        x0, y0, x1, y1, dati = g
        self.figure += 1
        rid, _ = self.f.part.get_or_add_image(io.BytesIO(dati))
        L, A = int(Pt(x1 - x0)), int(Pt(y1 - y0))
        x = parse_xml(
            '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:drawing>'
            f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="{self.figure}" behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1">'
            '<wp:simplePos x="0" y="0"/>'
            f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(Pt(x0))}</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="page"><wp:posOffset>{int(Pt(y0))}</wp:posOffset></wp:positionV>'
            f'<wp:extent cx="{L}" cy="{A}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            f'<wp:docPr id="{self.figure}" name="Figura {self.figure}"/><wp:cNvGraphicFramePr/>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
            f'<pic:nvPicPr><pic:cNvPr id="{self.figure}" name="Figura {self.figure}"/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{L}" cy="{A}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
            '</pic:pic></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>')
        p.append(x)


# ---------------------------------------------------------------- Excel

def _numero(t):
    """(valore, formato) se il testo e' un numero o una data scritti in modo sicuro; altrimenti None.
    Restano testo: codici con lo zero davanti, orari col punto (08.30), numeri lunghissimi."""
    t = t.strip().replace("\u2212", "-")
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", t)
    if m:
        try:
            g = date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            return None
        return ((g - date(1899, 12, 30)).days, "dd/mm/yyyy") if g.year > 1900 else None
    m = re.fullmatch(r"([€$£]?)\s?([-+]?)\s?([€$£]?)\s?(\d[\d.,' ]*?)\s?(%|€|\$|£|EUR)?", t)
    if not m or (m[1] or m[3]) and m[5]:
        return None
    n = m[4]
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", n):
        punti, n = True, n.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", n):              # 1,234.56 all'inglese
        punti, n = True, n.replace(",", "")
    elif re.fullmatch(r"\d+(,\d+)?", n):
        punti, n = False, n.replace(",", ".")
    else:
        return None
    intero, _, decimali = n.partition(".")
    if len(intero) > 11 or len(intero) > 1 and intero[0] == "0" or len(decimali) > 8:
        return None
    if m[2] == "+":
        return None
    f = ("#,##0" if punti else "0") + ("." + "0" * len(decimali) if decimali else "")
    v = n
    if m[5] == "%":
        from decimal import Decimal
        v, f = format(Decimal(n) / 100, "f"), f + "%"
    elif m[5]:
        f += f' "{m[5]}"'
    elif m[1] or m[3]:
        f = f'"{m[1] or m[3]}" ' + f
    return ("-" if m[2] == "-" else "") + str(v), f


class _Stili:
    def __init__(self):
        self.font, self.fondi, self.bordi = ['<font><sz val="11"/><name val="Calibri"/></font>'], ['<fill><patternFill patternType="none"/></fill>', '<fill><patternFill patternType="gray125"/></fill>'], ["<border><left/><right/><top/><bottom/><diagonal/></border>"]
        self.formati, self.xf = [], ['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>']

    @staticmethod
    def _n(lista, x):
        if x not in lista:
            lista.append(x)
        return lista.index(x)

    @staticmethod
    def carattere(st, nome="name"):
        return ("<b/>" if st[3] else "") + ("<i/>" if st[4] else "") + ('<u/>' if st[5] else "") \
            + ({1: '<vertAlign val="superscript"/>', -1: '<vertAlign val="subscript"/>'}.get(st[6], "")) \
            + f'<sz val="{st[1]:g}"/><color rgb="FF{st[2]:06X}"/><{nome} val="{escape(st[0], {chr(34): "&quot;"})}"/>'

    def cella(self, st, fondo, bordi, formato, oriz, vert, acapo, rientro=0, giro=0):
        f = self._n(self.font, f"<font>{self.carattere(st)}</font>") if st else 0
        p = self._n(self.fondi, f'<fill><patternFill patternType="solid"><fgColor rgb="FF{fondo}"/><bgColor indexed="64"/></patternFill></fill>') if fondo else 0
        b = 0
        if bordi and any(bordi.values()):
            def lato(nome, v):
                return f'<{nome} style="{"thin" if v[0] < 1.3 else "medium" if v[0] < 2.3 else "thick"}"><color rgb="FF{v[1]}"/></{nome}>' if v else f"<{nome}/>"
            b = self._n(self.bordi, "<border>" + lato("left", bordi["sx"]) + lato("right", bordi["dx"]) + lato("top", bordi["su"]) + lato("bottom", bordi["giu"]) + "<diagonal/></border>")
        n = 164 + self._n(self.formati, formato) if formato else 0
        a = f'<alignment horizontal="{oriz}" vertical="{vert}"' + (' wrapText="1"' if acapo else "") + (f' indent="{rientro}"' if rientro else "") \
            + (f' textRotation="{90 if giro == 90 else 180}"' if giro else "") + "/>"
        return self._n(self.xf, f'<xf numFmtId="{n}" fontId="{f}" fillId="{p}" borderId="{b}" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">{a}</xf>')

    def xml(self):
        def gruppo(nome, v):
            return f'<{nome} count="{len(v)}">{"".join(v)}</{nome}>'
        fm = [f'<numFmt numFmtId="{164 + i}" formatCode="{escape(x, {chr(34): "&quot;"})}"/>' for i, x in enumerate(self.formati)]
        return _XML + '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + (gruppo("numFmts", fm) if fm else "") \
            + gruppo("fonts", self.font) + gruppo("fills", self.fondi) + gruppo("borders", self.bordi) \
            + '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' + gruppo("cellXfs", self.xf) \
            + '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'


_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _col(c):
    s = ""
    c += 1
    while c:
        c, r = divmod(c - 1, 26)
        s = chr(65 + r) + s
    return s


def _foglio(pag, stili):
    """Una pagina -> {"xs", "alte" (altezze delle righe), "celle", "unite", "figure"}."""
    tab, righe = pag["tabelle"], _righe(pag["pezzi"])
    fuori = [r for r in righe if not any(t.alto < r[0].base < t.basso for t in tab)]
    # colonne: quelle delle tabelle, piu' i vuoti che si ripetono nelle righe incolonnate senza linee
    tagli = [x for t in tab for x in t.xs]
    gruppo = []
    for r in [*fuori, None]:
        if r is not None and len(r) > 1 and (not gruppo or r[0].base - gruppo[-1][0].base < 4 * r[0].dim):
            gruppo.append(r)
            continue
        occupati = []
        for a, b in sorted((z.x0, z.x1) for g in gruppo for z in g):
            if occupati and a < occupati[-1][1] + 3:
                occupati[-1][1] = max(occupati[-1][1], b)
            else:
                occupati.append([a, b])
        for a, b in zip(occupati, occupati[1:]):
            if not any(a[1] - 4 < x < b[0] + 4 for x in tagli):
                tagli.append(b[0] - 2)
        gruppo = [r] if r is not None and len(r) > 1 else []
    tutti = [e.x0 for e in pag["pezzi"] + tab] or [0]
    fine = max([e.x1 for e in pag["pezzi"] + tab] or [100])
    if not tab or min(tutti) < min(t.x0 for t in tab) - 12:
        tagli.append(min(tutti))
    xs = _gruppi(tagli, 5)
    if len(xs) < 2 or not tab and fine > xs[-1] + 5:
        xs.append(max(fine, xs[0] + 60))
    # righe del foglio: i bordi delle tabelle e, fuori, una riga per ogni riga di testo
    ys = _gruppi([y for t in tab for y in t.ys], 3)
    for r in fuori:
        d = max(z.dim for z in r)
        a, b = r[0].base - 1.0 * d, r[0].base + .32 * d
        ys = [y for y in ys if not a + .4 * d < y < b - .1 * d or any(abs(y - v) < 3 for t in tab for v in t.ys)]
        for v in (a, b):
            if not any(abs(v - y) < .35 * d for y in ys):
                ys.append(v)
        ys.sort()
    if len(ys) < 2:
        ys = [0, 20]

    def dove(v, q):
        return max(0, min(len(v) - 2, sum(x <= q for x in v) - 1))

    def vicino(v, q):
        return min(range(len(v)), key=lambda i: abs(v[i] - q))
    celle, unite, occupate = {}, [], set()
    for t in tab:
        for (r0, c0, r1, c1), d in t.celle.items():
            R0, C0, R1, C1 = vicino(ys, t.ys[r0]), vicino(xs, t.xs[c0]), vicino(ys, t.ys[r1 + 1]) - 1, vicino(xs, t.xs[c1 + 1]) - 1
            R1, C1 = max(R0, R1), max(C0, C1)
            if (R0, C0) in occupate:
                continue
            x0, x1, y0, y1 = t.xs[c0], t.xs[c1 + 1], t.ys[r0], t.ys[r1 + 1]
            parti, st, oriz, vert, acapo, giro, valore, rientro = [], None, "left", "top", False, 0, None, 0
            if d["pezzi"]:
                giro = next((z.dir for z in d["pezzi"] if z.dir), 0)
                if giro:
                    for z in sorted(d["pezzi"], key=lambda z: z.x0 if giro == 90 else -z.x0):
                        if z.dir:
                            parti += ([("\n", parti[-1][1])] if parti else []) + [z.parti[0]]
                    oriz, vert, acapo = "center", "center", len(parti) > 1
                else:
                    pp = _paragrafi(d["pezzi"], x1 - 4)
                    for i, q in enumerate(pp):
                        for x in (["\n"] if i else []) + _testo(q):
                            parti.append((x, parti[-1][1]) if isinstance(x, str) else x)
                    a, b = min(z.x0 for z in d["pezzi"]) - x0, x1 - max(z.x1 for z in d["pezzi"])
                    oriz = "center" if abs(a - b) < max(1.8, .04 * (x1 - x0)) and a > 8 else "right" if b < 9 and a > b + 5 else "left"
                    oriz = d.get("come") or oriz
                    su, giu = min(z.alto for z in d["pezzi"]) - y0, y1 - max(z.basso for z in d["pezzi"])
                    vert = "center" if abs(su - giu) < max(2.5, .2 * (y1 - y0)) else "bottom" if giu < su else "top"
                    acapo = sum(len(q.righe) for q in pp) > 1
                parti = parti if d["fondo"] else _scuri(parti)
                st = max(parti, key=lambda q: len(q[0]))[1]
                if not acapo and not giro and oriz != "center" and (a if oriz == "left" else b) > 4 and a + b > 16:
                    rientro = 1
                valore = None if acapo or giro else _numero("".join(q[0] for q in parti))
            bordi = {k: d[k] for k in ("su", "giu", "sx", "dx")}
            for r in range(R0, R1 + 1):
                for c in range(C0, C1 + 1):
                    if (r, c) in occupate:
                        continue
                    occupate.add((r, c))
                    q = {"su": bordi["su"] if r == R0 else None, "giu": bordi["giu"] if r == R1 else None,
                         "sx": bordi["sx"] if c == C0 else None, "dx": bordi["dx"] if c == C1 else None}
                    s = stili.cella(st, d["fondo"], q, valore[1] if valore else None, oriz, vert, acapo, rientro, giro)
                    celle[r, c] = [s, parti if (r, c) == (R0, C0) else [], valore[0] if valore else None, st]
            if (R0, C0) != (R1, C1):
                unite.append((R0, C0, R1, C1))
    largo0, largo1 = xs[0], max(xs[-1], fine)
    per_colonna, zona, di_zona = {}, 0, {}
    for q, r in zip([None, *fuori], fuori):                      # ogni gruppo di righe vicine ha il suo allineamento
        if q and (len(q) < 2 or len(r) < 2 or r[0].base - q[0].base > 4 * r[0].dim):
            zona += 1
        di_zona[id(r)] = zona
        for z in r if len(r) > 1 else []:
            per_colonna.setdefault((zona, dove(xs, z.x0 + min(3, (z.x1 - z.x0) / 2))), []).append(z)
    verso = {k: _piu_fermo([z.x0 for z in v], [z.x1 for z in v]) for k, v in per_colonna.items()}
    minime = {}
    for r in righe:
        for z in r:
            z.parti = _scuri(z.parti)
        R = dove(ys, r[0].base - .3 * r[0].dim)
        minime[R] = 1.3 * max(z.dim for z in r)
        solo = len(r) == 1 and not any((R, c) in occupate for c in range(len(xs) - 1))
        if solo and len(xs) > 2:
            z = r[0]
            a, b = z.x0 - largo0, largo1 - z.x1
            come = "center" if a > 12 and abs(a - b) < .03 * (largo1 - largo0) else "right" if b < 4 and a > .4 * (largo1 - largo0) else None
            if come:
                st = max(z.parti, key=lambda q: len(q[0]))[1]
                s = stili.cella(st, None, None, None, come, "center", False)
                for c in range(len(xs) - 1):
                    celle[R, c] = [s, list(z.parti) if c == 0 else [], None, st]
                    occupate.add((R, c))
                unite.append((R, 0, R, len(xs) - 2))
                continue
        for z in r:
            c = dove(xs, z.x0 + min(3, (z.x1 - z.x0) / 2))
            st = max(z.parti, key=lambda q: len(q[0]))[1]
            if (R, c) in celle and celle[R, c][1]:
                celle[R, c][1] += [("  ", celle[R, c][1][-1][1])] + list(z.parti)
                celle[R, c][2] = None
                continue
            valore = _numero(z.testo) if len(r) > 1 else None
            come = verso.get((di_zona.get(id(r)), c), "left") if len(r) > 1 else "left"
            rientro = min(15, max(0, round((z.x0 - xs[c]) / 6.75))) if come == "left" else 0
            s = stili.cella(st, None, None, valore[1] if valore else None, come, "center", False, rientro)
            celle[R, c] = [s, list(z.parti), valore[0] if valore else None, st]
    alte = [min(409, max(b - a, minime.get(i, 0))) for i, (a, b) in enumerate(zip(ys, ys[1:]))]
    figure = []
    for x0, y0, x1, y1, dati in pag["figure"]:
        if (x1 - x0) * (y1 - y0) > .6 * pag["w"] * pag["h"]:
            continue                                             # sfondi a tutta pagina
        figure.append([dove(xs, x0), max(0, x0 - xs[dove(xs, x0)]), dove(ys, y0), max(0, y0 - ys[dove(ys, y0)]), x1 - x0, y1 - y0, dati])
    if figure:
        prima = min(g[1] for g in pag["figure"] if (g[2] - g[0]) * (g[3] - g[1]) <= .6 * pag["w"] * pag["h"])
        if prima < ys[0] - 2:                                    # un logo in alto: gli lascio il posto sopra la prima riga
            alte.insert(0, min(409, ys[0] - prima))
            ys.insert(0, prima)
            celle = {(r + 1, c): v for (r, c), v in celle.items()}
            unite = [(a + 1, b, c + 1, d) for a, b, c, d in unite]
            for f, g in zip(figure, [g for g in pag["figure"] if (g[2] - g[0]) * (g[3] - g[1]) <= .6 * pag["w"] * pag["h"]]):
                f[2] = dove(ys, g[1])
                f[3] = max(0, g[1] - ys[f[2]])
    return {"xs": xs, "alte": alte, "celle": celle, "unite": unite, "figure": figure,
            "da": pag["n"] + 1, "a": pag["n"] + 1, "orizzontale": pag["w"] > pag["h"], "testata": _testata(celle), "tab": bool(tab)}


def _scuri(parti):
    """Il testo chiaro che stava su uno sfondo colorato, senza sfondo non si vedrebbe: diventa nero."""
    return [(t, (*st[:2], 0, *st[3:]) if min(st[2] >> 16, st[2] >> 8 & 255, st[2] & 255) > 200 else st) for t, st in parti]


def _testo(q):
    """Le parti di un paragrafo, con le righe unite da uno spazio."""
    return [(" ", q.righe[0][0].parti[-1][1]) if x == "\t" else x for x in _Word.parti(None, q)]


def _testata(celle):
    r = min((k[0] for k, v in celle.items() if v[1]), default=0)
    return r, [(c, "".join(q[0] for q in v[1])) for (x, c), v in sorted(celle.items()) if x == r and v[1]]


def _accoda(a, b):
    """La tabella continua nella pagina dopo, con le stesse colonne: va nello stesso foglio, senza ripetere l'intestazione."""
    if not (a["tab"] and b["tab"]) or len(a["xs"]) != len(b["xs"]) or any(abs(x - y) > 5 for x, y in zip(a["xs"], b["xs"])) or b["figure"]:
        return False
    salta = -1
    r, t = b["testata"]
    if t and len(t) > 1 and any([(c, "".join(q[0] for q in v[1])) for (x, c), v in sorted(a["celle"].items()) if x == k and v[1]] == t
                                for k in {x for x, _ in a["celle"]}) and not any(u[0] <= r < u[2] for u in b["unite"]):
        salta = r
    n = len(a["alte"])
    nuova = {}
    for i in range(len(b["alte"])):
        if i != salta:
            nuova[i] = n
            n += 1
            a["alte"].append(b["alte"][i])
    a["celle"].update({(nuova[r], c): v for (r, c), v in b["celle"].items() if r in nuova})
    a["unite"] += [(nuova[u[0]], u[1], nuova[u[2]], u[3]) for u in b["unite"] if u[0] in nuova]
    a["a"] = b["a"]
    return True


def excel(doc, avanti=None):
    _fissa(doc)
    stili, fogli = _Stili(), []
    conto = {"pagine": len(doc), "tabelle": 0, "scansioni": [], "vuote": []}
    for n in range(len(doc)):
        if avanti:
            avanti(n)
        pag = _leggi(doc, n, excel=True)
        conto["tabelle"] += len(pag["tabelle"])
        if not pag["pezzi"] and not pag["tabelle"]:
            conto["vuote"].append(n + 1)
            if pag["scansione"] or not pag["figure"]:
                continue                             # altrimenti restano almeno le figure (anche le scritte girate)
        elif pag["scansione"]:
            conto["scansioni"].append(n + 1)
        f = _foglio(pag, stili)
        if not (fogli and _accoda(fogli[-1], f)):
            fogli.append(f)
    if not fogli or len(conto["vuote"]) == len(doc):
        raise ValueError("In questo PDF non c'è testo da portare in Excel: le pagine sono solo immagini.")
    conto["fogli"] = len(fogli)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        tipi, nomi, rel = [], [], []
        foto = 0
        R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        PR = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        for i, f in enumerate(fogli, 1):
            nome = f"Pagina {f['da']}" if f["da"] == f["a"] else f"Pagine {f['da']}-{f['a']}"
            nomi.append(f'<sheet name="{nome}" sheetId="{i}" r:id="rId{i}"/>')
            rel.append(f'<Relationship Id="rId{i}" Type="{R}/worksheet" Target="worksheets/sheet{i}.xml"/>')
            tipi.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
            z.writestr(f"xl/worksheets/sheet{i}.xml", _xml_foglio(f, i == 1))
            if f["figure"]:
                ancore, legami = [], []
                for k, (c, dx, r, dy, w, h, dati) in enumerate(f["figure"], 1):
                    foto += 1
                    est = "jpg" if dati[:2] == b"\xff\xd8" else "png"
                    z.writestr(f"xl/media/image{foto}.{est}", dati, zipfile.ZIP_STORED)
                    legami.append(f'<Relationship Id="rId{k}" Type="{R}/image" Target="../media/image{foto}.{est}"/>')
                    e = [round(v * 12700) for v in (dx, dy, w, h)]
                    ancore.append(f'<xdr:oneCellAnchor><xdr:from><xdr:col>{c}</xdr:col><xdr:colOff>{e[0]}</xdr:colOff><xdr:row>{r}</xdr:row><xdr:rowOff>{e[1]}</xdr:rowOff></xdr:from>'
                                  f'<xdr:ext cx="{e[2]}" cy="{e[3]}"/><xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{k + 1}" name="Figura {k}"/><xdr:cNvPicPr/></xdr:nvPicPr>'
                                  f'<xdr:blipFill><a:blip r:embed="rId{k}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill><xdr:spPr><a:xfrm><a:off x="0" y="0"/>'
                                  f'<a:ext cx="{e[2]}" cy="{e[3]}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:oneCellAnchor>')
                z.writestr(f"xl/worksheets/_rels/sheet{i}.xml.rels", _XML + PR + f'<Relationship Id="rId1" Type="{R}/drawing" Target="../drawings/drawing{i}.xml"/></Relationships>')
                z.writestr(f"xl/drawings/drawing{i}.xml", _XML + '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                           f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{R}">' + "".join(ancore) + "</xdr:wsDr>")
                z.writestr(f"xl/drawings/_rels/drawing{i}.xml.rels", _XML + PR + "".join(legami) + "</Relationships>")
                tipi.append(f'<Override PartName="/xl/drawings/drawing{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>')
        k = len(fogli) + 1
        rel.append(f'<Relationship Id="rId{k}" Type="{R}/styles" Target="styles.xml"/>')
        z.writestr("xl/styles.xml", stili.xml())
        z.writestr("xl/workbook.xml", _XML + f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{R}"><sheets>' + "".join(nomi) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", _XML + PR + "".join(rel) + "</Relationships>")
        z.writestr("_rels/.rels", _XML + PR + f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("[Content_Types].xml", _XML + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' + "".join(tipi) + "</Types>")
    return buf.getvalue(), conto


def _xml_foglio(f, primo):
    def t(x):
        return escape(re.sub(r"[\x00-\x08\x0b-\x1f\ufffe\uffff\ud800-\udfff]", "", x))
    righe = {}
    for (r, c), v in sorted(f["celle"].items()):
        righe.setdefault(r, []).append((c, v))
    corpo = []
    for r, alta in enumerate(f["alte"]):
        cc = []
        for c, (s, parti, valore, st) in righe.get(r, []):
            rif = f"{_col(c)}{r + 1}"
            if valore is not None and parti:
                cc.append(f'<c r="{rif}" s="{s}"><v>{valore}</v></c>')
            elif parti:
                if all(q[1] == st for q in parti):
                    dentro = f'<t xml:space="preserve">{t("".join(q[0] for q in parti))[:32000]}</t>'
                else:
                    dentro = "".join(f'<r><rPr>{_Stili.carattere(q[1], "rFont")}</rPr><t xml:space="preserve">{t(q[0])}</t></r>' for q in parti if q[0])
                cc.append(f'<c r="{rif}" s="{s}" t="inlineStr"><is>{dentro}</is></c>')
            else:
                cc.append(f'<c r="{rif}" s="{s}"/>')
        corpo.append(f'<row r="{r + 1}" ht="{max(3, alta):.2f}" customHeight="1">{"".join(cc)}</row>')
    # 5,25 punti = una cifra del carattere base; un po' di piu', cosi' i numeri non diventano ####
    larghe = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(250, (b - a) / 5.25 * 1.04 + .9):.2f}" customWidth="1"/>' for i, (a, b) in enumerate(zip(f["xs"], f["xs"][1:])))
    unite = "".join(f'<mergeCell ref="{_col(b)}{a + 1}:{_col(d)}{c + 1}"/>' for a, b, c, d in f["unite"])
    return _XML + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' \
        + '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>' + f'<sheetViews><sheetView {"tabSelected=" + chr(34) + "1" + chr(34) + " " if primo else ""}workbookViewId="0"/></sheetViews>' \
        + f'<sheetFormatPr defaultRowHeight="15"/><cols>{larghe}</cols><sheetData>{"".join(corpo)}</sheetData>' \
        + (f'<mergeCells count="{len(f["unite"])}">{unite}</mergeCells>' if unite else "") \
        + '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>' \
        + f'<pageSetup paperSize="9" orientation="{"landscape" if f["orizzontale"] else "portrait"}" fitToWidth="1" fitToHeight="0"/>' \
        + ('<drawing r:id="rId1"/>' if f["figure"] else "") + "</worksheet>"


# ---------------------------------------------------------------- dalla pagina «Modifica»

def da_modifica(id_, r):
    """Esporta il PDF caricato in «Modifica», con le modifiche fatte fin li'."""
    import modifica
    with modifica._blocco_pdf:                       # il motore PDF non sopporta anteprime nello stesso momento
        return _da_modifica(id_, r)


def testo(doc):
    """Solo le parole, nell'ordine in cui uscirebbero in Word: le celle di una riga separate da tabulazioni, una riga vuota fra le pagine."""
    import docx
    from docx.table import Table
    dati, conto = word(doc)

    def righe(contenitore):
        fuori = []
        for x in contenitore.iter_inner_content():
            if not isinstance(x, Table):
                fuori += [""] if x.paragraph_format.page_break_before else []
                fuori.append(x.text.rstrip())
                continue
            for riga in x.rows:
                celle, viste = [], set()
                for c in riga.cells:                        # una cella unita compare piu' volte
                    if c._tc not in viste:
                        viste.add(c._tc)
                        celle.append([t for t in righe(c) if t.strip()])
                if all(len(c) < 2 for c in celle):
                    fuori.append("\t".join(c[0] if c else "" for c in celle).rstrip())
                else:                                       # colonne affiancate: prima tutta una, poi l'altra
                    for c in celle:
                        fuori += c
        return fuori
    tutto = re.sub(r"\n{3,}", "\n\n", "\n".join(righe(docx.Document(io.BytesIO(dati))))).strip("\n")
    if not tutto.strip():
        raise ValueError("In questo PDF non c'è testo da esportare.")
    return (tutto + "\n").replace("\n", "\r\n").encode("utf-8-sig"), {**conto, "tabelle": 0}


def _da_modifica(id_, r):
    import modifica
    import salva_pdf
    fai = {"docx": word, "xlsx": excel, "txt": testo}.get(r.get("formato"))
    if not fai:
        raise ValueError("Formato non previsto: scegli Word, Excel o testo.")
    doc = modifica._apri(id_)
    if modifica.ha_cambi(r, doc):
        doc = salva_pdf.apri(modifica.crea(id_, r)[0], "documento.pdf")
    dati, info = fai(doc)
    if fai is testo:
        return dati, info, ".txt", "text/plain; charset=utf-8"
    tipo = "wordprocessingml.document" if fai is word else "spreadsheetml.sheet"
    return dati, info, "." + r["formato"], "application/vnd.openxmlformats-officedocument." + tipo
