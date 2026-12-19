"""Aggiorna il programma e i suoi componenti, con copia di sicurezza e ripristino se qualcosa va male.

Lo avvia la pagina «Aggiornamenti» (pulsante «Aggiorna tutto») oppure AGGIORNA.bat.
Passi: scarica e controlla tutto mentre il programma e' ancora acceso -> lo chiude -> salva una copia
dei file che cambiano -> sostituisce -> riavvia -> verifica che risponda e che il modello si carichi.
Se un passo fallisce rimette tutto com'era e riavvia la versione di prima.
Non tocca mai: liste personali, scelta e lingue dell'OCR, documenti.
Qui si usa solo la libreria standard: il programma puo' essere sostituito mentre questo lavora.
"""
import argparse
import contextlib
import ctypes
import datetime
import importlib
import importlib.metadata as md
import io
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
import aggiornamenti  # noqa: E402

PORTA = int(os.environ.get("ANONIMIZZATORE_PORTA", 8771))
BASE = f"http://127.0.0.1:{PORTA}"
DATI = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Anonimizzatore_personale"
FILE_STATO = DATI / "aggiornamento.json"
FILE_BLOCCO = DATI / "aggiornamento.lock"
SENZA_FINESTRA = 0x08000000
COMPONENTI = {"modello": "Modello dell'IA", "privacy-filter": "Privacy Filter", "torch": "PyTorch", "python-docx": "python-docx"}
TORCH = ["--index-url", "https://download.pytorch.org/whl/cpu"]


class Errore(Exception):
    """Errore spiegato in italiano: si mostra cosi' com'e'."""


# ------------------------------------------------------------ stato (lo legge la pagina)
stato = {}


def di(passo, **altro):
    stato.update(passo=passo, **altro)
    if sys.stdout is not None:
        print("  " + passo, flush=True)
    DATI.mkdir(parents=True, exist_ok=True)
    tmp = FILE_STATO.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(stato, ensure_ascii=False), encoding="utf-8")
    for _ in range(20):                          # la pagina potrebbe leggerlo proprio adesso
        try:
            tmp.replace(FILE_STATO)
            return
        except PermissionError:
            time.sleep(.05)
    tmp.unlink(missing_ok=True)


@contextlib.contextmanager
def uno_alla_volta():
    """Un solo aggiornamento per volta su questo PC (il blocco sparisce da solo se il processo muore)."""
    DATI.mkdir(parents=True, exist_ok=True)
    with open(FILE_BLOCCO, "a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Errore("C'è già un aggiornamento in corso.")
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def in_corso():
    try:
        with uno_alla_volta():
            return False
    except Errore:
        return True


def leggi_stato():
    """Stato dell'ultimo aggiornamento di QUESTA copia del programma ({} se non ce n'e')."""
    try:
        s = json.loads(FILE_STATO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if s.get("cartella") != str(QUI):
        return {}
    if s.get("stato") == "lavoro" and not in_corso():
        s.update(stato="errore", messaggio="L'aggiornamento si è interrotto. Se il programma non funziona bene, "
                                           "rilancia SCARICA_E_INSTALLA.bat: liste e modello restano.")
    return s


# ------------------------------------------------------------ programma acceso / spento
def chiedi(percorso, dati=None, attesa=5):
    req = urllib.request.Request(BASE + percorso, data=dati)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=attesa) as r:
        return r.read()


def stato_programma():
    try:
        s = json.loads(chiedi("/stato"))
        return s if "pronto" in s else None
    except Exception:
        return None


def aspetta_fine(pid, secondi):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x00100000, False, int(pid))           # SYNCHRONIZE
    if not h:
        return True
    try:
        return k.WaitForSingleObject(h, int(secondi * 1000)) == 0
    finally:
        k.CloseHandle(h)


def chiudi_programma():
    s = stato_programma()
    if s is None:
        return
    chiedi("/chiudi", b"")
    if s.get("pid"):
        if not aspetta_fine(s["pid"], 90):
            raise Errore("Il programma non si è chiuso: forse sta ancora lavorando su un documento. Riprova quando ha finito.")
        return
    fine = time.time() + 60
    while stato_programma() is not None:
        if time.time() > fine:
            raise Errore("Il programma non si è chiuso. Chiudilo e riprova.")
        time.sleep(.5)
    time.sleep(3)


