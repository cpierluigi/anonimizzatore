"""Salvataggio automatico del lavoro in «Modifica» e «Moduli».

Finche' ci sono modifiche non salvate, la pagina manda qui il suo stato ogni pochi secondi. Serve a riprendere
il lavoro se si chiude la scheda, il programma o il PC. Regole:
  - i file stanno in %LOCALAPPDATA%\\Anonimizzatore_personale\\bozze (li toglie anche la disinstallazione);
  - sono cifrati con la protezione di Windows (DPAPI): li legge solo lo stesso utente sullo stesso PC;
  - spariscono quando il PDF viene salvato, quando si eliminano o dopo GIORNI giorni;
  - si puo' spegnere: in quel caso non si scrive niente e le copie esistenti vengono cancellate.
Ogni bozza sono tre file: <id>.pdf, <id>.stato, <id>.info (scritto per ultimo: senza quello la bozza non esiste).
"""
import json
import os
import re
import threading
import time
from pathlib import Path

GIORNI = 7
_blocco = threading.RLock()


def _cartella():
    return Path(os.environ.get("LOCALAPPDATA") or Path(__file__).resolve().parent) / "Anonimizzatore_personale" / "bozze"


def _spento():
    return _cartella().parent / "bozze_spente.txt"


def attivo():
    return os.name == "nt" and not _spento().exists()


def id_valido(id_):
    return isinstance(id_, str) and re.fullmatch(r"[0-9a-f]{12}", id_) is not None


def _dpapi(dati, cifra):
    import ctypes
    from ctypes import wintypes

    class Blocco(ctypes.Structure):
        _fields_ = [("lungo", wintypes.DWORD), ("dati", ctypes.POINTER(ctypes.c_char))]
    dentro = Blocco(len(dati), ctypes.cast(ctypes.c_char_p(dati), ctypes.POINTER(ctypes.c_char)))
    fuori = Blocco()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    libera = ctypes.WinDLL("kernel32").LocalFree
    libera.argtypes = [ctypes.c_void_p]
    funz = crypt.CryptProtectData if cifra else crypt.CryptUnprotectData
    if not funz(ctypes.byref(dentro), None, None, None, None, 1, ctypes.byref(fuori)):      # 1 = mai finestre
        raise OSError("La protezione di Windows non ha funzionato.")
    try:
        return ctypes.string_at(fuori.dati, fuori.lungo)
    finally:
        libera(ctypes.cast(fuori.dati, ctypes.c_void_p))


def _scrivi(p, dati):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(_dpapi(dati, True))
    for k in range(10):
        try:
            tmp.replace(p)
            return
        except PermissionError:                  # antivirus che lo tiene aperto un attimo
            if k == 9:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(.1)


def _leggi(p):
    return _dpapi(p.read_bytes(), False)


def _moduli():
    import modifica
    import moduli
    return {"modifica": modifica, "moduli": moduli}


def salva(r):
    import salva_pdf
    id_, tipo = r.get("id"), r.get("tipo")
    if not id_valido(id_) or tipo not in ("modifica", "moduli"):
        raise ValueError("Bozza non valida.")
    if not attivo():
        return {"attivo": False}
    with _blocco:
        base = _cartella() / id_
        carico = _moduli()[tipo].file_caricati.get(id_)
        if not base.with_suffix(".pdf").exists() or carico and carico.get("cambiato"):
            if carico is None:
                raise salva_pdf.Scaduto()
            _scrivi(base.with_suffix(".pdf"), carico["pdf"])
            carico["cambiato"] = False
        _scrivi(base.with_suffix(".stato"), json.dumps({"stato": r.get("stato"), "immagini": r.get("immagini") or {}}).encode())
        quando = time.time()
        _scrivi(base.with_suffix(".info"), json.dumps({"id": id_, "tipo": tipo, "nome": str(r.get("nome") or "documento.pdf")[:200],
                                                       "quando": quando}).encode())
    return {"attivo": True, "quando": quando}


def elimina(id_):
    if not id_valido(id_):
        raise ValueError("Bozza non valida.")
    with _blocco:
        for est in (".info", ".stato", ".pdf", ".info.tmp", ".stato.tmp", ".pdf.tmp"):      # .info per primo
            (_cartella() / (id_ + est)).unlink(missing_ok=True)
    return {"ok": True}


def _pulisci():
    """Via le bozze scadute e i pezzi rimasti a meta' (per esempio se e' mancata la corrente)."""
    adesso = time.time()
    for p in list(_cartella().glob("*")):
        id_ = p.name.split(".")[0]
        if not id_valido(id_):
            continue
        try:
            info = _cartella() / (id_ + ".info")
            eta = adesso - (info if info.exists() else p).stat().st_mtime
            if eta > (GIORNI * 86400 if info.exists() else 3600):
                elimina(id_)
        except OSError:
            pass


def elenco(tipo=None):
    trovate = []
    with _blocco:
        if attivo() and _cartella().is_dir():
            _pulisci()
            for p in _cartella().glob("*.info"):
                try:
                    info = json.loads(_leggi(p))
                except (OSError, ValueError):     # di un altro utente o rovinata: non si puo' aprire
                    continue
                if tipo in (None, info.get("tipo")):
                    trovate.append(info)
    return {"attivo": attivo(), "giorni": GIORNI, "bozze": sorted(trovate, key=lambda b: -b["quando"])}


def _prendi(id_, est):
    if not id_valido(id_):
        raise ValueError("Bozza non valida.")
    try:
        with _blocco:
            _pulisci()                          # una copia scaduta non si apre, anche se l'elenco non e' stato ancora riletto
            return _leggi(_cartella() / (id_ + est))
    except OSError:
        raise ValueError("Questa copia non c'è più oppure non si può leggere.")


def pdf(id_):
    return _prendi(id_, ".pdf")


def apri(id_):
    """Ricarica il PDF con lo stesso id, come se fosse stato appena aperto, e ridà lo stato della pagina."""
    info, stato = json.loads(_prendi(id_, ".info")), json.loads(_prendi(id_, ".stato"))
    doc = _moduli()[info["tipo"]].carica(info["nome"], pdf(id_), id_)
    return {"doc": doc, **stato, "quando": info["quando"]}


def accendi(si):
    with _blocco:
        if si:
            _spento().unlink(missing_ok=True)
        else:
            _spento().parent.mkdir(parents=True, exist_ok=True)
            _spento().write_text("Salvataggio automatico spento dall'utente.\n", encoding="utf-8")
            for p in list(_cartella().glob("*")):
                if id_valido(p.name.split(".")[0]):
                    p.unlink(missing_ok=True)
    return elenco()
