"""«Sblocca»: una copia del PDF senza password.

Password di apertura (user): va saputa, qui non si cerca e non si indovina.
Password dei permessi (owner): il PDF si apre gia' da solo, i divieti si tolgono senza chiedere niente.
"""
import base64

import salva_pdf

# se il permesso manca, il lettore PDF impedisce la cosa scritta accanto
DIVIETI = (("PDF_PERM_PRINT", "stampare"), ("PDF_PERM_COPY", "copiare il testo"), ("PDF_PERM_MODIFY", "modificare"),
           ("PDF_PERM_ANNOTATE", "aggiungere note"), ("PDF_PERM_FORM", "compilare i moduli"), ("PDF_PERM_ASSEMBLE", "riordinare le pagine"))


def togli(nome, dati, password):
    """I byte del PDF senza password e senza divieti. Testo, immagini e campi restano quelli."""
    import pymupdf
    try:
        doc = pymupdf.open(stream=dati, filetype="pdf")
    except Exception:
        raise ValueError(f"«{nome}» non è un PDF valido oppure è rovinato.")
    with doc:
        # authenticate solo se serve: su un PDF che si apre gia' da solo una password sbagliata rovina la lettura
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError("Password sbagliata: controlla maiuscole e minuscole e riprova." if password else "Scrivi la password.")
        pagine = len(doc)
        if not pagine:
            raise ValueError(f"«{nome}» non contiene pagine.")
        fuori = doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)
        with pymupdf.open(stream=fuori, filetype="pdf") as copia:
            if copia.needs_pass or len(copia) != pagine or copia[0].get_text() != doc[0].get_text():
                raise ValueError("Non sono riuscito a fare una copia senza password uguale all'originale.")
    return fuori


def analizza(nome, dati):
    """Cosa c'e' nel PDF, gia' aperto: divieti rimasti, scansioni, firme digitali e la prima pagina."""
    import pymupdf
    if not nome.lower().endswith(".pdf"):
        raise ValueError(f"«{nome}»: serve un PDF.")
    with salva_pdf.apri(dati, nome) as doc:
        protetto = bool(doc.metadata.get("encryption"))
        divieti = [cosa for p, cosa in DIVIETI if protetto and not doc.permissions & getattr(pymupdf, p)]
        scansioni = []
        for n, p in enumerate(doc):
            foto = sum(abs(pymupdf.Rect(i["bbox"]) & p.rect) for i in p.get_image_info())
            if foto >= abs(p.rect) * .55 and not p.get_text().strip():
                scansioni.append(n + 1)
        prima = doc[0]
        k = 520 / max(prima.rect.width, prima.rect.height)
        return {"pagine": len(doc), "protetto": protetto, "divieti": divieti, "scansioni": scansioni, "firmato": doc.get_sigflags() == 3,
                "anteprima": base64.b64encode(prima.get_pixmap(matrix=pymupdf.Matrix(k, k)).tobytes("png")).decode()}
