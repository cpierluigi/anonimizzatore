"""Lettura delle scansioni (OCR).

Motore: PP-OCRv6 (PaddleOCR, giugno 2026) con RapidOCR. I modelli sono dentro la libreria: legge senza internet.
Di riserva c'e' Tesseract: si usa se la libreria manca o si blocca, e per le lingue con un alfabeto che
PP-OCRv6 non conosce (arabo, cirillico, greco, hindi…).

Le coordinate sono quelle di page.get_text("words"): il foglio non ruotato.
"""
import threading

# le lingue (codici di lingue_ocr.py) che PP-OCRv6 sa leggere
CONOSCIUTE = {"ita", "eng", "fra", "deu", "spa", "por", "ron", "sqi", "pol", "chi_sim", "tgl", "srp_latn", "hrv", "slv",
              "nld", "tur", "lat", "jpn", "vie"}
DPI = 200                       # di piu' rallenta e sbaglia gli spazi (provato: 200 meglio di 300)
LATO = 2400                     # pixel del lato lungo di una pagina fino all'A4 abbondante; i fogli grandi ne hanno di piu'
MINIMO = .5                     # sotto questa sicurezza sono macchie e disegni, non scritte

_lock = threading.Lock()
_motore = None                  # None: da caricare; False: non c'e'


def _carica():
    global _motore
    if _motore is None:
        try:
            import logging
            from pathlib import Path
            import rapidocr
            m = Path(rapidocr.__file__).parent / "models"
            # percorsi scritti qui: con un percorso la libreria non cerca mai di scaricare niente
            _motore = rapidocr.RapidOCR(params={
                "Det.model_path": str(m / "PP-OCRv6_det_small.onnx"), "Rec.model_path": str(m / "PP-OCRv6_rec_small.onnx"),
                "Cls.model_path": str(m / "ch_ppocr_mobile_v2.0_cls_mobile.onnx"), "Global.log_level": "error",
                "Global.max_side_len": 4600, "Global.text_score": MINIMO, "Global.return_word_box": True})
            logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        except Exception:
            _motore = False
    return _motore


def pronto():
    with _lock:
        return bool(_carica())


def adatto(lingue):
    """Il motore nuovo va bene per queste lingue?"""
    return set(lingue) <= CONOSCIUTE and pronto()


# ------------------------------------------------------------ dove comincia e dove finisce ogni parola
def _centri(testo, pezzi):
    """Per ogni lettera di «testo» (senza spazi) la posizione da 0 a 1 lungo la riga, come la stima il motore."""
    lettere = "".join(testo.split())
    out = []
    for t, a, b in pezzi:
        t = "".join(t.split())
        out += [a + (b - a) * (i + .5) / len(t) for i in range(len(t))]
    if len(out) != len(lettere):
        out = [(i + .5) / len(testo) for i, c in enumerate(testo) if not c.isspace()]
    return out


def _vuoti(striscia):
    """Colonne senza inchiostro di una riga raddrizzata (bianco su nero o nero su bianco)."""
    import numpy as np
    s = striscia.astype(np.int16)
    fondo = np.median(s)
    diff = np.abs(s - fondo)
    soglia = max(28, .35 * np.percentile(diff, 99))
    return (diff > soglia).sum(axis=0) <= max(1, round(.03 * s.shape[0]))


