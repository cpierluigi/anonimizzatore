"""Controllo degli aggiornamenti: confronta cio' che e' installato con le ultime versioni pubblicate.

Usa internet SOLO quando lo chiedi tu (pulsante nella pagina o AGGIORNA.bat).
Non manda nulla dei tuoi documenti: chiede solo i numeri di versione pubblici a
PyPI (librerie Python), GitHub (codice di Privacy Filter) e Hugging Face (modello).
"""
import importlib.metadata as md
import json
import re
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent
PYMUPDF_SICURA = "2.3"      # versione provata con il rimedio di spezza_testo.py (18/12/2026)
TIMEOUT = 15


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "anonimizzatore-locale"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def _num(v):
    """'2.16.0+cpu' -> (2, 16, 0)"""
    return tuple(int(x) for x in re.findall(r"\d+", v.split("+")[0])[:3])


def _installata(nome):
    try:
        return md.version(nome)
    except md.PackageNotFoundError:
        return None


def _pypi(nome, descrizione, nota_aggiorna=""):
    inst = _installata(nome)
    try:
        ultima = json.loads(_get(f"https://pypi.org/pypi/{nome}/json"))["info"]["version"]
    except Exception as e:
        return {"nome": descrizione, "installata": inst, "ultima": None, "stato": "errore", "nota": f"non raggiungibile ({type(e).__name__})"}
    if inst is None:
        stato, nota = "manca", "non installata: lancia INSTALLA.bat"
    elif _num(inst) >= _num(ultima):
        stato, nota = "ok", "aggiornata"
    else:
        stato, nota = "aggiornabile", nota_aggiorna or "c'è una versione nuova"
    return {"nome": descrizione, "installata": inst, "ultima": ultima, "stato": stato, "nota": nota}


def _pymupdf():
    r = _pypi("pymupdf", "PyMuPDF (lettura e cancellazione nei PDF)")
    if r["stato"] == "aggiornabile":
        r["stato"] = "bloccata"
        r["nota"] = (f"tenuta apposta alla {PYMUPDF_SICURA}, l'ultima provata a fondo sulle cancellazioni. "
                     "Le versioni nuove vanno provate prima (AGGIORNA.bat lo chiede a parte).")
    return r


def _privacy_filter():
    locale = QUI / "privacy-filter" / "pyproject.toml"
    m = re.search(r'^version\s*=\s*"([^"]+)"', locale.read_text(encoding="utf-8"), re.M) if locale.exists() else None
    inst = m.group(1) if m else None
    try:
        remoto = _get("https://raw.githubusercontent.com/openai/privacy-filter/main/pyproject.toml").decode("utf-8")
        ultima = re.search(r'^version\s*=\s*"([^"]+)"', remoto, re.M).group(1)
        commit = json.loads(_get("https://api.github.com/repos/openai/privacy-filter/commits?per_page=1"))[0]
        data = commit["commit"]["committer"]["date"][:10]
    except Exception as e:
        return {"nome": "OpenAI Privacy Filter (codice)", "installata": inst, "ultima": None, "stato": "errore",
                "nota": f"GitHub non raggiungibile ({type(e).__name__})"}
    if inst is None:
        return {"nome": "OpenAI Privacy Filter (codice)", "installata": None, "ultima": ultima, "stato": "manca",
                "nota": "cartella privacy-filter assente: rimettila (o lancia INSTALLA.bat)"}
    stato = "ok" if _num(inst) >= _num(ultima) else "aggiornabile"
    return {"nome": "OpenAI Privacy Filter (codice)", "installata": inst, "ultima": ultima, "stato": stato,
            "nota": f"ultima modifica su GitHub: {data}" + ("" if stato == "ok" else " · nuova versione del codice")}


def _modello():
    locale = QUI / "modello" / "model.safetensors"
    inst = locale.stat().st_size if locale.exists() else None
    try:
        info = json.loads(_get("https://huggingface.co/api/models/openai/privacy-filter?blobs=true"))
        remoto = next((s.get("size") for s in info.get("siblings", []) if s["rfilename"] == "original/model.safetensors"), None)
        data = (info.get("lastModified") or "")[:10]
    except Exception as e:
        return {"nome": "Modello openai/privacy-filter", "installata": None, "ultima": None, "stato": "errore",
                "nota": f"Hugging Face non raggiungibile ({type(e).__name__})"}
    gb = lambda n: f"{n / 1e9:.2f} GB" if n else "—"
    if inst is None:
        stato, nota = "manca", "modello assente: lancia INSTALLA.bat"
    elif remoto is None or inst == remoto:
        stato, nota = "ok", f"uguale a quello pubblicato (aggiornato su Hugging Face il {data})"
    else:
        stato, nota = "aggiornabile", f"il modello pubblicato è diverso da quello che hai (pubblicato il {data})"
    return {"nome": "Modello openai/privacy-filter", "installata": gb(inst), "ultima": gb(remoto), "stato": stato, "nota": nota}


def controlla():
    return [
        _modello(),
        _privacy_filter(),
        _pypi("torch", "PyTorch (motore dell'IA)", "nuova versione: di solito sicura da aggiornare"),
        _pymupdf(),
        _pypi("python-docx", "python-docx (file Word)"),
    ]


if __name__ == "__main__":
    for r in controlla():
        print(r)
