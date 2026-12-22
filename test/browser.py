"""Guida Chrome o Edge (gia' installati) dai test, senza librerie: protocollo DevTools su WebSocket."""
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

PROGRAMMI = [Path(os.environ.get(v, "C:/")) / f for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
             for f in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]


def trova():
    return next((p for p in PROGRAMMI if p.is_file()), None)


class _Filo:
    def __init__(self, url):
        _, _, host, percorso = url.split("/", 3)
        nome, porta = host.split(":")
        self.s = socket.create_connection((nome, int(porta)), timeout=60)
        chiave = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{percorso} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {chiave}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        if b"101" not in self.f.readline():
            raise RuntimeError("Il browser non accetta il collegamento.")
        while self.f.readline().strip():
            pass

    def manda(self, testo):
        d, m = testo.encode(), os.urandom(4)
        n = len(d)
        testa = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n) if n < 65536
                                 else bytes([0xFF]) + struct.pack(">Q", n))
        chiave = (m * (n // 4 + 1))[:n]
        self.s.sendall(testa + m + (int.from_bytes(d, "big") ^ int.from_bytes(chiave, "big")).to_bytes(n, "big"))

    def ricevi(self):
        tutto = b""
        while True:
            a, b = self.f.read(2)
            n = b & 127
            n = struct.unpack(">H", self.f.read(2))[0] if n == 126 else struct.unpack(">Q", self.f.read(8))[0] if n == 127 else n
            pezzo = self.f.read(n)
            if a & 15 == 8:
                raise RuntimeError("Il browser ha chiuso il collegamento.")
            if a & 15 in (0, 1):
                tutto += pezzo
                if a & 128:
                    return tutto.decode()


class Browser:
    def __init__(self):
        self.cartella = Path(tempfile.mkdtemp(prefix="anonimizzatore_browser_"))
        self.scaricati = self.cartella / "scaricati"
        self.scaricati.mkdir()
        self.p = subprocess.Popen([str(trova()), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.cartella / 'profilo'}",
                                   "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                                   "--window-size=1400,900", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        f, limite = self.cartella / "profilo" / "DevToolsActivePort", time.time() + 40
        while not (f.exists() and f.read_text().strip()):
            if time.time() > limite:
                self.chiudi()
                raise RuntimeError("Il browser non parte.")
            time.sleep(.1)
        self.porta = int(f.read_text().split()[0])

    def scheda(self, url):
        r = urllib.request.Request(f"http://127.0.0.1:{self.porta}/json/new?about:blank", method="PUT")
        return Scheda(self, json.load(urllib.request.urlopen(r, timeout=30)), url)

    def aperta_da_sola(self, pezzo, secondi=40):
        """Una scheda aperta dal programma, per esempio passando il PDF a un altro strumento."""
        limite = time.time() + secondi
        while time.time() < limite:
            for i in json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.porta}/json/list", timeout=30)):
                if i["type"] == "page" and pezzo in i["url"]:
                    return Scheda(self, i, None)
            time.sleep(.1)
        raise AssertionError(f"Nessuna scheda con {pezzo}")

    def chiudi(self):
        # solo il browser aperto da questi test, con i suoi figli
        subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True)
        try:
            self.p.wait(timeout=60)
        except subprocess.TimeoutExpired:                # PC molto occupato: finira' da solo
            pass
        for _ in range(40):
            shutil.rmtree(self.cartella, ignore_errors=True)
            if not self.cartella.exists():
                return
            time.sleep(.25)


class Scheda:
    def __init__(self, browser, info, url):
        self.b, self.id, self.n, self.errori, self.domande, self.risposta = browser, info["id"], 0, [], [], True
        self.filo = _Filo(info["webSocketDebuggerUrl"])
        for m in ("Page.enable", "Runtime.enable", "DOM.enable"):
            self.fai(m)
        self.fai("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(browser.scaricati))
        if url:
            self.vai(url)

    def fai(self, metodo, **parametri):
        self.n += 1
        mio = self.n
        self.filo.manda(json.dumps({"id": mio, "method": metodo, "params": parametri}))
        while True:
            m = json.loads(self.filo.ricevi())
            if m.get("method") == "Runtime.exceptionThrown":
                d = m["params"]["exceptionDetails"]
                self.errori.append(d.get("exception", {}).get("description") or d["text"])
            elif m.get("method") == "Page.javascriptDialogOpening":
                self.domande.append(m["params"]["message"])
                self.n += 1
                self.filo.manda(json.dumps({"id": self.n, "method": "Page.handleJavaScriptDialog", "params": {"accept": self.risposta}}))
            elif m.get("id") == mio:
                if "error" in m:
                    raise RuntimeError(f"{metodo}: {m['error']['message']}")
                return m["result"]

    def vai(self, url):
        self.fai("Page.navigate", url=url)
        self.aspetta("location.href!=='about:blank'&&document.readyState==='complete'")

    def js(self, codice):
        r = self.fai("Runtime.evaluate", expression=codice, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(codice + " -> " + r["exceptionDetails"].get("exception", {}).get("description", "errore"))
        return r["result"].get("value")

    def aspetta(self, codice, secondi=40):
        limite, ultimo = time.time() + secondi, None
        while time.time() < limite:
            try:
                ultimo = self.js(codice)
                if ultimo or ultimo == {}:              # {} = un elemento della pagina
                    return ultimo
            except RuntimeError as e:             # la pagina sta cambiando
                ultimo = e
            time.sleep(.1)
        raise AssertionError(f"Non e' successo in {secondi} secondi: {codice} ({ultimo})")

    def file(self, selettore, percorso):
        nodo = self.fai("DOM.querySelector", nodeId=self.fai("DOM.getDocument")["root"]["nodeId"], selector=selettore)["nodeId"]
        self.fai("DOM.setFileInputFiles", nodeId=nodo, files=[str(percorso)])

    def clic(self, selettore):
        """Clic vero del mouse in mezzo all'elemento."""
        x, y = self.js(f"(e=>{{e.scrollIntoView({{block:'nearest'}});const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})(document.querySelector({json.dumps(selettore)}))")
        self.punto(x, y)

    def punto(self, x, y):
        for tipo in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.fai("Input.dispatchMouseEvent", type=tipo, x=x, y=y, button="none" if tipo == "mouseMoved" else "left", clickCount=1)

    def scrivi(self, testo):
        self.fai("Input.insertText", text=testo)

    def scaricato(self, nome, secondi=40):
        p, limite = self.b.scaricati / nome, time.time() + secondi
        while time.time() < limite:
            if p.exists() and p.stat().st_size:
                try:
                    dati = p.read_bytes()
                    p.unlink()
                    return dati
                except PermissionError:          # Windows lo sta ancora controllando
                    pass
            time.sleep(.1)
        raise AssertionError(f"«{nome}» non e' stato scaricato: {[f.name for f in self.b.scaricati.iterdir()]}; errori {self.errori}")

    def chiudi(self):
        """Come quando la scheda viene chiusa o il browser si blocca."""
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{self.b.porta}/json/close/{self.id}", timeout=20).read()
        finally:
            self.filo.s.close()
