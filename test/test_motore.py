"""Il motore, senza browser e senza modello: ogni strumento fa quello che promette?"""
import io
import json
import os
import time
import unittest
import zipfile
from unittest import mock

import finti


class Regole(unittest.TestCase):
    def test_dati_riconosciuti(self):
        import regole_privacy
        fuori, trovati = regole_privacy.oscura(f"Mail prova.inventata@example.com, CF {finti.CF}, IBAN {finti.IBAN}.")
        for dato in ("prova.inventata@example.com", finti.CF, finti.IBAN):
            self.assertNotIn(dato, fuori)
        self.assertEqual(len(trovati), 3)

    def test_codici_sbagliati(self):
        import regole_privacy
        self.assertFalse(regole_privacy.iban_valido(finti.IBAN[:-1] + "7"))
        self.assertFalse(regole_privacy.codice_fiscale_valido(finti.CF[:-1] + "A"))


class Anonimizza(unittest.TestCase):
    def lavora(self, nome, dati, opzioni=None):
        import documenti
        with mock.patch.object(documenti, "carica_liste", return_value={"sempre": ["Zanzibarri"], "mai": []}):
            id_ = documenti.avvia_analisi(nome, dati, None, None)
            while not documenti.stato(id_)["finito"]:
                time.sleep(.02)
        s = documenti.stato(id_)
        self.assertIsNone(s["errore"])
        el = [{"testo": t["testo"], "etichetta": t["etichetta"]} for t in s["trovati"] if t["copri"]]
        return documenti.crea(id_, el, opzioni), {e["testo"] for e in el}

    def test_pdf_tolto_davvero(self):
        pdf = finti.pdf([(72, 100, "Scrivi a prova.inventata@example.com"), (72, 130, f"Codice fiscale {finti.CF}"),
                         (72, 160, "Referente Zanzibarri, lezione di informatica")], titolo="Zanzibarri")
        for stile in ("testo", "nero"):
            (dati, nome, _, non_trovati, _), coperti = self.lavora("lettera.pdf", pdf, {"stile": stile})
            self.assertGreaterEqual(len(coperti), 3)
            self.assertEqual(non_trovati, [])
            fuori = finti.testo(dati)
            self.assertIn("lezione di informatica", fuori)
            for dato in ("prova.inventata", finti.CF, "Zanzibarri"):
                self.assertNotIn(dato, fuori)
                self.assertNotIn(dato.encode(), dati)

    def test_word(self):
        (dati, *_), _ = self.lavora("lettera.docx", finti.word())
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            tutto = b"".join(z.read(n) for n in z.namelist()).decode("utf-8", "ignore")
        for dato in ("prova.inventata", finti.CF, "Autore Inventato"):
            self.assertNotIn(dato, tutto)


class Strumenti(unittest.TestCase):
    def test_comprimi(self):
        import comprimi
        import pymupdf
        doc = pymupdf.open()
        doc.new_page(width=300, height=200).insert_image(pymupdf.Rect(0, 0, 300, 200), stream=finti.foto(2400, 1600))
        doc[0].insert_text((20, 100), "Testo sopra la foto")
        prima = doc.tobytes()
        for livello in comprimi.LIVELLI:
            dopo, info = comprimi.comprimi(prima, livello)
            self.assertIn("Testo sopra la foto", finti.testo(dopo))
            self.assertLessEqual(len(dopo), len(prima))
        self.assertLess(len(comprimi.comprimi(prima, "massima")[0]), len(prima) * .7)

    def test_pagine(self):
        import unisci
        a, b = unisci.carica("a.pdf", finti.lettera()), unisci.carica("b.pdf", finti.modulo())
        dati, info = unisci.crea([{"id": b["id"], "p": 0, "rot": 90}, {"id": a["id"], "p": 2}, {"id": a["id"], "p": 0}])
        t = finti.testo(dati)
        self.assertEqual(info["pagine"], 3)
        self.assertLess(t.index("Nome:"), t.index("Terza pagina"))
        self.assertLess(t.index("Terza pagina"), t.index("Gentile cliente"))

    def test_dati_nascosti(self):
        import pulisci
        for nome, dati in (("a.pdf", finti.lettera()), ("a.docx", finti.word())):
            self.assertTrue(pulisci.analizza(nome, dati)["trovati"])
            nuovo, uscita, _ = pulisci.pulisci(nome, dati)
            self.assertIn("_pulito", uscita)
            self.assertNotIn(b"Autore Inventato", nuovo)
            self.assertFalse([t for t in pulisci.analizza(nome, nuovo)["trovati"] if "Autore Inventato" in json.dumps(t, ensure_ascii=False)])

    def test_immagini(self):
        import immagini
        dati, info = immagini.a_pdf([finti.foto(), finti.foto(formato="JPEG")])
        self.assertEqual(info["pagine"], 2)
        fuori, nome, *_ = immagini.da_pdf("foto.pdf", dati)
        self.assertTrue(nome.endswith(".zip"))
        with zipfile.ZipFile(io.BytesIO(fuori)) as z:
            self.assertEqual(len(z.namelist()), 2)

    def test_file_sbagliati(self):
        import modifica
        import moduli
        import salva_pdf
        for f in (salva_pdf.apri, lambda d: modifica.carica("x.pdf", d), lambda d: moduli.carica("x.pdf", d)):
            for dati in (b"non sono un pdf", b""):
                with self.assertRaises(ValueError):
                    f(dati)


