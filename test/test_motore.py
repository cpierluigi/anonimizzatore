"""Il motore, senza browser e senza modello: ogni strumento fa quello che promette?"""
import io
import json
import os
import time
import unittest
import zipfile
from unittest import mock

import finti


class Icona(unittest.TestCase):
    def test_una_volta_sola(self):
        import os
        import subprocess
        import tempfile
        from pathlib import Path
        from unittest import mock
        import collegamento
        with tempfile.TemporaryDirectory(prefix="anonimizzatore_test_perché l'") as t:
            t = Path(t)
            for x in ("Desktop", "Programs"):
                (t / x).mkdir()
            legge = lambda: subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$c=(New-Object -ComObject WScript.Shell).CreateShortcut($env:L);$c.TargetPath+'|'+$c.IconLocation"],
                                           capture_output=True, env={**os.environ, "L": str(icona)}).stdout.decode("utf-8").strip()
            icona, altra = t / "Desktop" / collegamento.NOME, t / "altra copia"
            altra.mkdir()
            (altra / "AVVIA.bat").write_text("rem")
            (altra / "icona.ico").write_bytes((collegamento.QUI / "icona.ico").read_bytes())
            with mock.patch.dict(os.environ, {"ANONIMIZZATORE_COLLEGAMENTI": str(t), "LOCALAPPDATA": str(t)}):
                self.assertEqual(collegamento.crea(), ["Desktop", "Programs"])
                self.assertEqual(legge(), f"{collegamento.QUI / 'AVVIA.bat'}|{t / 'Anonimizzatore_personale' / 'icona.ico'},0")
                icona.unlink()
                self.assertEqual(collegamento.crea(forza=True), ["Desktop", "Programs"])     # chiesta dal menu: torna
                icona.unlink()
                self.assertEqual(collegamento.crea(), [])                      # cancellata: non torna
                self.assertFalse(icona.exists())
                with mock.patch.object(collegamento, "QUI", altra):            # Programs porta alla prima copia, che c'e' ancora
                    self.assertEqual(collegamento.crea(), ["Desktop"])
                (altra / "AVVIA.bat").unlink()
                (t / "Anonimizzatore_personale" / "collegamenti.json").unlink()
                self.assertEqual(collegamento.crea(), ["Desktop", "Programs"])  # l'altra copia non c'e' piu': si sistema
            with mock.patch.dict(os.environ, {"ANONIMIZZATORE_NO_BROWSER": "1", "ANONIMIZZATORE_COLLEGAMENTI": "", "LOCALAPPDATA": str(t / "nuova")}):
                self.assertEqual(collegamento.crea(), [])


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


