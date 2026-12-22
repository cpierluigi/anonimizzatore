"""Controllo degli aggiornamenti: confronta cio' che e' installato con le ultime versioni pubblicate.

Usa internet SOLO quando lo chiedi tu (pulsante nella pagina o AGGIORNA.bat). A installare ci pensa aggiorna.py.
Non manda nulla dei tuoi documenti: chiede le versioni e le note pubbliche a
PyPI (librerie Python), GitHub (programma e Privacy Filter) e Hugging Face (modello).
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
                     "Quando una versione nuova sarà provata, arriverà con l'aggiornamento del programma.")
    return r


def _rapidocr():
    r = _pypi("rapidocr", "RapidOCR con PP-OCRv6 (lettura delle scansioni)")
    if r["stato"] == "aggiornabile":
        r["stato"] = "bloccata"
        r["nota"] = "tenuta apposta alla versione provata. Quella nuova arriverà con un aggiornamento del programma."
    elif r["stato"] == "manca":
        r["nota"] = "si installa da sola alla prossima apertura con internet; intanto uso Tesseract"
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
        stato, nota = "manca", "il modello non c'è ancora: si scarica con l'aggiornamento (2,8 GB)"
    elif remoto is None or inst == remoto:
        stato, nota = "ok", f"uguale a quello pubblicato (aggiornato su Hugging Face il {data})"
    else:
        stato, nota = "aggiornabile", f"il modello pubblicato è diverso da quello che hai (pubblicato il {data})"
    return {"nome": "Modello openai/privacy-filter", "installata": gb(inst), "ultima": gb(remoto), "stato": stato, "nota": nota}


# Controllo manuale. Nessuna lettura dei documenti o delle liste personali.
REPO = "cpierluigi/anonimizzatore"
API = "https://api.github.com/repos/" + REPO


def versione_locale():
    try:
        sha = (QUI / ".versione-github").read_text(encoding="ascii").strip()
        if re.fullmatch("[a-f0-9]{40}", sha):
            return sha
    except (OSError, UnicodeError):
        pass
    return None


def _numero(sorgente):
    """Il numero scritto in versione.py; None per le versioni di prima, che non l'avevano."""
    m = re.search(r'^VERSIONE = "([0-9]+(?:\.[0-9]+){1,2})"', sorgente, re.M)
    return m and m.group(1)


def _file_programma(tree):
    """Confronto locale dei sorgenti al primo livello. Gestisce anche checkout CRLF."""
    import hashlib
    if tree.get("truncated"):
        raise ValueError("Elenco parziale")
    nomi = {f["path"]: f["sha"] for f in tree["tree"]
            if f["type"] == "blob" and re.fullmatch(r"[a-zA-Z0-9_-]+\.(?:py|html|ps1|bat|css|js)", f["path"], re.I)}
    if not {"app.py", "anonimizza.html", "documenti.py"} <= nomi.keys():
        raise ValueError("Elenco non valido")
    diversi = []
    for nome, sha in nomi.items():
        p = QUI / nome
        if not p.is_file():
            p = QUI / "pubblico" / nome          # copia di lavoro: i file di installazione stanno li'
        if not p.is_file() or p.is_symlink() or p.stat().st_size > 8 * 1024**2:
            diversi.append(nome)
            continue
        data = p.read_bytes()
        def blob(b):
            return hashlib.sha1(b"blob " + str(len(b)).encode() + b"\0" + b).hexdigest()
        if sha not in (blob(data), blob(data.replace(b"\r\n", b"\n"))):
            diversi.append(nome)
    return sorted(diversi)


