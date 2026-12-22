"""Anonimizzatore personale (versione del prof, fuori dal corso).

Tutto su questo PC, senza mandare nulla su internet:
  /               -> anonimizzare documenti (PDF anche scansionati, Word, testo) o un testo incollato
  /comprimi       -> comprimere i PDF con la minor perdita di qualita'
  /pagine         -> unire, dividere, riordinare, ruotare, togliere pagine di PDF e foto
  /sblocca        -> copia di un PDF senza password e senza blocchi
  /pulisci        -> togliere i dati nascosti (autore, commenti, revisioni, allegati…) da PDF e Word
  /immagini       -> PDF in immagini e foto (raddrizzate) in PDF
  /modifica       -> modifica PDF: testo, immagini, firma, filigrana, pagine (sposta, estrai, ritaglia), Word ed Excel
  /moduli         -> prepara modulo: PDF con campi compilabili (caratteri, dimensioni, interlinea)
  /aggiornamenti  -> cercare versioni nuove e installarle (internet solo quando premi il pulsante)

Usa OpenAI Privacy Filter (open source, Apache-2.0) + un filtro a regole.
Si avvia con AVVIA.bat. Indirizzo: http://127.0.0.1:8771
"""
import base64
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

QUI = Path(__file__).resolve().parent
MODELLO = Path(os.environ.get("ANONIMIZZATORE_MODELLO", QUI / "modello"))
PORTA = int(os.environ.get("ANONIMIZZATORE_PORTA", 8771))
sys.path.insert(0, str(QUI))
import documenti  # noqa: E402
import lingue_ocr  # noqa: E402
import comprimi  # noqa: E402
import aggiornamenti  # noqa: E402
import aggiorna  # noqa: E402
import unisci  # noqa: E402
import pulisci  # noqa: E402
import sblocca  # noqa: E402
import immagini  # noqa: E402
import modifica  # noqa: E402
import esporta  # noqa: E402
import moduli  # noqa: E402
import bozze  # noqa: E402
import elenco  # noqa: E402
import schermo  # noqa: E402
import collegamento  # noqa: E402
from versione import VERSIONE  # noqa: E402
import salva_pdf  # noqa: E402

stato = {"pronto": False, "errore": None, "opf": None, "versioni": []}
blocco = threading.Lock()


def carica_modello():
    try:
        from opf import OPF
        m = OPF(model=str(MODELLO), device="cpu")
        m.redact("Prova di avvio: Mario Rossi, mario@example.com")  # scalda il modello
        stato["opf"] = m
        stato["pronto"] = True
        print("\n  Modello pronto. Puoi usare la pagina nel browser.\n")
    except Exception as e:  # mostrato nella pagina
        stato["errore"] = f"{type(e).__name__}: {e}"
        print("\n  ERRORE nel caricare il modello:", stato["errore"], "\n")


NUMERO = (f' <small title="Versione {VERSIONE}" style="font-size:.62em;font-weight:500;opacity:.75;white-space:nowrap">v{VERSIONE}</small></h1>').encode()