class Nascosti(unittest.TestCase):
    """I dati che non si vedono sulla pagina: spariscono e, se restano, il controllo non da' il verde."""
    E = "prova.inventata@example.com"

    def crea(self, nome, dati, zone=None, atteso="ok"):
        import documenti
        with mock.patch.object(documenti, "carica_liste", return_value={"sempre": ["Zanzibarri"], "mai": []}):
            id_ = documenti.avvia_analisi(nome, dati, None, None)
            while not documenti.stato(id_)["finito"]:
                time.sleep(.02)
        s = documenti.stato(id_)
        self.assertIsNone(s["errore"])
        self.trovati = {t["testo"] for t in s["trovati"]}
        fuori = documenti.crea(id_, [{"testo": t["testo"], "etichetta": t["etichetta"]} for t in s["trovati"]], {"zone": zone} if zone else None)[0]
        c = documenti.controllo(id_)
        if atteso:
            self.assertEqual(c["esito"], atteso, c)
        return fuori

    def tutto(self, pdf):
        """Ogni scritta del PDF, anche sui livelli spenti e fuori dal foglio."""
        import nascosti
        import pymupdf
        with pymupdf.open(stream=pdf, filetype="pdf") as d:
            interne = [t for _, _, _, ss in nascosti._gira_pdf(d) for _, t, _, _ in ss]
            nascosti.accendi_livelli(d)
            return "\n".join(interne + [p.get_text(clip=pymupdf.INFINITE_RECT(), flags=pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP) for p in d])

    def pulito(self, testo):
        for x in ("inventata", "example.com", "Zanzibarri"):
            self.assertNotIn(x, testo)

    def documento(self):
        import pymupdf
        d = pymupdf.open(stream=finti.lettera(), filetype="pdf")
        return d, d[0]

    def test_pdf_parti_interne(self):
        import pymupdf
        d, p = self.documento()
        d.set_toc([[1, f"Perché {self.E}", 2], [1, "Scheda di Zanzibarri", 1]])
        p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(300, 300, 400, 320), "uri": "mailto:prova.inventata%40example.com?subject=ciao"})
        p.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(300, 400, 400, 420), "uri": "https://example.org/aiuto"})
        w = pymupdf.Widget()
        w.field_type, w.field_name, w.field_label, w.rect = pymupdf.PDF_WIDGET_TYPE_TEXT, "campo", f"Scrivi a {self.E}", pymupdf.Rect(72, 300, 200, 320)
        p.add_widget(w)
        x = d.get_new_xref()
        d.update_object(x, "<</Type/StructElem/S/Figure/Alt(Foto di Zanzibarri)/ActualText<FEFF005A0061006E007A0069006200610072007200690020>>>")
        d.xref_set_key(d.pdf_catalog(), "Prova", f"{x} 0 R")
        c = p.get_contents()[0]
        d.update_stream(c, d.xref_stream(c) + b"\n/Figure <</Alt (Ritratto di Zanzibarri)>> BDC 0 0 m EMC")
        dati = d.tobytes()
        self.assertIn("Ritratto di Zanzibarri", self.tutto(dati))
        fuori = self.crea("a.pdf", dati)
        self.assertIn(self.E, self.trovati)
        self.pulito(self.tutto(fuori))
        with pymupdf.open(stream=fuori, filetype="pdf") as d:
            self.assertEqual([(t[2], t[1].split()[0]) for t in d.get_toc()], [(2, "Perché"), (1, "Scheda")])     # i segnalibri funzionano ancora
            self.assertEqual([k["uri"] for k in d[0].get_links()], ["https://example.org/aiuto"])
            self.assertTrue(next(d[0].widgets()).field_label.startswith("Scrivi a"))
            self.assertIn("il preventivo scade domani", d[0].get_text())

    def test_pdf_livello_spento(self):
        import pymupdf
        for scritta, nome in ((self.E, "strato"), ("niente", "Livello di Zanzibarri")):
            d, p = self.documento()
            p.insert_text((72, 300), scritta, oc=d.add_ocg(nome, on=False))
            fuori = self.crea("a.pdf", d.tobytes(), atteso="controlla")          # si avvisa che ci sono livelli spenti
            self.pulito(self.tutto(fuori))
            with pymupdf.open(stream=fuori, filetype="pdf") as d:
                self.assertEqual([g["on"] for g in d.get_ocgs().values()], [False])

    def test_pdf_fuori_dal_ritaglio(self):
        import pymupdf
        for giro in (0, 90, 270):
            d, p = self.documento()
            p.insert_text((72, 700), f"Scrivi a {self.E}")
            p.insert_text((900, 50), "Zanzibarri")
            p.insert_image(pymupdf.Rect(300, 200, 500, 700), stream=finti.foto())
            p.set_cropbox(pymupdf.Rect(0, 0, 595, 400))
            p.set_rotation(giro)
            prima = p.get_pixmap().samples
            fuori = self.crea("a.pdf", d.tobytes(), atteso=None)             # c'e' un'immagine: con l'OCR chiede di guardarla
            self.pulito(self.tutto(fuori))
            with pymupdf.open(stream=fuori, filetype="pdf") as d:
                self.assertIn("il preventivo scade domani", d[0].get_text())
                self.assertEqual(len(prima), len(d[0].get_pixmap().samples))
                self.assertLess(sum(a != b for a, b in zip(prima, d[0].get_pixmap().samples)) / len(prima), .01)      # si vede uguale

    def test_zona_toglie_campi_e_commenti(self):
        import pymupdf
        for giro in (0, 90):
            d, p = self.documento()
            for nome, y, v in (("uno", 300, "RISERVATO"), ("due", 600, "resta")):
                w = pymupdf.Widget()
                w.field_type, w.field_name, w.field_value, w.rect = pymupdf.PDF_WIDGET_TYPE_TEXT, nome, v, pymupdf.Rect(72, y, 250, y + 20)
                p.add_widget(w)
            p.add_text_annot((100, 300), "RISERVATO nota")
            p.add_freetext_annot(pymupdf.Rect(100, 300, 240, 318), "RISERVATO testo")
            p.set_rotation(giro)
            q = pymupdf.Rect(60, 290, 260, 330) * p.rotation_matrix
            q.normalize()
            zona = {"x0": q.x0 / p.rect.width, "x1": q.x1 / p.rect.width, "y0": q.y0 / p.rect.height, "y1": q.y1 / p.rect.height}
            fuori = self.crea("a.pdf", d.tobytes(), {"0": [zona]}, "controlla")
            self.assertNotIn("RISERVATO", self.tutto(fuori))
            with pymupdf.open(stream=fuori, filetype="pdf") as d:
                self.assertEqual([(w.field_name, w.field_value) for w in d[0].widgets()], [("due", "resta")])
                self.assertEqual(list(d[0].annots()), [])

    def test_il_controllo_se_ne_accorge(self):
        """Se la pulizia non funzionasse, il controllo finale lo deve dire."""
        import nascosti
        d, p = self.documento()
        d.set_toc([[1, f"Titolo {self.E}", 1]])
        p.insert_text((72, 200), self.E)
        with mock.patch.object(nascosti, "pulisci_pdf"):
            self.crea("a.pdf", d.tobytes(), atteso="controlla")

    def test_word_parti_interne(self):
        import docx
        d = docx.Document(io.BytesIO(finti.word()))
        cp = d.core_properties
        cp.identifier = cp.category = cp.version = cp.content_status = self.E
        d.add_picture(io.BytesIO(finti.foto()))
        d.add_paragraph("Testo normale che resta")
        buf = io.BytesIO()
        d.save(buf)
        fuori = io.BytesIO()
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        with zipfile.ZipFile(buf) as z, zipfile.ZipFile(fuori, "w") as u:
            for n in z.namelist():
                x = z.read(n)
                if n in ("customXml/item1.xml", "docProps/thumbnail.jpeg"):
                    continue
                if n == "word/document.xml":
                    x = x.replace(b"<pic:cNvPr ", b'<pic:cNvPr descr="Foto di Zanzibarri" ', 1)
                    nuovo = (f'<w:p {W}><w:bookmarkStart w:id="77" w:name="Scheda_Zanzibarri"/><w:bookmarkEnd w:id="77"/><w:r><w:t>Scrivi </w:t></w:r>'
                             '<w:del w:id="1" w:author="x"><w:r><w:delText>prova.inven</w:delText></w:r></w:del>'
                             '<w:del w:id="2" w:author="x"><w:r><w:delText>tata@example.com</w:delText></w:r></w:del>'
                             '<w:ins w:id="3" w:author="x"><w:r><w:t>qui</w:t></w:r></w:ins>'
                             '<w:r><w:t xml:space="preserve"> Zanzi</w:t></w:r><w:del w:id="4" w:author="x"><w:r><w:delText>barri</w:delText></w:r></w:del></w:p>')
                    x = x.replace(b"<w:sectPr", nuovo.encode() + b"<w:sectPr", 1)
                u.writestr(n, x)
            u.writestr("word/diagrams/data1.xml", '<d xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Zanzi</a:t></a:r><a:r><a:t>barri capo</a:t></a:r></a:p></d>')
            u.writestr("customXml/item1.xml", "<dati><nome>Zanzibarri</nome><numero>12</numero></dati>")
            u.writestr("docProps/thumbnail.jpeg", b"miniatura")
        dati = self.crea("a.docx", fuori.getvalue(), atteso="controlla")          # ci sono revisioni: si avvisa
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            xml = "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith((".xml", ".rels")))
            self.assertNotIn("docProps/thumbnail.jpeg", z.namelist())
        self.pulito(xml)
        self.pulito("".join(__import__("re").findall(r">([^<>]+)<", xml)))        # anche ricomponendo i pezzi
        self.assertIn("Testo normale che resta", xml)
        docx.Document(io.BytesIO(dati))