class _Attesa(BaseHTTPRequestHandler):
    """Mentre il programma e' chiuso rispondo io, cosi' la pagina continua a mostrare a che punto siamo."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/aggiornamenti/stato":
            tipo, corpo = "application/json", json.dumps(stato, ensure_ascii=False)
        else:
            tipo, corpo = "text/html", ("<!DOCTYPE html><meta charset='utf-8'><meta http-equiv='refresh' content='3'>"
                                        "<p style='font:18px Segoe UI;margin:60px'>🔄 Aggiornamento in corso: la pagina si riapre da sola.</p>")
        dati = corpo.encode("utf-8")
        self.send_response(200 if self.path != "/stato" else 503)
        self.send_header("Content-Type", tipo + "; charset=utf-8")
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dati)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


@contextlib.contextmanager
def pagina_di_attesa():
    server = None
    try:
        server = _Server(("127.0.0.1", PORTA), _Attesa)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    except OSError:
        pass                                     # pazienza: la pagina riprova da sola
    try:
        yield
    finally:
        if server:
            server.shutdown()
            server.server_close()


def riavvia():
    """Riapre il programma con AVVIA.bat (che sistema anche le librerie) e aspetta che risponda."""
    amb = {**os.environ, "ANONIMIZZATORE_NO_BROWSER": "1", "ANON_VENV": sys.prefix}
    fine = time.time() + 90
    while time.time() < fine:
        try:
            # niente finestre ne' tubi: il programma resta acceso dopo questo processo
            subprocess.run(f'cmd /d /s /c ""{QUI / "AVVIA.bat"}""', env=amb, cwd=tempfile.gettempdir(), creationflags=SENZA_FINESTRA,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2400)
        except subprocess.TimeoutExpired:
            return None
        for _ in range(60):
            s = stato_programma()
            if s:
                return s
            time.sleep(.5)
    return None


def verifica(errore_prima, cosa):
    s = riavvia()
    if s is None:
        raise Errore("La versione nuova non si è avviata.")
    for pagina in ("/", "/modifica", "/moduli", "/aggiornamenti"):
        chiedi(pagina, attesa=30)
    di("Controllo che il modello si carichi…")
    fine = time.time() + 600
    while s and not s["pronto"] and not s["errore"] and time.time() < fine:
        time.sleep(1)
        s = stato_programma()
    if s is None:
        raise Errore("La versione nuova si è chiusa da sola.")
    if s["pronto"]:
        return
    e = s["errore"] or "il modello non si è caricato in tempo"
    if e == errore_prima or (e.startswith("Manca il modello") and "modello" not in cosa):
        return                                   # era cosi' anche prima: non dipende dall'aggiornamento
    raise Errore(f"Dopo l'aggiornamento il riconoscimento dei nomi non funziona ({e}).")


# ------------------------------------------------------------ scaricamenti (a programma ancora acceso)
def scarica_zip(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "anonimizzatore-locale"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dati = r.read(300 * 1024 ** 2)
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        radice = dest.resolve()
        for nome in z.namelist():
            if radice not in (dest / nome).resolve().parents:
                raise Errore("Il file scaricato non è valido.")
        z.extractall(dest)                       # controlla anche che ogni file sia integro
    cartelle = [p for p in dest.iterdir() if p.is_dir()]
    if len(cartelle) != 1:
        raise Errore("Il file scaricato non è valido.")
    return cartelle[0]


def prepara_programma(sha, tmp):
    src = scarica_zip(f"https://github.com/{aggiornamenti.REPO}/archive/{sha}.zip", tmp / "programma")
    for nome in ("app.py", "documenti.py", "anonimizza.html", "AVVIA.bat"):
        if not (src / nome).is_file():
            raise Errore("La versione scaricata è incompleta.")
    for p in src.glob("*.py"):
        try:
            compile(p.read_bytes(), p.name, "exec")
        except SyntaxError:
            raise Errore(f"La versione scaricata ha un errore ({p.name}).")
    return src


def prepara_modello():
    from huggingface_hub import snapshot_download
    if shutil.disk_usage(QUI).free < 7 * 1024 ** 3:
        raise Errore("Servono almeno 7 GB liberi per il modello nuovo.")
    tmp = QUI / "modello_scaricamento"
    fatto = threading.Event()

    def avanza():
        while not fatto.wait(3):
            with contextlib.suppress(OSError):
                gb = sum(p.stat().st_size for p in tmp.rglob("*") if p.is_file()) / 1e9
                di(f"Scarico il modello (circa 2,8 GB): {gb:.1f} GB…".replace(f"{gb:.1f}", f"{gb:.1f}".replace(".", ",")))
    t = threading.Thread(target=avanza, daemon=True)
    t.start()
    try:
        snapshot_download(repo_id="openai/privacy-filter", local_dir=str(tmp), allow_patterns=["original/*"])
    finally:
        fatto.set()
        t.join()
    if not (tmp / "original" / "config.json").is_file():
        raise Errore("Il modello scaricato è incompleto.")
    return tmp / "original"


# ------------------------------------------------------------ sostituzioni (a programma chiuso)
def nome_nuovo(base):
    base = f"{base}_{datetime.datetime.now():%Y-%m-%d_%H%M%S}"
    p, n = QUI / base, 2
    while p.exists():
        p, n = QUI / f"{base}_{n}", n + 1
    return p


def _intoccabile(rel):
    """Dati dell'utente e parti che hanno un loro aggiornamento."""
    primo = rel.parts[0].lower()
    return (primo in ("modello", ".git", "venv") or primo.startswith(("liste_personali", "lingue_ocr.json", "_vecchio_"))
            or (primo == "tessdata" and (QUI / rel).exists())
            or (primo == "privacy-filter" and (QUI / "privacy-filter" / "pyproject.toml").exists()))