def _tagli(vuote, centri, conta, alta, bordo):
    """Inizio e fine (in colonne) delle parole: il taglio cade nel vuoto piu' largo tra una parola e l'altra.
    Se il vuoto non si vede i due riquadri si sovrappongono: meglio coprire una lettera in piu' che una in meno."""
    larga = len(vuote)
    tagli, i = [], 0
    for n in conta[:-1]:
        i += n
        a, b = int(centri[i - 1]), int(centri[i]) + 1
        a, b = max(0, min(a, larga - 1)), min(larga, max(b, a + 1))
        migliore, inizio = (0, 0, 0), None
        for x in range(a, b + 1):
            if x < b and vuote[x]:
                inizio = x if inizio is None else inizio
            elif inizio is not None:
                migliore = max(migliore, (x - inizio, inizio, x))
                inizio = None
        if migliore[0] >= max(2, .06 * alta):
            margine = min(.35 * migliore[0], .1 * alta)      # un filo di bianco intorno: i bordi sfumati delle lettere
            tagli.append((migliore[1] + margine, migliore[2] - margine))
        else:
            m, r = (a + b) / 2, max(2, .22 * alta)
            tagli.append((min(m + r, larga), max(m - r, 0)))
    # i due capi: il riquadro della riga a volte taglia la prima o l'ultima lettera
    primo, ultimo = bordo, larga - bordo
    x = primo
    while x > 0 and not vuote[x]:
        x -= 1
    if x > 0:                                   # se l'inchiostro non finisce mai e' una linea o un disegno, non una lettera
        primo = x
    x = ultimo - 1
    while x < larga - 1 and not vuote[x]:
        x += 1
    if x < larga - 1:
        ultimo = x + 1
    inizi, fini = [primo] + [t[1] for t in tagli], [t[0] for t in tagli] + [ultimo]
    return [(a, max(b, a + 1)) for a, b in zip(inizi, fini)]


def _versi(risultato):
    """Per ogni riga: si legge da destra a sinistra (o dal basso in alto)? Succede nei fogli capovolti.
    Lo dice l'ordine delle parole; le righe di un pezzo solo seguono le altre dello stesso tipo."""
    import numpy as np
    dati = []
    for q, testo, parole in zip(risultato.boxes, risultato.txts, risultato.word_results):
        q = np.array(q, dtype=np.float32)
        verticale = np.linalg.norm(q[3] - q[0]) > 1.5 * np.linalg.norm(q[1] - q[0]) and len(testo.strip()) > 1
        asse = q[2] - q[1] if verticale else q[1] - q[0]
        verso = None
        if parole and len(parole) > 1:
            verso = float(np.dot(np.mean(parole[-1][2], axis=0) - np.mean(parole[0][2], axis=0), asse)) < 0
        dati.append((verticale, verso, len(testo)))
    solito = {v: sum(n if s else -n for w, s, n in dati if w == v and s is not None) > 0 for v in (True, False)}
    return [solito[v] if s is None else s for v, s, _ in dati]


def _righe(grigia, risultato):
    """[(testo, [(parola, quattro angoli in pixel)], quattro angoli della riga, sicurezza)]"""
    import cv2
    import numpy as np
    out = []
    versi = _versi(risultato)
    for q, testo, sicura, parole, capovolta in zip(risultato.boxes, risultato.txts, risultato.scores, risultato.word_results, versi):
        testo = testo.replace("\u3000", " ").strip()
        if not testo:
            continue
        q = np.array(q, dtype=np.float32)
        larga, alta = np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[3] - q[0])
        dritta = np.array([p[2] for p in parole], dtype=np.float32).reshape(-1, 2) if parole else np.empty((0, 2), np.float32)
        if alta > 1.5 * larga and len(testo) > 1:           # scritta in verticale: la riga corre lungo il lato lungo
            q = q[[1, 2, 3, 0]]
            larga, alta = alta, larga
        if capovolta:                                       # cosi' la riga raddrizzata va sempre nel verso in cui si legge
            q = q[[2, 3, 0, 1]]
        if larga < 2 or alta < 2:
            continue
        bordo = .35 * alta / larga                          # un po' di spazio ai due lati
        e = np.array([q[0] + (q[0] - q[1]) * bordo, q[1] + (q[1] - q[0]) * bordo, q[2] + (q[2] - q[3]) * bordo, q[3] + (q[3] - q[2]) * bordo], np.float32)
        W, H = max(4, round(larga * (1 + 2 * bordo))), max(4, round(alta))
        m = cv2.getPerspectiveTransform(e, np.array([[0, 0], [W, 0], [W, H], [0, H]], np.float32))
        vuote = _vuoti(cv2.warpPerspective(grigia, m, (W, H), borderMode=cv2.BORDER_REPLICATE))
        lato = round(larga * bordo)
        pezzi = []
        if len(dritta):
            x = cv2.perspectiveTransform(dritta[None], m)[0][:, 0].reshape(-1, 4)
            pezzi = [(p[0], float(a.min() - lato) / larga, float(a.max() - lato) / larga) for p, a in zip(parole, x)]
        centri = [lato + c * larga for c in _centri(testo, pezzi)]
        singole = testo.split()
        inversa = np.linalg.inv(m).astype(np.float32)
        rr = []
        for t, (a, b) in zip(singole, _tagli(vuote, centri, [len(s) for s in singole], H, lato)):
            rr.append((t, cv2.perspectiveTransform(np.array([[[a, 0], [b, 0], [b, H], [a, H]]], np.float32), inversa)[0]))
        out.append((testo, rr, q, float(sicura)))
    return out