class Scansioni(Nascosti):
    """Le pagine fotografate: lettura, posizione delle parole e riserva."""
    RIGHE = ["Il signor Zanzibarri scrive a", "prova.inventata@example.com oggi", f"Codice fiscale {finti.CF}", "Perché così è più facile"]

    def setUp(self):
        import lettore
        if not lettore.pronto():
            self.skipTest("il motore nuovo non e' installato")
        self.l = lettore

    def leggi(self, pdf):
        import pymupdf
        with pymupdf.open(stream=pdf, filetype="pdf") as d:
            return self.l.testo(self.l.parole(d[0]))

    def test_tolti_i_pixel(self):
        for giro in (0, 90):
            with self.subTest(giro=giro):
                pdf, _ = finti.scansione(self.RIGHE, giro)
                if giro == 0:
                    self.assertEqual(self.leggi(pdf).splitlines(), self.RIGHE)
                fuori = self.crea("a.pdf", pdf, atteso=None)
                letto = self.leggi(fuori)
                self.pulito(letto)
                self.assertNotIn(finti.CF, letto)
                self.assertIn("facile", letto)

    def test_parole_intere(self):
        import pymupdf
        pdf, dove = finti.scansione(["Gianfilippo Esposito e Zoë Müller", "Via dell'Università 128/bis Wanda", "GK482LP Jolanda Mariagrazia Lo Cicero"])
        with pymupdf.open(stream=pdf, filetype="pdf") as d:
            parole = {w[4]: w for w in self.l.parole(d[0])}
        for w, (a, b) in dove.items():
            self.assertIn(w, parole)
            self.assertLess(parole[w][0], a, w)            # mai una lettera fuori dal riquadro…
            self.assertGreater(parole[w][2], b, w)
            self.assertLess(parole[w][2] - parole[w][0], b - a + 9, w)     # …ne' le parole vicine dentro

    def test_senza_internet(self):
        import socket
        self.l._motore = None
        with mock.patch.object(socket, "socket", side_effect=AssertionError("ha provato a usare internet")):
            self.assertIn("Zanzibarri", self.leggi(finti.scansione(self.RIGHE)[0]))

    def test_riserva(self):
        import documenti
        pdf = finti.scansione(self.RIGHE)[0]
        with mock.patch.object(self.l, "_motore", False):
            self.assertFalse(documenti._motore_nuovo())
            self.assertIn("Zanzibarri", documenti.estrai("a.pdf", pdf)[0])
        with mock.patch.object(self.l, "parole", side_effect=RuntimeError("bloccato")):
            self.assertIn("Zanzibarri", documenti.estrai("a.pdf", pdf)[0])
        self.assertFalse(self.l.adatto(["ita", "ukr"]))
        self.assertTrue(self.l.adatto(["ita", "eng", "ron"]))

    def test_due_colonne(self):
        import pymupdf
        sin, des = [f"sinistra riga numero {i} lunga abbastanza" for i in range(8)], [f"destra riga numero {i} lunga abbastanza" for i in range(8)]
        d = pymupdf.open()
        p = d.new_page(width=595, height=842)
        for i in range(8):
            p.insert_text((50, 100 + i * 20), sin[i], fontsize=11)
            p.insert_text((320, 100 + i * 20), des[i], fontsize=11)
        self.assertEqual(self.l.testo(self.l.parole(p)).splitlines(), sin + des)

    def test_esporta(self):
        import docx
        import esporta
        import modifica
        r = modifica.carica("a.pdf", finti.scansione(self.RIGHE)[0])
        dati = esporta.da_modifica(r["id"], {"formato": "docx"})[0]
        testo = "\n".join(p.text for p in docx.Document(io.BytesIO(dati)).paragraphs)
        for riga in self.RIGHE:
            self.assertIn(riga, " ".join(testo.split()))