def copia_intera(da, a):
    """Un file e' sempre quello vecchio o quello nuovo, mai a meta' (anche se manca la corrente)."""
    a.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.with_name(a.name + ".nuovo")
    shutil.copyfile(da, tmp)
    for k in range(20):
        try:
            tmp.replace(a)
            return
        except PermissionError:                  # antivirus o NAS che lo tengono aperto un attimo
            if k == 19:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(.25)


def installa_programma(src, sha, annulla):
    (src / ".versione-github").write_text(sha + "\n", encoding="ascii")
    cambiati, nuovi = [], []
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if not p.is_file() or _intoccabile(rel):
            continue
        dest = QUI / rel
        if not dest.exists():
            nuovi.append(rel)
        elif dest.read_bytes() != p.read_bytes():
            cambiati.append(rel)
    vecchio = nome_nuovo("_vecchio")
    vecchio.mkdir()
    for rel in cambiati:
        (vecchio / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(QUI / rel, vecchio / rel)

    def indietro():
        for rel in cambiati:
            if not (QUI / rel).exists() or (QUI / rel).read_bytes() != (vecchio / rel).read_bytes():
                copia_intera(vecchio / rel, QUI / rel)
        for rel in nuovi:
            (QUI / rel).unlink(missing_ok=True)
        shutil.rmtree(vecchio, ignore_errors=True)
    annulla.append(indietro)
    for rel in cambiati + nuovi:
        copia_intera(src / rel, QUI / rel)
    return vecchio.name


def scambia(nuovo, nome, annulla):
    """Mette la cartella nuova al posto di quella vecchia, che resta col nome «<nome>_vecchio_<data>»."""
    dest = QUI / nome
    vecchio = nome_nuovo(nome + "_vecchio") if dest.exists() else None
    if vecchio:
        dest.rename(vecchio)

    def indietro():
        shutil.rmtree(dest, ignore_errors=True)
        if vecchio:
            vecchio.rename(dest)
    annulla.append(indietro)
    shutil.move(str(nuovo), str(dest))
    return vecchio and vecchio.name


def pip(*argomenti):
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *argomenti], cwd=tempfile.gettempdir(),
                       capture_output=True, stdin=subprocess.DEVNULL, creationflags=SENZA_FINESTRA)
    if r.returncode:
        righe = (r.stderr or r.stdout).decode("utf-8", "replace").strip().splitlines()
        raise Errore("Installazione non riuscita" + (f": {righe[-1][:200]}" if righe else "."))