def programma():
    locale = versione_locale()
    from versione import VERSIONE
    r = dict(programma=True, nome="Anonimizzatore", numero=VERSIONE, numero_ultima=None, installata=locale and locale[:8],
             ultima=None, stato="errore", nota="GitHub non raggiungibile. Riprova più tardi.",
             novita=[], diversi=[], sha=None, proposto=False, possibile=False)
    try:
        elenco = json.loads(_get(API + "/commits?sha=main&per_page=30"))
        sha = elenco[0]["sha"]
        if not re.fullmatch("[0-9a-f]{40}", sha):
            raise ValueError("Versione non valida")
        r.update(sha=sha, ultima=sha[:8], data=elenco[0]["commit"]["committer"]["date"][:10])
        recenti = [x["sha"] for x in elenco]
        tree = json.loads(_get(API + "/git/trees/" + sha))
        diversi = _file_programma(tree)
        r["diversi"] = diversi
        if locale == sha and not diversi:
            r.update(stato="ok", nota="Hai l'ultima versione.")
        elif locale == sha:
            r.update(stato="diversa", nota="Hai l'ultima versione, ma alcuni file sono stati modificati su questo PC. "
                                           "Se aggiorni tornano quelli originali (dei tuoi resta una copia).")
        elif not locale:
            r.update(stato="diversa" if diversi else "coincide",
                     proposto=bool(diversi),
                     nota="È diversa da quella installata. Dei file di prima resta una copia." if diversi else "Hai l'ultima versione.")
        else:
            if locale in recenti:
                stato = "ahead"
            else:
                try:
                    stato = json.loads(_get(API + "/compare/" + locale + "..." + sha + "?per_page=1"))["status"]
                except Exception:
                    stato = "unknown"
            if stato == "ahead":
                r.update(stato="aggiornabile", nota="Dei file di prima resta una copia.", proposto=True)
            elif stato == "behind":              # appena pubblicata: GitHub per un minuto indica ancora quella di prima
                r.update(stato="ok", nota="Hai l'ultima versione.", ultima=locale[:8], sha=locale, data=None, diversi=[])
            else:
                r.update(stato="diversa", nota="È diversa da quella installata. Dei file di prima resta una copia.", proposto=True)
        r["possibile"] = r["stato"] in ("aggiornabile", "diversa")
        if (QUI / ".git").exists():              # cartella di lavoro di chi sviluppa il programma: i file nuovi nascono qui
            if r["possibile"]:
                r["stato"] = "origine"
                r["nota"] = "Questa è la cartella da cui si pubblica il programma: i suoi file non si sostituiscono da qui."
            r.update(possibile=False, proposto=False)
        if any(x["path"] == "versione.py" for x in tree["tree"]):
            try:
                r["numero_ultima"] = _numero(_get(f"https://raw.githubusercontent.com/{REPO}/{r['sha']}/versione.py").decode("utf-8-sig"))
            except Exception:
                pass                             # resta la data
        if any(x["path"] == "NOVITA.md" for x in tree["tree"]):
            try:
                testo = _get(f"https://raw.githubusercontent.com/{REPO}/{sha}/NOVITA.md").decode("utf-8-sig")
                p = QUI / "NOVITA.md"
                lette = set(p.read_text(encoding="utf-8-sig").splitlines()) if p.is_file() else set()
                r["novita"] = [s[2:][:400] for s in testo.splitlines() if s.startswith("- ") and s not in lette][:12]
            except Exception:
                r["nota"] += " Note sulle funzioni non disponibili."
    except Exception as e:
        r.update(stato="errore", nota=f"Controllo GitHub incompleto ({type(e).__name__}). Riprova più tardi.")
    return r


def controlla():
    """Elenco delle versioni. «possibile» = si puo' aggiornare dalla pagina; «proposto» = gia' selezionato."""
    elenco = [
        programma(),
        {"id": "modello", **_modello()},
        {"id": "privacy-filter", **_privacy_filter()},
        {"id": "torch", **_pypi("torch", "PyTorch (motore dell'IA)", "c'è una versione nuova (scarica circa 200 MB)")},
        {"id": "pymupdf", **_pymupdf()},
        {"id": "rapidocr", **_rapidocr()},
        {"id": "python-docx", **_pypi("python-docx", "python-docx (file Word)")},
    ]
    for r in elenco[1:]:
        r["possibile"] = r["proposto"] = r["stato"] == "aggiornabile" or (r["id"] == "modello" and r["stato"] == "manca")
    return elenco


if __name__ == "__main__":
    for r in controlla():
        print(r)