# le prove ereditate da Nascosti restano una volta sola
for _n in [n for n in dir(Nascosti) if n.startswith("test_")]:
    setattr(Scansioni, _n, None)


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

    def test_sblocca(self):
        import pymupdf
        import salva_pdf
        import sblocca
        chiuso, bloccato = finti.protetto("Perché€1"), finti.protetto()
        with self.assertRaises(salva_pdf.ServePassword):
            salva_pdf.apri(chiuso, "a.pdf")
        for sbagliata in ("", "perché€1", "x" * 500):
            with self.assertRaises(ValueError):
                sblocca.togli("a.pdf", chiuso, sbagliata)
        # la password dei permessi vale come quella di apertura; se il PDF si apre da solo non serve niente
        for dati, password in ((chiuso, "Perché€1"), (chiuso, "capo"), (bloccato, ""), (bloccato, "a caso")):
            with pymupdf.open(stream=sblocca.togli("a.pdf", dati, password), filetype="pdf") as d, pymupdf.open(stream=finti.lettera(), filetype="pdf") as prima:
                self.assertFalse(d.needs_pass or d.metadata["encryption"])
                self.assertEqual([p.get_text() for p in d], [p.get_text() for p in prima])
        r = sblocca.analizza("a.pdf", bloccato)
        self.assertTrue(r["protetto"] and len(r["divieti"]) == 6 and not r["firmato"])
        r = sblocca.analizza("a.pdf", finti.lettera())
        self.assertEqual((r["protetto"], r["divieti"], r["pagine"]), (False, [], 3))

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

    def test_caratteri_originali(self):
        o = self.m.originale("ABCDEF+RalewayInventato-Bold", 4)
        self.assertEqual((o["nome"], o["presente"], o["cercabile"], o["al_posto"]), ("Raleway Inventato", False, True, "helv"))
        self.assertEqual(self.m.originale("GaramondInventato", 4)["al_posto"], "tiro")
        self.assertTrue(self.m.originale("Helvetica-Bold", 0)["presente"])
        self.assertFalse(self.m.originale("CIDFont+F1", 0)["cercabile"])
        self.assertEqual(self.r["aspetto"]["colori"], ["#000000"])
        self.assertEqual([c["nome"] for c in self.r["aspetto"]["caratteri"]], ["Helvetica"])

    def test_carattere_mancante_segnalato(self):
        """Un carattere dentro il PDF ma non su questo PC, con poche lettere: il salvataggio deve dire che l'ha sostituito."""
        r = self.m.carica("a.pdf", finti.carattere_raro())
        riga = {**r["pagine"][0]["righe"][0], "uid": 1, "tipo": "riga", "pagina": 0, "indice": 0, "testo": "Zeta Quinta"}
        self.assertEqual((riga["originale"]["nome"], riga["originale"]["presente"], riga["colore"]), ("Inventato", False, "#00857c"))
        self.assertEqual(self.m.crea(r["id"], {"nome": "a.pdf", "oggetti": [riga]})[1]["sostituiti"], [("Inventato", riga["font"])])
        self.assertEqual(self.m.crea(r["id"], {"nome": "a.pdf", "oggetti": [{**riga, "fontScelto": True}]})[1]["sostituiti"], [])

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