def versione(nome):
    importlib.invalidate_caches()
    try:
        return md.version(nome)
    except md.PackageNotFoundError:
        return None


def installa_filtro(nuovo, annulla):
    cartella = str(QUI / "privacy-filter")
    # all'indietro si va dal fondo: prima torna la cartella di prima, poi si reinstalla da quella
    annulla.append(lambda: os.path.isdir(cartella) and pip(cartella))
    vecchio = scambia(nuovo, "privacy-filter", annulla)
    pip(cartella)
    return "Privacy Filter aggiornato" + (f" (quello di prima è in {vecchio})" if vecchio else "")


def aggiorna_libreria(nome, annulla):
    prima, extra = versione(nome), TORCH if nome == "torch" else []
    if prima:
        annulla.append(lambda: versione(nome) == prima or pip(f"{nome}=={prima.split('+')[0]}", *extra))
    pip("--upgrade", nome, *extra)
    dopo = versione(nome)
    return f"{prima} → {dopo}" if dopo != prima else f"già all'ultima versione adatta a questo PC ({dopo})"


# ------------------------------------------------------------ il lavoro intero
def torna_indietro(annulla):
    problemi = []
    while annulla:
        try:
            annulla.pop()()
        except Exception as e:
            problemi.append(f"{type(e).__name__}: {e}")
    return problemi


def spiega(e):
    if isinstance(e, Errore):
        return str(e)
    if isinstance(e, (urllib.error.URLError, TimeoutError)) or "Connect" in type(e).__name__:
        return "Non riesco a scaricare: controlla la connessione a internet."
    if isinstance(e, PermissionError):
        return "Non ho il permesso di scrivere nella cartella del programma."
    return f"Errore imprevisto ({type(e).__name__}: {e})."


def numero_di(cartella):
    """« alla versione 1.1», letto dai file nuovi."""
    try:
        m = re.search(r'^VERSIONE = "([0-9.]+)"', (cartella / "versione.py").read_text(encoding="utf-8"), re.M)
        return f" alla versione {m.group(1)}" if m else ""
    except OSError:
        return ""