class Modifica(unittest.TestCase):
    def setUp(self):
        import modifica
        self.m = modifica
        self.r = modifica.carica("lettera.pdf", finti.lettera())

    def riga(self, cerca, **cambi):
        n, i, r = next((n, i, r) for n, p in enumerate(self.r["pagine"]) for i, r in enumerate(p["righe"]) if cerca in r["testo"])
        return {**r, "uid": 1, "tipo": "riga", "pagina": n, "indice": i, **cambi}

    def test_testo_cambiato(self):
        t = finti.testo(self.m.crea(self.r["id"], {"nome": "lettera.pdf", "oggetti": [self.riga("Importo", testo="Importo totale 999 euro")]})[0])
        self.assertIn("Importo totale 999 euro", t)
        self.assertNotIn("250 euro", t)
        self.assertIn("Gentile cliente", t)

    def test_ordine_e_pagine_tolte(self):
        t = finti.testo(self.m.crea(self.r["id"], {"oggetti": [], "ordine": [2, 0]})[0])
        self.assertLess(t.index("Terza pagina"), t.index("Gentile cliente"))
        self.assertNotIn("Seconda pagina", t)

    def test_ritaglio_toglie_davvero(self):
        dati = self.m.crea(self.r["id"], {"oggetti": [], "ritagli": {"0": [0, 0, 595, 115]}})[0]
        self.assertIn("Gentile cliente", finti.testo(dati))
        self.assertNotIn("Importo totale", finti.testo(dati))

    def test_estrai(self):
        dati, _, nome, _ = self.m.estrai(self.r["id"], {"nome": "lettera.pdf", "oggetti": [], "estrai": {"pagine": [1]}})
        self.assertIn("Seconda pagina", finti.testo(dati))
        self.assertNotIn("Terza pagina", finti.testo(dati))

    def test_word_ed_excel(self):
        import docx
        import esporta
        id_ = self.m.carica("tabella.pdf", finti.tabella())["id"]
        d = docx.Document(io.BytesIO(esporta.da_modifica(id_, {"formato": "docx", "oggetti": []})[0]))
        self.assertEqual([c.text.strip() for c in d.tables[0].rows[1].cells], ["Penne", "3", "1.250,50"])
        with zipfile.ZipFile(io.BytesIO(esporta.da_modifica(id_, {"formato": "xlsx", "oggetti": []})[0])) as z:
            foglio = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertIn("<v>1250.50</v>", foglio)         # numero vero, non testo

    def test_chi_lavora_non_scade(self):
        import salva_pdf
        info = self.m.file_caricati[self.r["id"]]
        info["caricato"] -= self.m.DURATA + 60
        self.m._apri(self.r["id"])                      # ancora qui: si rinnova
        self.assertGreater(info["caricato"], time.time() - 5)
        with self.assertRaises(salva_pdf.Scaduto):
            self.m._apri("0" * 12)