# ------------------------------------------------------------ ordine di lettura
def _ordina(righe):
    """Mette in fila le righe dall'alto in basso; quelle alla stessa altezza da sinistra a destra (etichetta e valore,
    celle di una tabella). Le pagine a due colonne di testo si leggono una colonna alla volta.
    Restituisce [[riga, riga…], …]: un gruppo per ogni riga del foglio."""
    import numpy as np
    verso = np.sum([(r[2][1] - r[2][0]) for r in righe], axis=0) if righe else (1, 0)      # dove va la scrittura in questo foglio
    if abs(verso[0]) >= abs(verso[1]):
        gira = np.array([[1, 0], [0, 1]]) * (1 if verso[0] >= 0 else -1)
    else:
        gira = np.array([[0, 1], [-1, 0]]) * (1 if verso[1] >= 0 else -1)

    def limiti(r):
        q = r[2] @ gira.T
        return float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())

    def fila(rr):
        file_ = []
        for r in sorted(rr, key=lambda r: limiti(r)[1] + limiti(r)[3]):
            x0, y0, x1, y1 = limiti(r)
            for f in reversed(file_[-3:]):
                a0, b0, a1, b1 = limiti(f[-1])
                comune = min(y1, b1) - max(y0, b0)
                if comune > .55 * min(y1 - y0, b1 - b0) and all(min(x1, limiti(s)[2]) - max(x0, limiti(s)[0]) < .3 * min(x1 - x0, limiti(s)[2] - limiti(s)[0]) for s in f):
                    f.append(r)
                    break
            else:
                file_.append([r])
        for f in file_:
            f.sort(key=lambda r: limiti(r)[0])
        return file_

    if len(righe) >= 12:
        lim = [limiti(r) for r in righe]
        sin, des = min(l[0] for l in lim), max(l[2] for l in lim)
        for k in range(35, 66, 2):
            x = sin + (des - sin) * k / 100
            dentro = [r for r, l in zip(righe, lim) if l[0] < x < l[2]]
            a = [(r, l) for r, l in zip(righe, lim) if l[2] <= x]
            b = [(r, l) for r, l in zip(righe, lim) if l[0] >= x]
            if len(a) < 6 or len(b) < 6 or len(dentro) > 4:
                continue
            # prosa vera: righe lunghe quasi quanto la colonna, non celle o etichette
            if all(sorted((l[2] - l[0]) / w for _, l in g)[len(g) // 2] > .75 for g, w in ((a, x - sin), (b, des - x))):
                su = min(l[1] for _, l in a + b)
                giu = max(l[3] for _, l in a + b)
                medie = [(limiti(r)[1] + limiti(r)[3]) / 2 for r in dentro]
                if any(su < m < giu for m in medie):
                    continue
                return (fila([r for r, m in zip(dentro, medie) if m <= su]) + fila([r for r, _ in a]) + fila([r for r, _ in b])
                        + fila([r for r, m in zip(dentro, medie) if m >= giu]))
    return fila(righe)


# ------------------------------------------------------------ una pagina
def _leggi(pagina, clip=None, dpi=DPI):
    """[[(testo, [(parola, Rect)], Rect della riga, verso)]], in punti sul foglio non ruotato."""
    import numpy as np
    import pymupdf
    visto = pagina.rect if clip is None else (pymupdf.Rect(clip) * pagina.rotation_matrix) & pagina.rect
    if visto.is_empty:
        return []
    lungo = max(visto.width, visto.height)
    scala = min(dpi / 72, max(LATO, min(4500, 2 * lungo)) / lungo)
    pix = pagina.get_pixmap(matrix=pymupdf.Matrix(scala, scala), clip=visto, colorspace=pymupdf.csRGB, alpha=False)
    if pix.width < 8 or pix.height < 8:
        return []
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)[:, :, ::-1].copy()
    with _lock:
        motore = _carica()
        if not motore:
            raise RuntimeError("Il motore di lettura delle scansioni non c'e'.")
        r = motore(img)
    if r.boxes is None or not len(r.boxes):
        return []
    import cv2
    al_foglio = pymupdf.Matrix(1 / scala, 1 / scala) * pymupdf.Matrix(1, 0, 0, 1, pix.x / scala, pix.y / scala) * pagina.derotation_matrix

    def rett(q):
        p = [pymupdf.Point(float(x), float(y)) * al_foglio for x, y in q]
        return pymupdf.Rect(min(a.x for a in p), min(a.y for a in p), max(a.x for a in p), max(a.y for a in p))
    return [[(t, [(w, rett(q)) for w, q in parole], rett(quad)) for t, parole, quad, _ in f]
            for f in _ordina(_righe(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), r))]


