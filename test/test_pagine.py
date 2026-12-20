"""Le pagine nel browser vero: modifiche, salvataggio automatico, programma riavviato, scheda chiusa."""
import base64
import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

import browser
import finti
from programma import Programma


@unittest.skipUnless(browser.trova(), "Chrome o Edge non trovati")
class Pagine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Programma()
        cls.addClassCleanup(cls.p.spegni)
        cls.b = browser.Browser()
        cls.addClassCleanup(cls.b.chiudi)
        t = tempfile.TemporaryDirectory(prefix="anonimizzatore_test_")
        cls.addClassCleanup(t.cleanup)
        cls.dir = Path(t.name)
        for nome, dati in (("lettera.pdf", finti.lettera()), ("modulo.pdf", finti.modulo()), ("chiuso.pdf", finti.protetto("Perché€1")), ("bloccato.pdf", finti.protetto()), ("firma.png", finti.firma()), ("attestato.pdf", finti.attestato()), ("alunni.xlsx", finti.alunni())):
            (cls.dir / nome).write_bytes(dati)

    def setUp(self):
        self.schede = []

    def tearDown(self):
        errori = [e for s in self.schede for e in s.errori]
        for s in self.schede:
            try:
                s.chiudi()
            except OSError:
                pass
        time.sleep(.5)                                    # una scheda che si chiude puo' finire l'ultima copia
        for b in self.bozze():
            self.p.chiedi("/bozze/elimina", {"id": b["id"]}, X_Anonimizzatore="1")
        self.assertEqual(errori, [], "errori JavaScript nella pagina")

    def apri(self, pagina):
        s = self.b.scheda(self.p.url + pagina)
        self.schede.append(s)
        return s

    def bozze(self):
        return json.loads(self.p.chiedi("/bozze")[2])["bozze"]

    def cambia_riga(self, s, vecchio, nuovo):
        """Come una persona: clic sulla scritta, si riscrive, Invio."""
        for _ in range(40):                               # appena aperto, il foglio si sta ancora sistemando
            x, y = s.js(f"""(()=>{{for(const [n,p] of doc.pagine.entries())for(const r of p.righe)if(r.testo.includes({json.dumps(vecchio)})){{
                const b=document.querySelector('.pagina[data-n="'+n+'"]').getBoundingClientRect();return [b.x+(r.rect[0]+20)*scala,b.y+(r.rect[1]+r.rect[3])/2*scala]}}}})()""")
            s.punto(x, y)
            if s.js("document.activeElement.classList.contains('penna')"):
                break
            time.sleep(.2)
        s.js("document.activeElement.select()")
        s.scrivi(nuovo)

    def test_caratteri_e_colori_originali(self):
        (self.dir / "raro.pdf").write_bytes(finti.carattere_raro())
        s = self.apri("/modifica")
        s.file("#file", self.dir / "raro.pdf")
        s.aspetta("doc")
        self.assertIn("manca il carattere Inventato", s.js("$('esito').innerText"))
        self.assertIn("google.com/search", s.js("document.querySelector('#aspettoDoc a').href"))
        self.cambia_riga(s, "Attestato", "Zeta Quinta")
        self.assertEqual(s.js("$('t_font').value"), "originale")
        self.assertIn("#00857C", s.js("$('t_origine').innerText"))
        s.js("$('t_colore').value='#ff0000';$('t_colore').dispatchEvent(new Event('input'));$('t_colore').dispatchEvent(new Event('change'))")
        self.assertEqual(s.js("oggetti[0].colore"), "#ff0000")
        s.js("document.querySelector('#t_colore_tinte button').click()")                    # si torna al colore originale
        self.assertEqual(s.js("oggetti[0].colore"), "#00857c")
        s.js("$('t_font').value=originale(oggetti[0]).font;$('t_font').onchange()")      # vuole proprio il sostituto
        self.assertEqual(s.js("[$('t_font').value===originale(oggetti[0]).font,oggetti[0].fontScelto]"), [True, True])
        s.js("$('t_font').value='originale';$('t_font').onchange()")
        self.assertEqual(s.js("[$('t_font').value,oggetti[0].fontScelto??null]"), ["originale", None])
        s.js("$('crea').onclick()")
        s.aspetta("$('esito').innerText.includes('manca il carattere «Inventato»')")

    def test_tutte_le_pagine_si_aprono(self):
        for x in ("/", "/comprimi", "/pagine", "/pulisci", "/sblocca", "/immagini", "/moduli", "/modifica", "/aggiornamenti"):
            s = self.apri(x)
            self.assertGreater(s.js("document.body.innerText.length"), 100, x)
            self.assertTrue(s.js("document.documentElement.scrollWidth<=innerWidth+1"), x)

    def test_menu_sempre_uguale(self):
        posti = {}
        for x in ("/", "/comprimi", "/pagine", "/pulisci", "/sblocca", "/immagini", "/moduli", "/modifica", "/aggiornamenti"):
            s = self.apri(x)
            for w in (1920, 1400, 1280):
                s.fai("Emulation.setDeviceMetricsOverride", width=w, height=2500, deviceScaleFactor=1, mobile=False)      # alta: senza barra di scorrimento
                time.sleep(.2)
                posti.setdefault(w, []).append(s.js("[document.querySelector('header').offsetHeight,...[...document.querySelectorAll('header nav a,header>button')].map(a=>Math.round(a.getBoundingClientRect().x))].join(' ')"))
        for w, p in posti.items():
            self.assertEqual(len(set(p)), 1, f"{w}: {p}")

    def test_menu_del_logo(self):
        s = self.apri("/comprimi")
        s.clic("#logo")
        s.aspetta("document.querySelector('#menuLogo').open&&document.querySelector('#menuLogo .ml_testa')")
        s.clic("#menuLogo [data-voce=novita]")
        s.aspetta("document.querySelector('#menuLogo h3 small')")
        s.clic("#menuLogo [data-voce=guida]")
        s.aspetta("document.querySelectorAll('#menuLogo details').length>10")
        s.clic("#menuLogo [data-torna]")
        self.assertFalse(s.js("document.querySelector('#menuLogo').open"))
        s.clic("#logo")
        s.clic("#menuLogo nav a")
        s.aspetta("location.pathname==='/aggiornamenti'&&document.querySelector('#controlla')")

    def test_stato_del_modello_solo_in_anonimizza(self):
        s = self.apri("/")
        self.assertTrue(s.js("!!document.querySelector('main .segni #stato')&&!document.querySelector('header #stato')"))
        s.aspetta("document.body.dataset.modello==='errore'")                 # nelle prove il modello non c'e'
        s.js("statoModello('⏳','Caricamento del modello…')")
        self.assertTrue(s.js("$('attesa').offsetHeight>0&&getComputedStyle(document.querySelector('.lettura')).animationName==='leggi'"))
        s.js("pronto=true;statoModello('✅','Modello pronto')")
        self.assertTrue(s.js("$('attesa').offsetHeight===0&&$('stato').innerText.includes('Modello pronto')"))

    def test_modifica_dall_inizio_alla_fine(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "lettera.pdf")
        s.aspetta("doc&&doc.pagine.length===3")
        self.cambia_riga(s, "Importo totale", "Importo totale 777 euro")
        s.aspetta("document.querySelector('#copiaAuto').textContent.startsWith('Copia automatica')")
        self.assertEqual(len(self.bozze()), 1)

        # mentre e' aperto qui, un'altra scheda non lo propone
        altra = self.apri("/modifica")
        altra.js("new Promise(r=>setTimeout(r,700))")
        self.assertEqual(altra.js("document.querySelectorAll('#bozze .bozza').length"), 0)

        # la scheda si chiude di colpo e il programma si riavvia: il lavoro si riprende
        s.chiudi()
        self.schede.remove(s)
        self.p.spegni()
        self.p.accendi()
        s = self.apri("/modifica")
        s.aspetta("document.querySelector('#bozze .riprendi')")
        s.clic("#bozze .riprendi")
        s.aspetta("doc&&oggetti.length")
        self.assertEqual(s.js("oggetti[0].testo"), "Importo totale 777 euro")
        s.js("bozzeProva.giro()")
        s.clic("#crea")
        t = finti.testo(s.scaricato("lettera_modificato.pdf"))
        self.assertIn("777 euro", t)
        self.assertNotIn("250 euro", t)
        s.js("bozzeProva.giro()")
        self.assertEqual(self.bozze(), [])                # salvato: la copia sparisce

        # Annulla riporta al PDF di partenza
        s.clic("#annulla")
        self.assertEqual(s.js("modifiche().length"), 0)

    def test_programma_riavviato_con_la_scheda_aperta(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "lettera.pdf")
        s.aspetta("doc")
        self.cambia_riga(s, "Importo totale", "Importo totale 555 euro")
        self.p.spegni()
        self.p.accendi()
        s.clic("#crea")
        self.assertIn("555 euro", finti.testo(s.scaricato("lettera_modificato.pdf")))

    def trascina(self, s, punti):
        for i, (x, y) in enumerate(punti):
            s.fai("Input.dispatchMouseEvent", type="mouseMoved" if i else "mousePressed", x=x, y=y, button="left", buttons=1, clickCount=1)
        s.fai("Input.dispatchMouseEvent", type="mouseReleased", x=x, y=y, button="left", clickCount=1)

    def password(self, s, testo="Perché€1"):
        s.aspetta("document.querySelector('#dlgPassword')?.open")
        s.scrivi(testo)
        s.clic("#pw_si")

    def test_sblocca(self):
        import pymupdf
        s = self.apri("/sblocca")
        s.file("#file", self.dir / "bloccato.pdf")                    # si apre da solo: nessuna domanda
        s.aspetta("document.querySelector('[data-scarica]')")
        self.assertFalse(s.js("!!document.querySelector('#dlgPassword')"))
        s.clic("[data-scarica]")
        with pymupdf.open(stream=s.scaricato("bloccato_senza_password.pdf"), filetype="pdf") as d:
            self.assertEqual((d.metadata["encryption"], len(d)), (None, 3))
        s.file("#file", self.dir / "chiuso.pdf")
        self.password(s, "sbagliata")
        s.aspetta("$('pw_errore').textContent.includes('sbagliata')")
        s.js("$('pw_campo').select()")
        self.password(s)
        s.aspetta("document.querySelectorAll('[data-scarica]').length===2")
        s.file("#file", self.dir / "chiuso.pdf")                      # la stessa password non si chiede due volte
        s.aspetta("document.querySelectorAll('[data-scarica]').length===3")
        self.assertFalse(s.js("$('dlgPassword').open"))

    def test_password_annullata_e_anonimizza(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "chiuso.pdf")
        s.aspetta("document.querySelector('#dlgPassword')?.open")
        s.clic("#pw_no")
        s.aspetta("document.querySelector('#esito .errore')?.textContent.includes('password')")
        s.js("""fetch('/documenti/analizza',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({nome:'chiuso.pdf',dati:'%s'})}).then(r=>r.json()).then(r=>window.risposta=r);0""" % base64.b64encode((self.dir / "chiuso.pdf").read_bytes()).decode())
        self.password(s)
        self.assertNotIn("password", json.dumps(s.aspetta("window.risposta")))       # Anonimizza manda il file dentro un JSON

    def test_penna_firma_a_mano_e_testo(self):
        import pymupdf
        s = self.apri("/modifica")
        s.file("#file", self.dir / "chiuso.pdf")
        self.password(s)
        s.aspetta("typeof doc!=='undefined'&&doc&&document.querySelector('.pagina img')")
        s.clic("[data-modo=penna]")
        x, y = s.js("(r=>[r.x,r.y])(document.querySelector('.pagina').getBoundingClientRect())")
        self.trascina(s, [(x + 100 + i * 5, y + 260 + i % 7 * 4) for i in range(40)])
        s.aspetta("oggetti.length===1&&oggetti[0].tipo==='tratto'")
        self.trascina(s, [(x + 100 + i * 5, y + 330) for i in range(20)])      # la penna resta in mano
        s.aspetta("oggetti.length===2")
        s.clic("#btnFirma")
        s.clic("#disegnaFirma")
        fx, fy = s.js("(r=>[r.x,r.y])(document.querySelector('#aMano canvas').getBoundingClientRect())")
        self.trascina(s, [(fx + 60 + i * 5, fy + 60 + i % 9 * 6) for i in range(50)])
        s.clic("#am_usa")
        s.aspetta("!$('dlgFirma').open&&modo==='firma'")
        s.punto(x + 250, y + 430)
        s.aspetta("oggetti.length===3")
        s.js("creaPDF().then(r=>r.blob.arrayBuffer()).then(b=>window.fatto=btoa(String.fromCharCode(...new Uint8Array(b))))")
        with pymupdf.open(stream=base64.b64decode(s.aspetta("window.fatto")), filetype="pdf") as d:
            self.assertFalse(d.needs_pass or d.metadata["encryption"])
            self.assertEqual(len(d[0].get_drawings()), 2)
            self.assertEqual(len(d[0].get_images()), 1)
            scala, attesi = s.js("[scala,oggetti[0].rect]")
            self.assertLess(max(abs(a - b) for a, b in zip(d[0].get_drawings()[0]["rect"], attesi)), 4)
        r = s.js("creaPDF('txt').then(r=>r.blob.text())")
        self.assertIn("Importo totale 250 euro", r)
        self.assertIn("Terza pagina", r)

    def test_firma_ripresa(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "lettera.pdf")
        s.aspetta("doc")
        s.clic("#btnFirma")
        s.file("#fileFirma", self.dir / "firma.png")
        s.aspetta("modo==='firma'")
        x, y = s.js("(r=>[r.x+r.width/2,r.y+300])(document.querySelector('.pagina').getBoundingClientRect())")
        s.punto(x, y)
        s.aspetta("oggetti.some(c=>c.firma)")
        s.js("bozzeProva.giro()")
        s.chiudi()
        self.schede.remove(s)
        s = self.apri("/modifica")
        s.aspetta("document.querySelector('#bozze .riprendi')")
        s.clic("#bozze .riprendi")
        s.aspetta("doc&&oggetti.some(c=>c.firma)")
        self.assertEqual(s.js("elencoFirme.length"), 1)
        self.assertTrue(s.js("(i=>!immagini[i+'s']&&!immagini[i])('i'+numeroImmagine)"))      # la prossima immagine non copre la firma
        s.clic("#crea")
        import pymupdf
        with pymupdf.open(stream=s.scaricato("lettera_modificato.pdf"), filetype="pdf") as d:
            self.assertEqual(len(d[0].get_images()), 1)

    def test_elimina_e_spegni(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "lettera.pdf")
        s.aspetta("doc")
        self.cambia_riga(s, "Importo totale", "Altro testo")
        s.js("bozzeProva.giro()")
        self.assertEqual(len(self.bozze()), 1)
        s.chiudi()
        self.schede.remove(s)
        s = self.apri("/modifica")
        s.aspetta("document.querySelector('#bozze .bozza')")
        s.risposta = False
        s.clic("#bozze .bozza button:last-child")         # alla domanda rispondo no
        self.assertEqual(len(self.bozze()), 1)
        s.risposta = True
        s.clic("#bozze .bozza button:last-child")
        s.aspetta("!document.querySelector('#bozze .bozza')")
        self.assertEqual(self.bozze(), [])
        s.clic("#autosalva input")
        s.aspetta("fetch('/bozze').then(r=>r.json()).then(r=>!r.attivo)")
        s.clic("#autosalva input")
        s.aspetta("fetch('/bozze').then(r=>r.json()).then(r=>r.attivo)")

    def test_moduli_dall_inizio_alla_fine(self):
        import pymupdf
        s = self.apri("/moduli")
        s.file("#file", self.dir / "modulo.pdf")
        s.aspetta("doc&&campi.length===3")
        s.js("salvaStato();campi[0].nome='cognome_prova';campi.splice(2,1);$('blocca-calcoli').checked=true;aggiorna()")
        s.aspetta("document.querySelector('#copiaAuto').textContent.startsWith('Copia automatica')")
        s.chiudi()
        self.schede.remove(s)
        self.p.spegni()
        self.p.accendi()
        s = self.apri("/moduli")
        s.aspetta("document.querySelector('#bozze .riprendi')")
        s.clic("#bozze .riprendi")
        s.aspetta("doc&&campi.length===2")
        self.assertTrue(s.js("$('blocca-calcoli').checked"))
        s.clic("#crea")
        with pymupdf.open(stream=s.scaricato("modulo_compilabile.pdf"), filetype="pdf") as d:
            nomi = [w.field_name for w in d[0].widgets()]
        self.assertEqual(len(nomi), 2)
        self.assertIn("cognome_prova", nomi)
        s.js("bozzeProva.giro()")
        self.assertEqual(self.bozze(), [])

    def test_passaggio_fra_strumenti(self):
        s = self.apri("/modifica")
        s.file("#file", self.dir / "lettera.pdf")
        s.aspetta("doc&&doc.pagine.length===3")
        self.cambia_riga(s, "Gentile cliente", "Riga passata")
        s.clic('header nav a[href="/moduli"]')
        s.aspetta("document.querySelector('#passaPDF').open")
        s.clic("#passaPDF .principale")
        m = self.b.aperta_da_sola("/moduli")
        self.schede.append(m)
        m.aspetta("typeof doc!=='undefined'&&doc&&doc.pagine.length===3")
        self.assertTrue(m.js("document.body.classList.contains('editor')"))
        m.js("$('crea').click()")
        self.assertIn("Riga passata", finti.testo(m.scaricato("lettera_compilabile.pdf")))

    def test_tutto_schermo_di_riserva(self):
        """Senza F11: la scelta di un file chiude il tutto schermo, la pagina lo rimette al primo clic, Esc rinuncia."""
        s = self.apri("/modifica")
        s.fai("Page.bringToFront")                        # il browser lo concede solo alla scheda davanti
        aspetto = "document.documentElement.classList.contains('schermo')"
        for esc in (False, True):
            for _ in range(5):                            # la testata si sta ancora sistemando
                s.clic("header [data-schermo]")
                time.sleep(1.5)
                if s.js("!!document.fullscreenElement"):
                    break
            s.js("$('file').dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));document.fullscreenElement&&document.exitFullscreen().catch(()=>1).then(()=>1)")
            s.aspetta("!document.fullscreenElement")
            self.assertTrue(s.js(aspetto))
            if esc:
                s.js("document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
                self.assertFalse(s.js(aspetto))
            s.punto(8, 400)
            time.sleep(1)
            self.assertEqual(s.js("!!document.fullscreenElement"), not esc)
            s.js("document.fullscreenElement&&document.exitFullscreen().then(()=>1)")
            s.aspetta("!" + aspetto)

    def test_pannello_e_barra(self):
        """La barra non deve avere lo scorrimento se ci sta, e il pannello si chiude e si riapre."""
        for pagina, f in (("/modifica", "lettera.pdf"), ("/moduli", "modulo.pdf")):
            s = self.apri(pagina)
            s.file("#file", self.dir / f)
            s.aspetta("doc&&!$('pannello').hidden")
            s.aspetta("$('barra').offsetHeight-$('barra').clientHeight<6")
            s.js("$('proprieta-toggle').click()")
            s.aspetta("$('pannello').offsetWidth===0")
            s.js("$('proprieta-toggle').click()")
            s.aspetta("$('pannello').offsetWidth>0")

    def test_attestati_da_excel(self):
        s = self.apri("/moduli")
        s.file("#file", self.dir / "attestato.pdf")
        s.aspetta("doc")
        for _ in range(40):                               # appena aperto, la barra si sta ancora sistemando
            s.clic("#btnElenco")
            if s.js("$('dlgElenco').open"):
                break
            time.sleep(.2)
        s.file("#e_file", self.dir / "alunni.xlsx")
        s.aspetta("document.querySelectorAll('#dlgElenco tbody tr').length===4")          # titolo della classe saltato
        s.clic("#e_mancano button")                        # + Cognome e Nome: mette il campo sul foglio
        s.aspetta("campi.length===1&&!$('dlgElenco').open")
        s.js("salvaStato();Object.assign(campi[0],{font:'times',dim:28,colore:'#1a3a8a'});aggiorna()")
        self.assertEqual(s.js("[$('crea').innerText.trim(),$('btnElenco').querySelector('.conto').textContent]"), ["Crea 3 PDF", "3"])
        s.clic("#creaAltro")                               # la freccetta: solo il modulo vuoto
        s.aspetta("$('menuCrea').matches(':popover-open')")
        s.clic("#e_vuoto")
        self.assertEqual(finti.testo(s.scaricato("attestato_compilabile.pdf")).count("Rossi"), 0)
        s.js("window.tolti=campi;campi=[];aggiorna()")       # senza campi legati torna il pulsante normale
        self.assertEqual(s.js("[$('crea').innerText.trim(),$('creaAltro').hidden]"), ["Crea PDF", True])
        s.js("campi=tolti;aggiorna()")
        s.clic("#crea")
        s.aspetta("$('dlgElenco').open")
        self.assertEqual(s.js("$('e_crea').textContent"), "Crea 3 PDF")                     # la riga filtrata in Excel resta fuori
        self.assertIn("es. Maria Rossi", s.js("$('e_campi').innerText"))
        s.clic("#e_prova")
        s.aspetta("$('pdfProva').open")
        s.js("$('pdfProva').close()")
        s.clic("#e_crea")                                  # di partenza: PDF sciolti in una cartella nuova
        s.aspetta("$('e_apri')")
        cartella = Path(self.p.uscita.name) / "attestato compilati"
        self.assertEqual(sorted(x.name for x in cartella.iterdir()), sorted(["attestato Rossi Maria.pdf", "attestato Șerban Łukasz.pdf", "attestato D’Amico Zoë.pdf"]))
        self.assertIn("Łukasz Șerban", finti.testo((cartella / "attestato Șerban Łukasz.pdf").read_bytes()))
        s.clic("#e_crea")                                  # la seconda volta non sovrascrive
        s.aspetta("$('e_apri')?.title.endsWith('(2)')")
        s.js("document.querySelector('[name=e_uscita][value=zip]').click()")
        s.clic("#e_crea")
        with zipfile.ZipFile(io.BytesIO(s.scaricato("attestato_compilati.zip"))) as z:
            self.assertEqual(z.namelist(), ["attestato Rossi Maria.pdf", "attestato Șerban Łukasz.pdf", "attestato D’Amico Zoë.pdf"])
            self.assertIn("Łukasz Șerban", finti.testo(z.read(z.namelist()[1])))


if __name__ == "__main__":
    unittest.main()
