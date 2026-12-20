"""Accende il programma vero su una porta libera, con dati temporanei e senza modello."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent


def porta_libera():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Programma:
    def __init__(self):
        self.porta = porta_libera()
        self.url = f"http://127.0.0.1:{self.porta}"
        self.p = None
        # mai la cartella vera: li' ci sono le copie automatiche di chi usa il programma
        dati = os.environ.get("LOCALAPPDATA", "")
        self.dati = None if "anonimizzatore_test_" in dati else tempfile.TemporaryDirectory(prefix="anonimizzatore_test_", ignore_cleanup_errors=True)
        self.uscita = tempfile.TemporaryDirectory(prefix="anonimizzatore_uscita_", ignore_cleanup_errors=True)
        self.accendi()

    def accendi(self):
        ambiente = {**os.environ, "ANONIMIZZATORE_PORTA": str(self.porta), "ANONIMIZZATORE_NO_BROWSER": "1",
                    "ANONIMIZZATORE_MODELLO": str(QUI / "nessun_modello"), "PYTHONDONTWRITEBYTECODE": "1", "ANONIMIZZATORE_NO_F11": "1", "ANONIMIZZATORE_USCITA": self.uscita.name}
        if self.dati:
            ambiente["LOCALAPPDATA"] = self.dati.name
        self.p = subprocess.Popen([sys.executable, "-X", "utf8", str(QUI.parent / "app.py")], env=ambiente,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limite = time.time() + 60
        while True:
            try:
                self.chiedi("/stato")
                return
            except OSError:
                if self.p.poll() is not None or time.time() > limite:
                    raise RuntimeError("Il programma non parte.")
                time.sleep(.1)

    def spegni(self):
        if self.p.poll() is None:
            try:
                self.chiedi("/chiudi", b"")
                self.p.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                self.p.kill()
                self.p.wait()

    def chiedi(self, percorso, dati=None, **intestazioni):
        """(codice, intestazioni, contenuto); dati = bytes, oppure un oggetto da mandare in JSON."""
        h = {k.replace("_", "-"): v for k, v in intestazioni.items()}
        if dati is not None and not isinstance(dati, bytes):
            dati, h["Content-Type"] = json.dumps(dati).encode(), "application/json"
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + percorso, data=dati, headers=h), timeout=120) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
