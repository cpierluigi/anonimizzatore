"""Comprimere i PDF sul proprio PC, con la minor perdita di qualita' possibile.

Dove sta il peso di un PDF? Quasi sempre nelle IMMAGINI (foto, scansioni, schermate).
Il compressore:
1. ricompatta la struttura del file e toglie le parti inutili (sempre, senza perdita);
2. tiene solo le lettere dei caratteri davvero usate (senza perdita);
3. se scegli un livello con perdita, riduce le immagini troppo dettagliate e le ricomprime
   in JPEG 2000: a parita' di qualita' pesa
   circa la meta' del JPEG normale. Le immagini «a tinte piatte» (schermate, schemi, disegni)
   ricevono una qualita' piu' alta delle foto, cosi' le scritte piccole restano nitide.
   Il testo resta testo: rimane nitido e si puo' copiare.
   Se la libreria Pillow (JPEG 2000) manca, si usa il metodo di prima (JPEG di MuPDF).

Prova del 19/12/2026 su un libro di 434 pagine (63 MB): metodo di prima 48,7 MB;
JPEG 2000 «equilibrata» 36 MB (50 dB di media rispetto all'originale), «massima» 26,6 MB.
"""
import io
import time

LIVELLI = {
    # nome: (soglia dpi oltre cui ridurre, dpi finali, qualita' JPEG se manca Pillow,
    #        qualita' JPEG 2000 delle foto in dB, qualita' delle immagini a tinte piatte in dB)
    "senza_perdita": None,
    "alta": (300, 250, 88, 42, 46),
    "equilibrata": (200, 150, 80, 32, 36),
    "massima": (150, 110, 65, 29, 33),
}
DESCRIZIONI = {
    "senza_perdita": "Senza perdita: immagini intatte, si alleggerisce solo la struttura.",
    "alta": "Qualità alta: immagini oltre 300 dpi portate a 250 dpi, JPEG 2000 di alta qualità. Differenza invisibile anche in stampa.",
    "equilibrata": "Equilibrata: immagini oltre 200 dpi portate a 150 dpi, JPEG 2000. Ottima a schermo, buona in stampa.",
    "massima": "Massima: immagini oltre 150 dpi portate a 110 dpi, JPEG 2000 più leggero. Per mandare per email file enormi.",
}
MIN_PIXEL = 4000          # immagini piu' piccole (icone, linee): non vale la pena
GUADAGNO = 0.9            # si sostituisce un'immagine solo se il nuovo pesa almeno il 10% in meno
_SPAZI_OK = ("/DeviceRGB", "/DeviceGray", "/DeviceCMYK", "[/ICCBased")


def _salva(doc):
    import salva_pdf              # salvataggio in due passi (vedi salva_pdf.py)
    return salva_pdf.salva(doc, deflate_images=True, deflate_fonts=True, clean=True, use_objstms=1)


def jpeg2000_disponibile():
    try:
        from PIL import features
        return bool(features.check("jpg_2000"))
    except Exception:
        return False


def _dpi_immagini(doc):
    """xref -> dpi piu' alti con cui l'immagine compare nel documento."""
    import pymupdf
    dpi = {}
    for p in doc:
        for info in p.get_image_info(xrefs=True):
            x, r = info.get("xref"), pymupdf.Rect(info["bbox"])
            if x and r.width > 1 and r.height > 1:
                v = max(info["width"] / (r.width / 72), info["height"] / (r.height / 72))
                dpi[x] = max(dpi.get(x, 0), v)
    return dpi


def _tinte_piatte(img):
    """True per schermate, schemi, disegni: almeno il 30% dei pixel ha uno dei 4 colori piu' usati."""
    piccola = img.copy()
    piccola.thumbnail((200, 200))
    colori = sorted(piccola.getcolors(piccola.width * piccola.height) or [], reverse=True)
    return sum(c for c, _ in colori[:4]) / max(1, piccola.width * piccola.height) > 0.3