class Moduli(unittest.TestCase):
    def setUp(self):
        import moduli
        self.m = moduli
        self.r = moduli.carica("modulo.pdf", finti.modulo())
        self.campi = [{**c, "uid": i + 1} for i, c in enumerate(self.r["trovati"])]

    def crea(self, **k):
        import pymupdf
        doc = pymupdf.open(stream=self.m.crea(self.r["id"], self.campi, **k)[0], filetype="pdf")
        return doc, {w.field_name: w for w in doc[0].widgets()}

    def test_campi_trovati(self):
        self.assertEqual(len(self.campi), 3)
        self.assertEqual(len(self.crea()[1]), 3)

    def test_numeri_italiani(self):
        for testo, atteso in (("1.000", 1000), ("1.250,50", 1250.5), ("12,5", 12.5), ("-3", -3), ("1.234.567,89 €", 1234567.89)):
            self.assertAlmostEqual(float(self.m._numero(testo)), atteso)
        self.assertIsNone(self.m._numero("ciao"))

    def test_totali(self):
        a, b, t = self.campi
        a.update(nome="a", formato="numero", valore="1.250,50")
        b.update(nome="b", formato="numero", valore="100")
        t.update(nome="t", formato="numero", calcolo={"op": "somma", "fonti": [a["uid"], b["uid"]]})
        blocca = json.loads(json.dumps(self.campi))
        doc, w = self.crea()
        self.assertEqual(w["t"].field_value, "")         # lo calcola il lettore
        self.campi = blocca
        doc, w = self.crea(blocca_calcoli=True)
        self.assertEqual(self.m._numero(w["t"].field_value), self.m._numero("1.350,50"))
        self.assertTrue(all(x.field_flags & 1 for x in w.values()))

    def test_calcolo_in_tondo(self):
        a, b, _ = self.campi
        a["calcolo"], b["calcolo"] = {"op": "somma", "fonti": [b["uid"]]}, {"op": "somma", "fonti": [a["uid"]]}
        with self.assertRaises(ValueError):
            self.crea()


@unittest.skipUnless(os.name == "nt", "solo Windows")
class Bozze(unittest.TestCase):
    def setUp(self):
        import bozze
        import modifica
        self.b, self.m = bozze, modifica
        self.id = modifica.carica("segreto.pdf", finti.lettera())["id"]
        self.corpo = {"tipo": "modifica", "id": self.id, "nome": "segreto.pdf", "stato": {"oggetti": [{"testo": "parola inventata"}]}, "immagini": {"i1": {"src": "x"}}}
        self.addCleanup(lambda: (bozze.accendi(False), bozze.accendi(True)))

    def test_salva_e_riprendi(self):
        self.assertTrue(self.b.salva(self.corpo)["attivo"])
        self.m.file_caricati.clear()                    # come se il programma fosse stato riavviato
        self.assertEqual([x["nome"] for x in self.b.elenco("modifica")["bozze"]], ["segreto.pdf"])
        self.assertEqual(self.b.elenco("moduli")["bozze"], [])
        r = self.b.apri(self.id)
        self.assertEqual((r["doc"]["id"], r["stato"], r["immagini"]), (self.id, self.corpo["stato"], self.corpo["immagini"]))
        self.assertIn(self.id, self.m.file_caricati)
        self.b.elimina(self.id)
        self.assertEqual(list(self.b._cartella().iterdir()), [])

    def test_cifrate(self):
        self.b.salva(self.corpo)
        for p in self.b._cartella().iterdir():
            dati = p.read_bytes()
            for chiaro in (b"%PDF", b"segreto", b"inventata"):
                self.assertNotIn(chiaro, dati)

    def test_scadenza(self):
        self.b.salva(self.corpo)
        vecchio = time.time() - (self.b.GIORNI + 1) * 86400
        for p in self.b._cartella().iterdir():
            os.utime(p, (vecchio, vecchio))
        self.assertEqual(self.b.elenco()["bozze"], [])
        self.assertEqual(list(self.b._cartella().iterdir()), [])

    def test_rovinata(self):
        self.b.salva(self.corpo)
        (self.b._cartella() / (self.id + ".info")).write_bytes(b"rotto")
        self.assertEqual(self.b.elenco()["bozze"], [])

    def test_spento(self):
        self.b.salva(self.corpo)
        self.assertFalse(self.b.accendi(False)["attivo"])
        self.assertEqual(list(self.b._cartella().iterdir()), [])
        self.assertFalse(self.b.salva(self.corpo)["attivo"])
        self.assertEqual(list(self.b._cartella().iterdir()), [])

    def test_id_furbi(self):
        for id_ in ("../../prova", "", None, "0123456789AB", "0" * 12 + "\n"):
            for f in (self.b.elimina, self.b.pdf, self.b.apri, lambda x: self.b.salva({**self.corpo, "id": x})):
                with self.assertRaises(ValueError):
                    f(id_)


if __name__ == "__main__":
    unittest.main()
