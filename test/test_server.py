"""Il programma acceso davvero: pagine, protezioni, file scaduti e bozze."""
import json
import os
import unittest

import finti
from programma import Programma
from versione import VERSIONE

NOSTRA = {"X_Anonimizzatore": "1"}


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Programma()
        cls.addClassCleanup(cls.p.spegni)

    def test_cartella_solo_dalla_pagina(self):
        self.assertEqual(self.p.chiedi("/moduli/elenco/crea", {"uscita": "cartella", "dove": "download", "righe": [["a"]]})[0], 403)
        self.assertEqual(self.p.chiedi("/moduli/elenco/apri", {})[0], 403)
        for dove in ("download", "C:/Windows"):            # una richiesta sbagliata non lascia cartelle
            r = self.p.chiedi("/moduli/elenco/crea", {"uscita": "cartella", "dove": dove, "nome": "x.pdf", "righe": []}, X_Anonimizzatore="1")
            self.assertIn("errore", json.loads(r[2]))
        self.assertEqual(os.listdir(self.p.uscita.name), [])

    def test_schermo_solo_dalla_pagina(self):
        self.assertEqual(self.p.chiedi("/schermo", {"titolo": "Modifica PDF"})[0], 403)
        self.assertEqual(json.loads(self.p.chiedi("/schermo", {"titolo": "Modifica PDF"}, X_Anonimizzatore="1")[2]), {"premuto": False})

    def test_pagine(self):
        for x in ("/", "/comprimi", "/pagine", "/pulisci", "/sblocca", "/immagini", "/moduli", "/modifica", "/aggiornamenti", "/passaggio.js", "/bozze.js", "/elenco.js", "/interfaccia.js", "/schermo.js", "/aspetto.js", "/password.js", "/firma.js", "/menu.js", "/interfaccia.css"):
            codice, _, corpo = self.p.chiedi(x)
            self.assertEqual(codice, 200, x)
            self.assertGreater(len(corpo), 1000, x)
            if not x.endswith((".js", ".css")):
                self.assertEqual(corpo.count(f">v{VERSIONE}</small></h1>".encode()), 1, x)
        self.assertEqual(json.loads(self.p.chiedi("/stato")[2])["versione"], VERSIONE)

    def test_altri_siti_non_comandano(self):
        nostro = f"http://127.0.0.1:{self.p.porta}"
        for altro in ({"Origin": "https://sito.example"}, {"Origin": "null"}, {"Host": "sito.example"}, {"Sec_Fetch_Site": "cross-site"}):
            for x in ("/chiudi", "/modifica/crea"):        # niente prove su /liste: sono quelle vere
                self.assertEqual(self.p.chiedi(x, {}, **altro)[0], 403, (x, altro))
        self.assertEqual(self.p.chiedi("/liste", Host="sito.example")[0], 403)
        self.assertEqual(self.p.chiedi("/", Sec_Fetch_Site="cross-site")[0], 200)            # un link al programma si apre
        self.assertEqual(self.p.chiedi("/liste", Origin=nostro)[0], 200)                      # e il programma e' ancora acceso
        self.assertEqual(self.p.chiedi("/modifica/crea", {"id": "0" * 12, "oggetti": []}, Origin=nostro, Sec_Fetch_Site="same-origin")[0], 200)

    def test_password(self):
        import base64
        chiuso = finti.protetto("segreta")
        for x in ("/modifica/carica", "/moduli/carica", "/unisci/carica", "/pulisci/analizza", "/pulisci/crea", "/comprimi/pdf", "/immagini/da_pdf", "/sblocca/analizza"):
            c, h, corpo = self.p.chiedi(x, chiuso, X_Nome="a.pdf", **NOSTRA)
            self.assertEqual((c, h["X-Serve-Password"]), (200, "1"), x)
            self.assertIn("password", json.loads(corpo)["errore"], x)
        c, h, corpo = self.p.chiedi("/documenti/analizza", {"nome": "a.pdf", "dati": base64.b64encode(chiuso).decode()})
        self.assertEqual(h["X-Serve-Password"], "1")
        self.assertEqual(self.p.chiedi("/sblocca", chiuso, X_Nome="a.pdf", X_Password="segreta")[0], 403)      # solo dalla nostra pagina
        self.assertIn("sbagliata", json.loads(self.p.chiedi("/sblocca", chiuso, X_Nome="a.pdf", X_Password="no", **NOSTRA)[2])["errore"])
        self.assertEqual(self.p.chiedi("/sblocca", chiuso, X_Nome="a.pdf", X_Password="segreta", **NOSTRA)[2][:5], b"%PDF-")

    def test_menu_del_programma(self):
        self.assertEqual(self.p.chiedi("/info")[0], 403)
        self.assertEqual(self.p.chiedi("/icona", b"")[0], 403)
        r = json.loads(self.p.chiedi("/info", **NOSTRA)[2])
        self.assertEqual(r["versione"], VERSIONE)
        self.assertIn(f"**Versione {VERSIONE}**", r["novita"])
        self.assertIn("ANONIMIZZA", r["guida"])
        self.assertIn("Non sono riuscito", json.loads(self.p.chiedi("/icona", b"", **NOSTRA)[2])["messaggio"])      # nelle prove il Desktop vero non si tocca

    def test_file_del_programma_non_si_leggono(self):
        for x in ("/app.py", "/bozze.py", "/liste_personali.json", "/../app.py", "/..%2Fapp.py"):
            self.assertEqual(self.p.chiedi(x)[0], 404, x)

    def test_scaduto_e_rimesso(self):
        c, h, corpo = self.p.chiedi("/modifica/crea", {"id": "0" * 12, "oggetti": []})
        self.assertEqual((c, h["X-Scaduto"]), (200, "1"))
        self.assertIn("scaduto", json.loads(corpo)["errore"])
        for strumento in ("modifica", "moduli"):
            r = json.loads(self.p.chiedi(f"/{strumento}/carica", finti.modulo(), X_Nome="a.pdf", X_Id="abcdefabcdef")[2])
            self.assertEqual(r["id"], "abcdefabcdef")
            r = json.loads(self.p.chiedi(f"/{strumento}/carica", finti.modulo(), X_Nome="a.pdf", X_Id="../../x")[2])
            self.assertRegex(r["id"], "^[0-9a-f]{12}$")
        c, h, corpo = self.p.chiedi("/moduli/crea", {"id": "0" * 12, "nome": "a.pdf", "campi": []})
        self.assertEqual(h["X-Scaduto"], "1")

    def test_bozze_solo_dalla_nostra_pagina(self):
        for azione in ("salva", "apri", "pdf", "elimina", "attivo"):
            self.assertEqual(self.p.chiedi("/bozze/" + azione, {"id": "0" * 12})[0], 403)
            self.assertEqual(self.p.chiedi("/bozze/" + azione, {"id": "0" * 12}, Host="sito.example", **NOSTRA)[0], 403)
        self.assertTrue(json.loads(self.p.chiedi("/bozze?tipo=moduli")[2])["attivo"])

    def test_errori_chiari(self):
        c, _, corpo = self.p.chiedi("/comprimi/pdf", b"non sono un pdf", X_Nome="a.pdf")
        self.assertIn("errore", json.loads(corpo))
        self.assertLess(c, 500)


if __name__ == "__main__":
    unittest.main()