class Gestore(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8", extra=None):
        dati = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dati)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            self.wfile.write(dati)
        except ConnectionError:
            # La scheda è stata chiusa o ha annullato una richiesta in corso.
            self.close_connection = True

    def _json(self, codice, oggetto):
        self._invia(codice, json.dumps(oggetto, ensure_ascii=False))

    def _leggi(self, massimo):
        n = int(self.headers.get("Content-Length", 0))
        if n > massimo:
            # leggo e butto via il resto: cosi' il browser riceve il messaggio d'errore invece di «connessione interrotta»
            resto = n
            while resto > 0 and n <= 2 * 1024 ** 3:
                pezzo = self.rfile.read(min(resto, 1024 * 1024))
                if not pezzo:
                    break
                resto -= len(pezzo)
            return None
        return self.rfile.read(n)

    def _leggi_json(self, massimo):
        dati = self._leggi(massimo)
        if dati is None:
            raise ValueError("Troppi dati in una volta sola: togli qualche voce dalla lista e riprova.")
        try:
            return json.loads(dati.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("Richiesta non valida: ricarica la pagina e riprova.")

    def parse_request(self):
        """Prima di tutto: le richieste mandate da un altro sito aperto nel browser non passano, qualunque cosa chiedano
        (spegnere il programma, cambiare le liste...). Il browser scrive sempre da dove vengono, la pagina non puo' mentire."""
        if not super().parse_request():
            return False
        porta = self.server.server_port
        nostri = (f"127.0.0.1:{porta}", f"localhost:{porta}")
        origine = self.headers.get("Origin")
        # i link da un'altra pagina web al programma restano possibili: si apre la pagina e basta
        if self.headers.get("Host", nostri[0]) in nostri and (origine is None or origine in [f"http://{x}" for x in nostri]) \
                and (self.command == "GET" or self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")):
            return True
        self.close_connection = True
        self._json(403, {"errore": "Richiesta non valida."})
        return False

    def do_GET(self):
        url = urlparse(self.path)
        pagine = {"/": "anonimizza.html", "/comprimi": "comprimi.html", "/aggiornamenti": "aggiornamenti.html",
                  "/pagine": "unisci.html", "/unisci": "unisci.html", "/pulisci": "pulisci.html", "/sblocca": "sblocca.html", "/immagini": "immagini.html",
                  "/modifica": "modifica.html", "/moduli": "moduli.html"}
        if url.path == "/favicon.ico":
            return self._invia(200, '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                               '<rect width="32" height="32" rx="7" fill="#11263d"/>'
                               '<path d="M6 26L14 6H18L26 26H21L19 21H13L11 26Z M15 17H17L16 13Z" '
                               'fill="#48dfc7" fill-rule="evenodd"/></svg>', "image/svg+xml")
        if url.path in ("/passaggio.js", "/bozze.js", "/elenco.js", "/interfaccia.js", "/schermo.js", "/aspetto.js", "/password.js", "/firma.js", "/menu.js", "/interfaccia.css"):
            try:
                return self._invia(200, (QUI / url.path[1:]).read_bytes(),
                                   ("text/css" if url.path.endswith(".css") else "text/javascript") + "; charset=utf-8")
            except FileNotFoundError:
                return self._invia(404, "{}")
        if url.path in pagine:
            try:
                # il numero accanto al titolo, uguale in tutte le pagine (versione.py)
                self._invia(200, (QUI / pagine[url.path]).read_bytes().replace(b"</h1>", NUMERO, 1), "text/html; charset=utf-8")
            except OSError:
                self._invia(500, f"<meta charset='utf-8'><p>Manca il file {pagine[url.path]}: il programma è incompleto. "
                                 "Rilancia SCARICA_E_INSTALLA.bat: liste e modello restano.</p>", "text/html; charset=utf-8")
        elif url.path == "/aggiornamenti/controlla":
            try:
                stato["versioni"] = aggiornamenti.controlla()
                self._json(200, stato["versioni"])
            except Exception as e:
                self._json(200, {"errore": f"{type(e).__name__}: {e}"})
        elif url.path == "/aggiornamenti/stato":
            self._json(200, aggiorna.leggi_stato())
        elif url.path == "/stato":
            self._json(200, {"pronto": stato["pronto"], "errore": stato["errore"], "pid": os.getpid(), "versione": VERSIONE})
        elif url.path == "/documenti/stato":
            self._json(200, documenti.stato(parse_qs(url.query).get("id", [""])[0]))
        elif url.path == "/documenti/controllo":
            self._json(200, documenti.controllo(parse_qs(url.query).get("id", [""])[0]))
        elif url.path == "/liste":
            self._json(200, documenti.carica_liste())
        elif url.path == "/bozze":
            self._json(200, bozze.elenco(parse_qs(url.query).get("tipo", [None])[0]))
        elif url.path == "/info":
            if not self._dalla_pagina():
                return self._json(403, {"errore": "Richiesta non valida."})
            testi = {}
            for voce, f in (("novita", "NOVITA.md"), ("guida", "LEGGIMI.txt")):
                try:
                    testi[voce] = (QUI / f).read_text(encoding="utf-8-sig")
                except OSError:
                    testi[voce] = ""
            self._json(200, {"versione": VERSIONE, "cartella": str(QUI), **testi})
        elif url.path == "/lingue":
            self._json(200, lingue_ocr.elenco())
        else:
            self._invia(404, "{}")

    def do_POST(self):
        try:
            if self.path == "/documenti/analizza":
                return self._analizza_documento()
            if self.path == "/documenti/crea":
                return self._crea_documento()
            if self.path == "/documenti/anteprima":
                r = self._leggi_json(5 * 1024 * 1024)
                return self._json(200, documenti.anteprima(r["id"], r["elementi"], r.get("opzioni")))
            if self.path == "/liste":
                r = self._leggi_json(20 * 1024 * 1024)
                if r is None:
                    raise ValueError("Liste troppo grandi: non salvate (quelle salvate sono rimaste come prima).")
                return self._json(200, documenti.salva_liste(r))
            if self.path == "/lingue/scegli":
                return self._json(200, lingue_ocr.scegli((self._leggi_json(64 * 1024) or {}).get("lingue")))
            if self.path == "/lingue/scarica":
                return self._json(200, lingue_ocr.scarica((self._leggi_json(64 * 1024) or {}).get("codice", "")))
            if self.path == "/comprimi/pdf":
                return self._comprimi()
            if self.path == "/aggiornamenti/avvia":
                return self._aggiorna()
            if self.path == "/chiudi":
                self._json(200, {"ok": True})
                # spengo dopo aver risposto (shutdown aspetta la fine di serve_forever: va in un altro thread)
                threading.Thread(target=stato["server"].shutdown, daemon=True).start()
                return
            if self.path == "/unisci/carica":
                return self._json(200, unisci.carica(self._nome(), self._leggi_o_errore()))
            if self.path == "/unisci/crea":
                r = self._leggi_json(10 * 1024 * 1024) or {}
                base = (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0] or "documento"
                if r.get("dividi"):
                    dati, info = unisci.dividi(r.get("sequenza") or [], base)
                    return self._file(dati, base + "_pagine.zip", "application/zip", info)
                dati, info = unisci.crea(r.get("sequenza") or [])
                return self._file(dati, base + ".pdf", "application/pdf", info)
            if self.path == "/pulisci/analizza":
                return self._json(200, pulisci.analizza(self._nome(), self._leggi_o_errore()))
            if self.path == "/pulisci/crea":
                nome = self._nome()
                dati, nuovo_nome, rimasti = pulisci.pulisci(nome, self._leggi_o_errore(),
                                                            self.headers.get("X-Svuota-Campi") == "1")
                mime = "application/pdf" if nome.lower().endswith(".pdf") else \
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                return self._file(dati, nuovo_nome, mime, rimasti)
            if self.path == "/icona":
                if not self._dalla_pagina():
                    return self._json(403, {"errore": "Richiesta non valida."})
                fatto = collegamento.crea(forza=True)
                return self._json(200, {"messaggio": "Fatto: l’icona è sul Desktop e nel menu Start." if len(fatto) == 2 else
                                        "Icona creata solo in parte: guarda sul Desktop e nel menu Start." if fatto else "Non sono riuscito a creare l’icona."})
            if self.path == "/sblocca/analizza":
                return self._json(200, sblocca.analizza(self._nome(), self._leggi_o_errore()))
            if self.path == "/sblocca":
                dati = self._leggi_o_errore()
                if not self._dalla_pagina():
                    return self._json(403, {"errore": "Richiesta non valida."})
                return self._file(sblocca.togli(self._nome(), dati, unquote(self.headers.get("X-Password", ""))), self._nome(), "application/pdf", {})
            if self.path == "/immagini/da_pdf":
                dati, nome, mime, info = immagini.da_pdf(self._nome(), self._leggi_o_errore(),
                                                         self.headers.get("X-Qualita", "buona"), self.headers.get("X-Formato", "jpg"))
                return self._file(dati, nome, mime, info)
            if self.path == "/immagini/a_pdf":
                r = self._leggi_json(400 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe foto insieme: dividile in due PDF.")
                foto = [base64.b64decode(x) for x in r.get("immagini") or []]
                dati, info = immagini.a_pdf(foto, r.get("pagina", "a4"))
                base = (r.get("nome") or "foto.pdf").strip().rsplit(".", 1)[0] or "foto"
                return self._file(dati, base + ".pdf", "application/pdf", info)
            if self.path.startswith("/bozze/"):
                return self._bozze()
            if self.path == "/modifica/carica":
                return self._json(200, modifica.carica(self._nome(), self._leggi_o_errore(), self._id_richiesto()))
            if self.path in ("/modifica/sfondo", "/modifica/figura"):
                r = self._leggi_json(2 * 1024 * 1024) or {}
                if self.path.endswith("figura"):
                    return self._json(200, modifica.figura(r.get("id", ""), r.get("pagina", 0), r.get("indice", 0)))
                return self._json(200, modifica.sfondo(r.get("id", ""), r.get("pagina", 0), r.get("righe") or [], r.get("figure") or [],
                                                       r.get("zoom") or 1.8, r.get("codici") or [], r.get("mossi") or None))
            if self.path in ("/modifica/oggetti", "/modifica/leggi"):
                r = self._leggi_json(1000) or {}
                fai = modifica.oggetti_pagina if self.path.endswith("oggetti") else modifica.leggi_scansione
                return self._json(200, fai(r.get("id", ""), r.get("pagina", 0)))
            if self.path == "/modifica/aggiungi":
                return self._json(200, modifica.pagine_nuove("altro_pdf", self.headers.get("X-Id", ""), self._nome(), self._leggi_o_errore()))
            if self.path in ("/modifica/bianca", "/modifica/ruota", "/modifica/attuale"):
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva il PDF, riaprilo e poi gira le pagine.")
                if self.path.endswith("attuale"):
                    return self._file(modifica.attuale(r.get("id", "")), "documento.pdf", "application/pdf", {})
                if self.path.endswith("ruota"):
                    return self._json(200, modifica.pagine_nuove("ruota", r.get("id", ""), r))
                return self._json(200, modifica.pagine_nuove("bianca", r.get("id", ""), r.get("pagina", 0)))
            if self.path == "/modifica/cerca":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva il PDF, riaprilo e poi cerca.")
                return self._json(200, modifica.cerca(r.get("id", ""), r))
            if self.path == "/modifica/parole":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva il PDF, riaprilo e riprova.")
                return self._json(200, modifica.parole(r.get("id", ""), r))
            if self.path == "/modifica/ricercabile":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Il documento è troppo lungo: dividilo prima con «Pagine».")
                dati, info = modifica.rendi_ricercabile(r.get("id", ""), r.get("letto"))
                return self._file(dati, str(r.get("nome") or "documento.pdf"), "application/pdf", info)
            if self.path == "/modifica/crea":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva, poi riapri il PDF e aggiungi le altre.")
                dati, info = modifica.crea(r.get("id", ""), r)
                base = (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0] or "documento"
                return self._file(dati, base + ("_protetto.pdf" if r.get("protezione") else "_modificato.pdf"), "application/pdf", info)
            if self.path == "/modifica/estrai":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva il PDF, poi riaprilo ed estrai le pagine.")
                dati, info, nome, mime = modifica.estrai(r.get("id", ""), r)
                return self._file(dati, nome, mime, info)
            if self.path == "/modifica/esporta":
                r = self._leggi_json(80 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppe immagini in una volta sola: salva il PDF, poi riaprilo ed esportalo.")
                dati, info, est, mime = esporta.da_modifica(r.get("id", ""), r)
                base = (r.get("nome") or "documento.pdf").strip().rsplit(".", 1)[0] or "documento"
                return self._file(dati, base + est, mime, info)
            if self.path == "/moduli/carica":
                return self._json(200, moduli.carica(self._nome(), self._leggi_o_errore(), self._id_richiesto()))
            if self.path == "/schermo":
                r = self._leggi_json(10_000) or {}
                if not self._dalla_pagina():
                    return self._json(403, {"errore": "Richiesta non valida."})
                return self._json(200, {"premuto": schermo.premi(str(r.get("titolo") or ""))})
            if self.path == "/moduli/elenco/leggi":
                dati = self._leggi(30 * 1024 * 1024)
                if dati is None:
                    raise ValueError("L'elenco è troppo grande (massimo 30 MB).")
                return self._json(200, {**elenco.leggi(self._nome(), dati), "caratteri": modifica.famiglie()})
            if self.path == "/moduli/elenco/crea":
                r = self._leggi_json(60 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppi dati in una volta sola: dividi l'elenco.")
                if r.get("uscita") == "cartella" and not self._dalla_pagina():       # scrive sul disco
                    return self._json(403, {"errore": "Richiesta non valida."})
                dati, info, nome, mime = elenco.crea(r.get("id", ""), r)
                return self._json(200, info) if dati is None else self._file(dati, nome, mime, info)
            if self.path == "/moduli/elenco/apri":
                self._leggi_json(1000)
                if not self._dalla_pagina():
                    return self._json(403, {"errore": "Richiesta non valida."})
                elenco.apri_cartella()
                return self._json(200, {})
            if self.path == "/moduli/crea":
                r = self._leggi_json(20 * 1024 * 1024)
                if r is None:
                    raise ValueError("Troppi campi in una volta sola.")
                dati, info = moduli.crea(r.get("id", ""), r.get("campi") or [], r.get("firme") or {},
                                         blocca_calcoli=r.get("bloccaCalcoli") is True)
                base = (r.get("nome") or "modulo.pdf").strip().rsplit(".", 1)[0] or "modulo"
                return self._file(dati, base + "_compilabile.pdf", "application/pdf", info)
        except salva_pdf.Scaduto as e:
            return self._invia(200, json.dumps({"errore": str(e)}, ensure_ascii=False), extra={"X-Scaduto": "1"})
        except salva_pdf.ServePassword as e:
            return self._invia(200, json.dumps({"errore": str(e)}, ensure_ascii=False), extra={"X-Serve-Password": "1"})
        except ValueError as e:          # errori spiegati in italiano (file sbagliato, pagine non valide…)
            return self._json(200, {"errore": str(e)})
        except Exception as e:          # errore imprevisto: messaggio in italiano, dettaglio tecnico nel registro
            import traceback
            traceback.print_exc()
            return self._json(200, {"errore": "Non sono riuscito a completare l'operazione: il file potrebbe essere "
                                               f"rovinato o di un tipo non previsto. (Dettaglio tecnico: {type(e).__name__})"})
        self._invia(404, "{}")

    def _dalla_pagina(self):
        """Solo dalla nostra pagina: un altro sito aperto nel browser non puo' mandare questa intestazione."""
        porta = self.server.server_port
        return self.headers.get("X-Anonimizzatore") == "1" and self.headers.get("Host") in (f"127.0.0.1:{porta}", f"localhost:{porta}")

    def _id_richiesto(self):
        id_ = self.headers.get("X-Id")
        return id_ if bozze.id_valido(id_) else None

    def _bozze(self):
        r = self._leggi_json(120 * 1024 * 1024)
        if not self._dalla_pagina():
            return self._json(403, {"errore": "Richiesta non valida."})
        if self.path == "/bozze/salva":
            return self._json(200, bozze.salva(r))
        if self.path == "/bozze/apri":
            return self._json(200, bozze.apri(r.get("id")))
        if self.path == "/bozze/pdf":
            return self._invia(200, bozze.pdf(r.get("id")), "application/pdf")
        if self.path == "/bozze/elimina":
            return self._json(200, bozze.elimina(r.get("id")))
        if self.path == "/bozze/attivo":
            return self._json(200, bozze.accendi(r.get("attivo") is True))
        self._invia(404, "{}")

    def _aggiorna(self):
        richiesta = self._leggi_json(64 * 1024) or {}
        if not self._dalla_pagina():
            return self._json(403, {"errore": "Richiesta non valida."})
        scelti = richiesta.get("cosa") or []
        # la versione da installare e' quella trovata dal controllo, non un dato che arriva da fuori
        buoni = [r for r in stato["versioni"] if r.get("possibile") and ("programma" if r.get("programma") else r["id"]) in scelti]
        if not buoni:
            raise ValueError("Niente da aggiornare: premi di nuovo «Controlla adesso».")
        if aggiorna.in_corso():
            raise ValueError("C'è già un aggiornamento in corso.")
        aggiorna.avvia_in_sottofondo(next((r["sha"] for r in buoni if r.get("programma")), None),
                                     [r["id"] for r in buoni if not r.get("programma")])
        self._json(200, {"ok": True})

    def _analizza_documento(self):
        if int(self.headers.get("Content-Length", 0)) > 60 * 1024 * 1024:
            self._leggi(0)                       # butto via i dati, poi rispondo
            return self._json(413, {"errore": "File troppo grande (massimo 40 MB)."})
        richiesta = self._leggi_json(60 * 1024 * 1024)
        dati = base64.b64decode(richiesta["dati"])
        if richiesta["nome"].lower().endswith(".pdf"):
            salva_pdf.apri(dati).close()         # se serve, la password si chiede subito
        if not stato["pronto"]:
            return self._json(200, {"errore": stato["errore"] or "Il modello si sta ancora caricando: aspetta qualche secondo e riprova."})
        self._json(200, {"id": documenti.avvia_analisi(richiesta["nome"], dati, stato["opf"], blocco)})

    def _crea_documento(self):
        richiesta = self._leggi_json(5 * 1024 * 1024)
        # il file vero si ricontrolla anche con l'OCR (pixel delle pagine scansionate); l'anteprima no, per velocita'
        opzioni = {**(richiesta.get("opzioni") or {}), "controllo_ocr": True}
        dati, nome, tipo, non_trovati, _ = documenti.crea(richiesta["id"], richiesta["elementi"], opzioni)
        self._invia(200, dati, tipo, {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}",
            "X-Nome-File": quote(nome),
            "X-Non-Trovati": quote(json.dumps(non_trovati[:50], ensure_ascii=False)),
        })

    def _nome(self):
        return unquote(self.headers.get("X-Nome", "documento.pdf"))

    def _leggi_o_errore(self):
        dati = self._leggi(300 * 1024 * 1024)
        if dati is None:
            raise ValueError("File troppo grande (massimo 300 MB).")
        return dati

    def _file(self, dati, nome, mime, info):
        self._invia(200, dati, mime, {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}",
            "X-Nome-File": quote(nome),
            "X-Info": quote(json.dumps(info, ensure_ascii=False)),
        })

    def _comprimi(self):
        dati = self._leggi(300 * 1024 * 1024)
        if dati is None:
            return self._json(413, {"errore": "File troppo grande (massimo 300 MB)."})
        nome = unquote(self.headers.get("X-Nome", "documento.pdf"))
        pdf, info = comprimi.comprimi(dati, self.headers.get("X-Livello", "alta"))
        nuovo_nome = nome.rsplit(".", 1)[0] + ("" if info["originale"] else "_compresso") + ".pdf"
        self._invia(200, pdf, "application/pdf", {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(nuovo_nome)}",
            "X-Nome-File": quote(nuovo_nome),
            "X-Info": quote(json.dumps(info, ensure_ascii=False)),
        })


class Server(ThreadingHTTPServer):
    """Su Windows il server standard puo' aprire DUE volte la stessa porta (SO_REUSEADDR):
    cosi' un secondo avvio partirebbe in doppio. Qui la porta e' esclusiva."""
    request_queue_size = 64  # raffiche di connessioni dalle miniature e dalle schede aperte
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _registro_se_senza_finestra():
    """Avviato senza finestra (pythonw): i messaggi e gli errori vanno in un file di registro."""
    if sys.stdout is not None and sys.stderr is not None:
        # con la finestra: un carattere che la finestra non sa scrivere non deve mai bloccare il programma
        for flusso in (sys.stdout, sys.stderr):
            try:
                flusso.reconfigure(errors="replace")
            except Exception:
                pass
        return
    cartella = Path(os.environ.get("LOCALAPPDATA", QUI)) / "Anonimizzatore_personale"
    cartella.mkdir(parents=True, exist_ok=True)
    reg = cartella / "registro.txt"
    if reg.exists() and reg.stat().st_size > 1_000_000:      # non lo lascio crescere all'infinito
        reg.replace(cartella / "registro_vecchio.txt")
    f = open(reg, "a", encoding="utf-8", buffering=1)
    import time
    f.write(f"\n=== avvio {time.strftime('%d/%m/%Y %H:%M:%S')} ===\n")
    sys.stdout = sys.stderr = f


def main():
    _registro_se_senza_finestra()
    url = f"http://127.0.0.1:{PORTA}"
    try:
        server = Server(("127.0.0.1", PORTA), Gestore)
    except OSError:
        # e' gia' acceso (doppio clic su AVVIA una seconda volta): apro solo il browser
        print("Il programma è già acceso: apro il browser.")
        if os.environ.get("ANONIMIZZATORE_NO_BROWSER") != "1":
            webbrowser.open(url)
        return
    stato["server"] = server
    if not (MODELLO / "config.json").exists():
        stato["errore"] = "Manca il modello: esegui INSTALLA.bat (gli altri strumenti funzionano lo stesso)."
        print(stato["errore"])
    else:
        threading.Thread(target=carica_modello, daemon=True).start()
    threading.Thread(target=collegamento.crea, daemon=True).start()
    print(f"\n  Anonimizzatore personale {VERSIONE}: {url}\n"
          f"  Il modello si carica (circa 30-60 secondi).\n  Per chiudere: pulsante «Chiudi il programma» nella pagina.\n")
    if os.environ.get("ANONIMIZZATORE_NO_BROWSER") != "1":
        webbrowser.open(url)
    server.serve_forever()
    print("Programma chiuso.")


if __name__ == "__main__":
    main()
