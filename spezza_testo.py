"""Rimedio a un difetto di PyMuPDF 2.x (MuPDF 1.27-1.28) nelle cancellazioni.

IL DIFETTO: quando la parte da cancellare comincia A META' di un pezzo di testo del PDF
(es. «giorno 14 novembre» scritto come un unico pezzo «( 14 )»), MuPDF lascia lo spazio giusto
per le lettere tolte TRANNE la prima: tutto il resto della riga scivola a sinistra
della larghezza di una lettera (misurato: «1» = 5,6 pt, «M» = 9,4 pt, «L» = 4,6 pt).
Se la cancellazione comincia all'INIZIO di un pezzo, invece, e' tutto giusto.

IL RIMEDIO: prima di cancellare, riscrivo i comandi di testo della pagina in modo che ogni
lettera sia un pezzo a se': [(Ciao)] TJ  ->  [<43><69><61><6f>] TJ.
La pagina si vede identica (stesse lettere, stessa posizione), ma ogni cancellazione
comincia sempre all'inizio di un pezzo, quindi niente scivolamenti.

Gestisce: stringhe (...) con escape, stringhe esadecimali <...>, Tj TJ ' ",
font a 1 byte e Type0 a 2 byte (Identity-H/V), q/Q (il font fa parte dello stato grafico),
immagini incorporate BI...ID...EI (copiate tali e quali), commenti.
Se qualcosa non e' come previsto, quel comando resta com'era (mai peggio dell'originale).
"""
import re

SPAZI = b" \t\r\n\x0c\x00"
DELIM = b"()<>[]{}/%"
_OTTALE = re.compile(rb"[0-7]{1,3}")


def _leggi_stringa(s, i):
    """s[i] == '(' -> (byte decodificati, posizione dopo la ')')."""
    out, prof, i = bytearray(), 1, i + 1
    n = len(s)
    while i < n:
        c = s[i]
        if c == 0x5C:                                    # backslash
            i += 1
            if i >= n:
                break
            e = s[i]
            mappa = {0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12, 0x28: 0x28, 0x29: 0x29, 0x5C: 0x5C}
            if e in mappa:
                out.append(mappa[e]); i += 1
            elif 0x30 <= e <= 0x37:
                m = _OTTALE.match(s, i)
                out.append(int(m.group(0), 8) & 0xFF); i = m.end()
            elif e == 0x0D:                              # a capo spezzato: si ignora
                i += 2 if i + 1 < n and s[i + 1] == 0x0A else 1
            elif e == 0x0A:
                i += 1
            else:
                out.append(e); i += 1
        elif c == 0x28:
            prof += 1; out.append(c); i += 1
        elif c == 0x29:
            prof -= 1
            if prof == 0:
                return bytes(out), i + 1
            out.append(c); i += 1
        else:
            out.append(c); i += 1
    raise ValueError("stringa non chiusa")


def _leggi_hex(s, i):
    j = s.index(b">", i)
    h = re.sub(rb"[^0-9A-Fa-f]", b"", s[i + 1:j])
    if len(h) % 2:
        h += b"0"
    return bytes.fromhex(h.decode()), j + 1


_NUMERO = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)")
_FINE_IMMAGINE = re.compile(rb"[\s]EI(?=[\s]|$)")


def _un_gettone(s, i):
    """Il gettone che comincia da i (saltando spazi e commenti): (tipo, valore, inizio, fine) o None a fine flusso."""
    n = len(s)
    while i < n:
        c = s[i]
        if c in SPAZI:
            i += 1
        elif c == 0x25:                                  # commento fino a fine riga
            while i < n and s[i] not in b"\r\n":
                i += 1
        else:
            break
    if i >= n:
        return None
    c = s[i]
    if c == 0x28:
        v, j = _leggi_stringa(s, i); return ("str", v, i, j)
    if c == 0x3C:
        if s[i + 1:i + 2] == b"<":
            return ("<<", None, i, i + 2)
        v, j = _leggi_hex(s, i); return ("str", v, i, j)
    if c == 0x3E and s[i + 1:i + 2] == b">":
        return (">>", None, i, i + 2)
    if c in b"[]{}":
        return (chr(c), None, i, i + 1)
    if c == 0x2F:                                        # nome
        j = i + 1
        while j < n and s[j] not in SPAZI and s[j] not in DELIM:
            j += 1
        return ("name", s[i + 1:j], i, j)
    j = i
    while j < n and s[j] not in SPAZI and s[j] not in DELIM:
        j += 1
    if j == i:                                           # carattere isolato inatteso (es. ')' orfana)
        return ("op", s[i:i + 1], i, i + 1)
    parola = s[i:j]
    return ("num" if _NUMERO.fullmatch(parola) else "op", parola, i, j)