def _immagini_jpeg2000(doc, soglia, finale, db_foto, db_piatte):
    """Ricomprime le immagini in JPEG 2000. Restituisce quante ne ha cambiate."""
    import pymupdf
    from PIL import Image
    cambiate = 0
    for x, dpi in _dpi_immagini(doc).items():
        try:
            o = doc.xref_object(x, compressed=True)
            spazio = doc.xref_get_key(x, "ColorSpace")[1]
            if ("/ImageMask true" in o or "/Decode" in o or "/JPXDecode" in o or "/JBIG2Decode" in o
                    or not spazio.startswith(_SPAZI_OK)):
                continue
            pix = pymupdf.Pixmap(doc, x)
            if pix.alpha or pix.colorspace is None or pix.width * pix.height < MIN_PIXEL:
                continue
            if pix.colorspace.n == 4:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)       # CMYK -> RGB (lo schermo e' RGB)
            if pix.n not in (1, 3):
                continue
            img = Image.frombytes("L" if pix.n == 1 else "RGB", (pix.width, pix.height), pix.samples)
            if dpi > soglia:
                k = finale / dpi
                img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "JPEG2000", quality_mode="dB", irreversible=True,
                     quality_layers=[db_piatte if _tinte_piatte(img) else db_foto])
            nuovo = buf.getvalue()
            if len(nuovo) >= len(doc.xref_stream_raw(x)) * GUADAGNO:
                continue
            doc.update_stream(x, nuovo, compress=False)
            doc.xref_set_key(x, "Filter", "/JPXDecode")
            doc.xref_set_key(x, "DecodeParms", "null")
            doc.xref_set_key(x, "Width", str(img.width))
            doc.xref_set_key(x, "Height", str(img.height))
            doc.xref_set_key(x, "BitsPerComponent", "8")
            doc.xref_set_key(x, "ColorSpace", "/DeviceGray" if pix.n == 1 else "/DeviceRGB")
            cambiate += 1
        except Exception:
            continue          # un'immagine strana resta com'era: le altre si comprimono lo stesso
    return cambiate


def comprimi(dati, livello="equilibrata"):
    """Restituisce (pdf_compresso, informazioni)."""
    import pymupdf
    if livello not in LIVELLI:
        livello = "equilibrata"
    t0 = time.time()
    doc = pymupdf.open(stream=dati, filetype="pdf")
    if doc.needs_pass:
        raise ValueError("Il PDF è protetto da password: aprilo, salvalo senza password e riprova.")
    pagine = len(doc)
    immagini = sum(len(p.get_images()) for p in doc)
    note = []
    try:
        doc.subset_fonts()
    except Exception:
        note.append("caratteri lasciati com'erano")
    impostazioni = LIVELLI[livello]
    if impostazioni and immagini:
        soglia, finale, qualita, db_foto, db_piatte = impostazioni
        if jpeg2000_disponibile():
            try:
                n = _immagini_jpeg2000(doc, soglia, finale, db_foto, db_piatte)
                note.append(f"{n} immagini ricompresse in JPEG 2000")
            except Exception as e:
                note.append(f"immagini lasciate com'erano ({type(e).__name__})")
        else:
            note.append("JPEG 2000 non disponibile (manca Pillow): usato il JPEG normale")
            try:
                doc.rewrite_images(dpi_threshold=soglia, dpi_target=finale, quality=qualita)
            except Exception as e:
                note.append(f"immagini lasciate com'erano ({type(e).__name__})")
    nuovo = _salva(doc)
    doc.close()
    info = {"prima": len(dati), "dopo": len(nuovo), "pagine": pagine, "immagini": immagini,
            "secondi": round(time.time() - t0, 1), "livello": livello, "note": note, "originale": False}
    if len(nuovo) >= len(dati) * 0.98:
        # guadagno sotto il 2%: e' gia' compresso, meglio tenere l'originale
        info.update(dopo=len(dati), originale=True)
        return dati, info
    return nuovo, info
