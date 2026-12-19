"""Filtro privacy didattico (versione italiana, solo libreria standard).

Ispirato al progetto open source «privacy-filter» (licenza MIT, scritto in Go):
prima di mandare un testo a un modello, si sostituiscono i dati personali con
segnaposto del tipo [EMAIL], [TELEFONO], [CODICE_FISCALE]... I segnaposto NON si
possono riconvertire nel dato originale (la sostituzione e' irreversibile).

LIMITI (da conoscere!):
- trova solo dati con una FORMA riconoscibile (email, numeri, codici);
- NON riconosce nomi, cognomi, citta' o indirizzi scritti a parole;
- puo' sbagliare in entrambi i sensi (falsi positivi e falsi negativi).

Uso da terminale:   python privacy_filter.py "Scrivimi a mario@example.com"
Uso nei programmi:  from privacy_filter import oscura
"""
import math
import re
import sys

# ---------- controlli di validita' (riducono i falsi positivi) ----------


def luhn_valido(numero):
    """Controllo di Luhn, usato per i numeri di carta di credito."""
    somma, raddoppia = 0, False
    for c in reversed(numero):
        d = int(c)
        if raddoppia:
            d = d * 2
            if d > 9:
                d -= 9
        somma += d
        raddoppia = not raddoppia
    return somma % 10 == 0


def iban_valido(iban):
    """Controllo mod 97 degli IBAN (vale per tutti i paesi)."""
    iban = "".join(iban.split()).upper()          # tutti gli spazi: anche tabulazioni e spazi non separabili
    if not 15 <= len(iban) <= 34 or not iban.isascii() or not iban.isalnum():
        return False
    spostato = iban[4:] + iban[:4]
    cifre = "".join(str(int(c, 36)) for c in spostato)
    return int(cifre) % 97 == 1


def codice_fiscale_valido(cf):
    """Controllo del carattere di controllo del codice fiscale italiano."""
    cf = cf.upper()
    dispari = {**dict(zip("0123456789", [1, 0, 5, 7, 9, 13, 15, 17, 19, 21])),
               **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                          [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11,
                           3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23]))}
    somma = 0
    for i, c in enumerate(cf[:15]):
        if i % 2 == 0:      # posizioni 1, 3, 5... (dispari, contando da 1)
            somma += dispari[c]
        else:
            somma += int(c) if c.isdigit() else ord(c) - ord("A")
    return cf[15] == chr(ord("A") + somma % 26)


def entropia(testo):
    """Entropia di Shannon: alta = stringa 'casuale' (tipica di chiavi e password)."""
    if not testo:
        return 0.0
    n = len(testo)
    return -sum(testo.count(c) / n * math.log2(testo.count(c) / n) for c in set(testo))


# ---------- le regole ----------

RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
RE_CF = re.compile(r"\b[A-Za-z]{6}\d{2}[A-Za-z]\d{2}[A-Za-z]\d{3}[A-Za-z]\b")
RE_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b")
RE_CARTA = re.compile(r"\b(?:\d[ -]?){13,19}\b")
RE_TELEFONO = re.compile(r"(?<![\d.])(?:\+39[ .-]?|0039[ .-]?)?(?:3\d{2}[ .-]?\d{6,7}|0\d{1,3}[ .-]?\d{5,8})(?![\d])")
RE_IP = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
RE_CHIAVE_NOTA = re.compile(r"\b(?:sk|pk|ghp|gho|xox[abp]|AKIA)[-_A-Za-z0-9]{16,}\b")
RE_PASSWORD = re.compile(r"(?i)\b(password|pwd|passwd|chiave|token|api[_ ]?key)\b\s*[:=]?\s*([^\s,;]{4,})")
RE_TOKEN_ALTA_ENTROPIA = re.compile(r"[A-Za-z0-9+/=_\-]{24,}")


def _trova(testo):
    """Restituisce una lista di (inizio, fine, tipo) con i dati trovati."""
    trovati = []
    for m in RE_EMAIL.finditer(testo):
        trovati.append((m.start(), m.end(), "EMAIL"))
    for m in RE_CF.finditer(testo):
        if codice_fiscale_valido(m.group()):
            trovati.append((m.start(), m.end(), "CODICE_FISCALE"))
    for m in RE_IBAN.finditer(testo):
        if iban_valido(m.group()):
            trovati.append((m.start(), m.end(), "IBAN"))
    for m in RE_CARTA.finditer(testo):
        cifre = re.sub(r"\D", "", m.group())
        if 13 <= len(cifre) <= 19 and luhn_valido(cifre):
            trovati.append((m.start(), m.end(), "CARTA"))
    for m in RE_IP.finditer(testo):
        trovati.append((m.start(), m.end(), "IP"))
    for m in RE_TELEFONO.finditer(testo):
        trovati.append((m.start(), m.end(), "TELEFONO"))
    for m in RE_CHIAVE_NOTA.finditer(testo):
        trovati.append((m.start(), m.end(), "SEGRETO"))
    for m in RE_PASSWORD.finditer(testo):
        trovati.append((m.start(2), m.end(2), "SEGRETO"))
    for m in RE_TOKEN_ALTA_ENTROPIA.finditer(testo):
        if entropia(m.group()) >= 4.0 and not m.group().isalpha():
            trovati.append((m.start(), m.end(), "SEGRETO"))
    return trovati


def oscura(testo):
    """Sostituisce i dati personali con segnaposto. Restituisce (testo_oscurato, elenco_trovati)."""
    trovati = sorted(_trova(testo))
    # se due regole si sovrappongono, vince la prima (la piu' a sinistra / piu' lunga)
    puliti, fine_prec = [], -1
    for inizio, fine, tipo in sorted(trovati, key=lambda t: (t[0], -(t[1] - t[0]))):
        if inizio >= fine_prec:
            puliti.append((inizio, fine, tipo))
            fine_prec = fine
    risultato, pos = [], 0
    for inizio, fine, tipo in puliti:
        risultato.append(testo[pos:inizio])
        risultato.append(f"[{tipo}]")
        pos = fine
    risultato.append(testo[pos:])
    return "".join(risultato), [(tipo, testo[i:f]) for i, f, tipo in puliti]


if __name__ == "__main__":
    t = " ".join(sys.argv[1:]) or input("Testo da oscurare: ")
    oscurato, trovati = oscura(t)
    print(oscurato)
    print(f"({len(trovati)} dati trovati: {', '.join(tipo for tipo, _ in trovati) or 'nessuno'})")