def lavora(sha, cosa):
    """sha: versione del programma da installare (o None); cosa: componenti da aggiornare. True se e' andato bene."""
    stato.clear()
    stato.update(cartella=str(QUI), stato="lavoro", passo="", fatti=[], messaggio="")
    annulla, spento, tmp = [], False, Path(tempfile.mkdtemp(prefix="anonimizzatore_"))
    prima = stato_programma()
    errore_prima = prima and prima.get("errore")
    try:
        di("Preparo l'aggiornamento…")
        prova = QUI / f".prova_{os.getpid()}"
        prova.write_bytes(b"")                   # cartella in sola lettura: lo scopro prima di chiudere il programma
        prova.unlink()
        src = filtro = modello = None
        if sha:
            di("Scarico la versione nuova del programma…")
            src = prepara_programma(sha, tmp)
        if "privacy-filter" in cosa:
            di("Scarico Privacy Filter…")
            filtro = scarica_zip("https://github.com/openai/privacy-filter/archive/refs/heads/main.zip", tmp / "filtro")
        if "modello" in cosa:
            di("Scarico il modello (circa 2,8 GB)…")
            modello = prepara_modello()

        di("Chiudo il programma…")
        chiudi_programma()
        spento = True
        fatti = []
        with pagina_di_attesa():
            if src:
                di("Salvo una copia dei file e installo la versione nuova…")
                fatti.append(f"Programma aggiornato{numero_di(src)} (i file di prima sono in {installa_programma(src, sha, annulla)})")
            if filtro:
                di("Installo Privacy Filter…")
                fatti.append(installa_filtro(filtro, annulla))
            for nome in ("torch", "python-docx"):
                if nome in cosa:
                    di(f"Aggiorno {COMPONENTI[nome]}…" + (" Può volerci qualche minuto." if nome == "torch" else ""))
                    fatti.append(f"{COMPONENTI[nome]}: {aggiorna_libreria(nome, annulla)}")
            if modello:
                di("Metto il modello nuovo…")
                vecchio = scambia(modello, "modello", annulla)
                fatti.append("Modello aggiornato" + (f" (quello di prima è in {vecchio}: cancellalo quando vuoi)" if vecchio else ""))
            di("Riavvio il programma…")
        verifica(errore_prima, cosa)
        annulla.clear()
        di("Finito.", stato="fatto", fatti=fatti, messaggio="Aggiornamento completato.")
        return True
    except Exception as e:
        motivo = spiega(e)
        if not spento:
            if prima and stato_programma() is None:
                riavvia()
            di("Fermo.", stato="errore", messaggio=motivo + " Il programma è rimasto com'era.")
            return False
        di("Qualcosa non va: rimetto tutto com'era…", messaggio=motivo)
        with contextlib.suppress(Exception):
            chiudi_programma()
        with pagina_di_attesa():
            problemi = torna_indietro(annulla)
        acceso = riavvia()
        di("Fermo.", stato="errore", messaggio=motivo + (
            " Ho provato a rimettere tutto com'era, ma non del tutto (" + "; ".join(problemi) + "). Rilancia SCARICA_E_INSTALLA.bat: liste e modello restano."
            if problemi else " Ho rimesso la versione di prima." + ("" if acceso else " Riaprila con AVVIA.bat.")))
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if "modello" in cosa:
            shutil.rmtree(QUI / "modello_scaricamento", ignore_errors=True)


def avvia_in_sottofondo(sha, cosa):
    """Chiamato dal programma: lancia questo file come processo separato, che sopravvive alla chiusura del programma."""
    python = Path(sys.executable).with_name("python.exe")
    comando = [str(python if python.exists() else sys.executable), "-B", "-X", "utf8", str(QUI / "aggiorna.py"), "--lavoro", *cosa]
    if sha:
        comando += ["--programma", sha]
    with contextlib.suppress(OSError):
        FILE_STATO.unlink()
    subprocess.Popen(comando, cwd=tempfile.gettempdir(), creationflags=SENZA_FINESTRA | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def a_mano():
    """AGGIORNA.bat: stessa cosa, dalla finestra nera."""
    print("\n  Controllo le versioni (serve internet)...\n")
    risultati = aggiornamenti.controlla()
    for r in risultati:
        print(f"  [{r['stato']:<12}] {r['nome']}: installata {r['installata'] or '-'} · ultima {r['ultima'] or '-'}\n                 {r['nota']}")
        for nota in r.get("novita", []):
            print("    -", nota)
    da_fare = [r for r in risultati if r.get("proposto")]
    if not da_fare:
        print("\n  Niente da aggiornare.")
        return
    print("\n  Da aggiornare: " + ", ".join(r["nome"] for r in da_fare))
    if not input("  Aggiorno tutto? Il programma, se è aperto, viene chiuso e riaperto. (s/n) ").strip().lower().startswith("s"):
        print("  Non ho cambiato niente.")
        return
    sha = next((r["sha"] for r in da_fare if r.get("programma")), None)
    with uno_alla_volta():
        lavora(sha, [r["id"] for r in da_fare if not r.get("programma")])
    print("\n  " + stato["messaggio"])
    for f in stato["fatti"]:
        print("   -", f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lavoro", nargs="*", choices=list(COMPONENTI))
    ap.add_argument("--programma")
    arg = ap.parse_args()
    try:
        if arg.lavoro is None:
            return a_mano()
        if arg.programma and not re.fullmatch("[0-9a-f]{40}", arg.programma):
            raise Errore("Versione non valida.")
        with uno_alla_volta():
            lavora(arg.programma, arg.lavoro)
    except Errore as e:
        print("  " + str(e))


if __name__ == "__main__":
    main()