def _gettoni(s):
    """Genera (tipo, valore, inizio, fine). tipi: str, num, name, op, '[', ']', '<<', '>>', 'img'."""
    i = 0
    while True:
        t = _un_gettone(s, i)
        if t is None:
            return
        if t[0] == "op" and t[1] == b"BI":
            # immagine incorporata: leggo le chiavi gettone per gettone fino a ID,
            # poi i dati binari (dopo UN carattere di spazio) fino a EI
            k = t[3]
            while True:
                x = _un_gettone(s, k)
                if x is None:
                    raise ValueError("immagine incorporata senza ID")
                k = x[3]
                if x[0] == "op" and x[1] == b"ID":
                    break
            fine = _FINE_IMMAGINE.search(s, k + 1)
            if not fine:
                raise ValueError("immagine incorporata senza EI")
            yield ("img", None, t[2], fine.end())
            i = fine.end()
            continue
        yield t
        i = t[3]


def _pezzi(byte, larghezza):
    """Spezza i codici in un pezzo per carattere, scritti in esadecimale."""
    return [b"<" + byte[k:k + larghezza].hex().encode() + b">" for k in range(0, len(byte), larghezza)]


def spezza(contenuto, larghezze):
    """contenuto: bytes del flusso della pagina. larghezze: {nome font: 1 o 2 byte per carattere
    (None = non toccare)}. Restituisce il contenuto riscritto."""
    out, pos = [], 0
    pila, font, pila_font = [], None, []       # pila = gettoni dall'ultimo operatore
    for t in _gettoni(contenuto):
        tipo, val, a, b = t
        if tipo != "op":
            pila.append(t); continue
        op = val
        sostituto = None
        w = larghezze.get(font)
        if op == b"Tf" and len(pila) >= 2 and pila[-2][0] == "name":
            font = pila[-2][1]
        elif op == b"q":
            pila_font.append(font)
        elif op == b"Q":
            font = pila_font.pop() if pila_font else font
        elif w and op in (b"Tj", b"'") and len(pila) == 1 and pila[0][0] == "str" and len(pila[0][1]) % w == 0:
            pezzi = _pezzi(pila[0][1], w)
            sostituto = (b"T* " if op == b"'" else b"") + b"[" + b"".join(pezzi) + b"] TJ"
        elif w and op == b'"' and len(pila) == 3 and pila[2][0] == "str" and pila[0][0] == pila[1][0] == "num" \
                and len(pila[2][1]) % w == 0:
            sostituto = pila[0][1] + b" Tw " + pila[1][1] + b" Tc T* [" + b"".join(_pezzi(pila[2][1], w)) + b"] TJ"
        elif w and op == b"TJ" and len(pila) >= 2 and pila[0][0] == "[" and pila[-1][0] == "]":
            elementi, ok = [], True
            for x in pila[1:-1]:
                if x[0] == "str" and len(x[1]) % w == 0:
                    elementi += _pezzi(x[1], w)
                elif x[0] == "num":
                    elementi.append(b" " + x[1] + b" ")
                else:
                    ok = False; break
            if ok:
                sostituto = b"[" + b"".join(elementi) + b"] TJ"
        if sostituto is not None:
            inizio = pila[0][2]
            out.append(contenuto[pos:inizio]); out.append(sostituto); pos = b
        pila = []
    out.append(contenuto[pos:])
    return b"".join(out)


def larghezze_font(pagina):
    """{nome risorsa: byte per carattere} per i font della pagina."""
    lw = {}
    for xref, est, tipo, base, nome, codifica, *_ in pagina.get_fonts(full=True):
        if tipo == "Type0":
            lw[nome.encode()] = 2 if codifica in ("Identity-H", "Identity-V") else None
        else:
            lw[nome.encode()] = 1
    return lw


def prepara_pagina(pagina):
    """Riscrive il testo della pagina una lettera per pezzo. True se fatto, False se lasciata com'era."""
    doc = pagina.parent
    try:
        pagina.clean_contents()                    # un solo flusso di contenuto
        xref = pagina.get_contents()
        if len(xref) != 1:
            return False
        vecchio = doc.xref_stream(xref[0])
        nuovo = spezza(vecchio, larghezze_font(pagina))
        if nuovo != vecchio:
            doc.update_stream(xref[0], nuovo)
        return True
    except Exception:
        return False