class Elenco(unittest.TestCase):
    def setUp(self):
        import elenco
        import moduli
        self.e, self.m = elenco, moduli
        self.id = moduli.carica("attestato.pdf", finti.attestato())["id"]
        self.campi = [{**moduli._nuovo(0, [171, 220, 671, 270], "testo", "Nome e cognome", 30), "allinea": 1, "uid": 1},
                      {**moduli._nuovo(0, [500, 440, 700, 460], "testo", "Data", 12), "uid": 2, "valore": "19/12/2026"}]
        self.r = {"nome": "attestato.pdf", "campi": self.campi, "colonne": ["Cognome", "Nome"], "abbina": {"1": "«Nome» «Cognome»"},
                  "righe": [["Rossi", "Maria"], ["Șerban", "Łukasz"], ["Rossi", "Maria"]], "nomi": "Attestato «Cognome» «Nome»"}

    def crea(self, **k):
        return self.e.crea(self.id, {**self.r, **k})

    def test_excel_come_si_vede(self):
        f = self.e.leggi("alunni.xlsx", finti.alunni())["fogli"][0]
        self.assertEqual(f["righe"][1], ["Cognome", "Nome", "Nato il", "CAP"])
        self.assertEqual(f["righe"][2], ["Rossi", "Maria", "10/10/2006", "00184"])
        self.assertEqual(f["nascoste"], [4])
        f = self.e.leggi("n.xlsx", finti.excel([("a", (7, 0), (0.1 + 0.2, 0), (1250.5, 3), (0.5, 4), (-3, 0))]))["fogli"][0]
        self.assertEqual(f["righe"], [["a", "7", "0,3", "1.250,50 €", "50%", "-3"]])

    def test_csv(self):
        for testo, codifica in (("Cognome;Nome\nD'Amico;Zoë\n", "cp1252"), ("Cognome,Nome\nD'Amico,Zoë\n", "utf-8-sig"), ("Cognome\tNome\nD'Amico\tZoë\n", "utf-16")):
            self.assertEqual(self.e.leggi("a.csv", testo.encode(codifica))["fogli"][0]["righe"], [["Cognome", "Nome"], ["D'Amico", "Zoë"]])

    def test_elenchi_sbagliati(self):
        for nome, dati in (("a.xlsx", b"PK rotto"), ("a.xls", b"\xd0\xcf\x11\xe0" + b"0" * 99), ("a.pdf", b"%PDF"), ("a.csv", b""), ("a.xlsx", finti.word())):
            with self.assertRaises(ValueError):
                self.e.leggi(nome, dati)

    def test_un_pdf_per_ciascuno(self):
        dati, info, nome, _ = self.crea()
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            self.assertEqual(z.namelist(), ["Attestato Rossi Maria.pdf", "Attestato Șerban Łukasz.pdf", "Attestato Rossi Maria (2).pdf"])
            for n, atteso in zip(z.namelist(), ("Maria Rossi", "Łukasz Șerban", "Maria Rossi")):
                t = finti.testo(z.read(n))
                for x in (atteso, "ATTESTATO DI PARTECIPAZIONE", "19/12/2026"):
                    self.assertIn(x, t)
        self.assertEqual((info["quanti"], info["n_vuoti"], info["n_ridotti"]), (3, 0, 0))

    def test_un_pdf_solo(self):
        import pymupdf
        with pymupdf.open(stream=self.crea(uscita="unico")[0], filetype="pdf") as d:
            self.assertEqual(len(d), 3)
            self.assertIn("Łukasz Șerban", d[1].get_text())
            self.assertFalse(list(d[0].widgets()))

    def test_testo_lungo(self):
        import pymupdf
        dati, info, *_ = self.crea(righe=[["Esposito De Santis di Villafranca", "Maria Concetta"]], uscita="prova")
        self.assertTrue(info["ridotti"])
        with pymupdf.open(stream=dati, filetype="pdf") as d:
            for x0, _, x1, *_ in (w for w in d[0].get_text("words") if "Concetta" in w[4] or "Villafranca" in w[4]):
                self.assertTrue(171 <= x0 and x1 <= 671)
        with self.assertRaisesRegex(ValueError, "Riga 1.*troppo lungo"):
            self.crea(righe=[["x" * 300, "y"]])

    def test_altri_campi_compilabili(self):
        import pymupdf
        with pymupdf.open(stream=self.crea(uscita="prova", compilabile=True)[0], filetype="pdf") as d:
            self.assertEqual([w.field_name for w in d[0].widgets()], ["Data"])
            self.assertIn("Maria Rossi", d[0].get_text())

    def test_calcoli_e_caselle(self):
        n = self.m._nuovo
        self.campi += [{**n(0, [80, 300, 180, 320], "testo", "a"), "uid": 3, "formato": "numero"}, {**n(0, [80, 330, 180, 350], "testo", "b"), "uid": 4, "formato": "numero", "valore": "10"},
                       {**n(0, [80, 360, 180, 380], "testo", "t"), "uid": 5, "formato": "euro", "calcolo": {"op": "somma", "fonti": [3, 4]}},
                       {**n(0, [300, 300, 400, 320], "caselle", "cod"), "uid": 6, "maxlen": 5}, {**n(0, [300, 330, 312, 342], "spunta", "s"), "uid": 7}]
        r = {"colonne": ["v", "c", "s"], "righe": [["1.250,50", "00184", "Sì"]], "abbina": {"3": "«v»", "6": "«c»", "7": "«s»"}, "nomi": "«c»"}
        t = finti.testo(self.crea(uscita="prova", **r)[0])
        self.assertIn("1.260,50 €", t)
        self.assertIn("0\n0\n1\n8\n4", t)
        with self.assertRaisesRegex(ValueError, "caselle"):
            self.crea(**{**r, "righe": [["1", "1234567", ""]]})
        with self.assertRaisesRegex(ValueError, "calcoli"):
            self.crea(compilabile=True, **r)

    def test_nomi_di_file(self):
        usati = set()
        self.assertEqual([self.e._nome_file(x, usati) for x in ("a/b: c?", "con", "..", "A b c")], ["a b c.pdf", "_con.pdf", "documento.pdf", "A b c (2).pdf"])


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

    def test_scaduta_non_si_apre(self):
        self.b.salva(self.corpo)
        vecchio = time.time() - (self.b.GIORNI + 1) * 86400
        for p in self.b._cartella().iterdir():
            os.utime(p, (vecchio, vecchio))
        for leggi in (self.b.pdf, self.b.apri):                # senza passare prima dall'elenco
            with self.assertRaises(ValueError):
                leggi(self.id)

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