def parole(pagina, clip=None, dpi=DPI):
    """Come page.get_text("words"): [x0, y0, x1, y1, parola, blocco, riga]. Una riga del foglio, una riga."""
    return [[*r, w, n, 0] for n, f in enumerate(_leggi(pagina, clip, dpi)) for _, pp, _ in f for w, r in pp]


def testo(parole_):
    righe, chiave = [], None
    for w in parole_:
        if (w[5], w[6]) != chiave:
            righe.append([])
            chiave = (w[5], w[6])
        righe[-1].append(w[4])
    return "".join(" ".join(r) + "\n" for r in righe)


def pagina_scritta(pagina, dpi=DPI):
    """Una pagina con le sole scritte lette, al loro posto (per esportare in Word ed Excel). Restituisce il documento."""
    import pymupdf
    doc = pymupdf.open()
    q = doc.new_page(width=pagina.rect.width, height=pagina.rect.height)
    font = pymupdf.Font("helv")
    for f in _leggi(pagina, dpi=dpi):
        for t, pp, riga in f:
            riga = riga * pagina.rotation_matrix
            riga.normalize()
            if riga.height > 3 * riga.width and len(t) > 2:          # scritta in verticale
                continue
            storta = max(0, riga.height - min(r.height for _, r in pp)) if len(pp) > 1 else 0
            dim = max(3, .72 * (riga.height - storta))
            rr = []
            for w, r in pp:
                r = r * pagina.rotation_matrix
                r.normalize()
                rr.append((w, r))
            for i, (w, r) in enumerate(rr):                          # parola per parola: ognuna al suo posto
                fine = r.x1
                if i + 1 < len(rr) and rr[i + 1][1].x0 - r.x1 < 1.2 * dim and rr[i + 1][1].x0 > r.x0:
                    w, fine = w + " ", rr[i + 1][1].x0                # lo spazio arriva fino alla parola dopo
                larga = font.text_length(w, dim)
                if larga <= 0 or fine <= r.x0:
                    continue
                punto = pymupdf.Point(r.x0, (riga.y0 + riga.y1) / 2 + .35 * dim)
                tw = pymupdf.TextWriter(q.rect)
                tw.append(punto, w, font=font, fontsize=dim)
                tw.write_text(q, morph=(punto, pymupdf.Matrix((fine - r.x0) / larga, 1)))
    return doc
