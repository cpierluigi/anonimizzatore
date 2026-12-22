"""Scrive INSTALLA.bat, AVVIA.bat e LEGGIMI.txt della versione personale (CRLF)."""
from pathlib import Path
QUI = Path(__file__).resolve().parent

COMUNE = r'''@echo off
chcp 65001 >nul
rem pushd funziona anche se la cartella e' sul NAS (\\NAS\cartella)
pushd "%~dp0"
rem dal NAS Windows stampa un avviso sui "percorsi UNC": e' innocuo, pushd lo risolve. Pulisco lo schermo.
cls
rem L'ambiente Python sta su QUESTO PC (piu' veloce, anche se il programma e' sul NAS)
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
set "PY=%ANON_VENV%\Scripts\python.exe"
'''

INSTALLA = COMUNE + r'''echo.
echo  === Installazione Anonimizzatore personale ===
echo  Serve Python 3.10 o piu' recente e internet, solo questa volta (5-15 minuti).
echo  L'ambiente va in: %ANON_VENV%
echo.
set "PYBASE="
python --version >nul 2>nul && set "PYBASE=python"
if not defined PYBASE if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYBASE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PYBASE (
  echo  Python non trovato: provo a installarlo...
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PYBASE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PYBASE (echo  Installa Python da python.org spuntando "Add python.exe to PATH" e riprova. & pause & popd & exit /b 1)
if not exist "%PY%" "%PYBASE%" -m venv "%ANON_VENV%" || goto errore
rem Se l'ambiente esiste ma e' senza pip (installazione interrotta), lo ripara o lo rifa'
"%PY%" -m pip --version >nul 2>nul && goto pip_ok
echo  Ambiente senza pip: lo riparo...
"%PY%" -m ensurepip --upgrade >nul 2>nul
"%PY%" -m pip --version >nul 2>nul && goto pip_ok
echo  Riparazione non riuscita: ricreo l'ambiente da zero...
rmdir /s /q "%ANON_VENV%"
"%PYBASE%" -m venv "%ANON_VENV%" || goto errore
"%PY%" -m pip --version >nul 2>nul || goto errore
:pip_ok
"%PY%" -m pip install --upgrade pip --quiet
echo  [1/3] PyTorch (il motore dell'IA)...
"%PY%" -m pip install torch --index-url https://download.pytorch.org/whl/cpu || goto errore
echo  [2/3] OpenAI Privacy Filter...
"%PY%" -m pip install .\privacy-filter || goto errore
echo  [3/3] Lettori di PDF e Word...
"%PY%" -m pip install pymupdf==2.3 python-docx pillow || goto errore
"%PY%" -m pip install rapidocr==3.10.1 onnxruntime opencv-python-headless --quiet || echo  Il lettore nuovo delle scansioni non si e' installato: uso quello di riserva.
if not exist "modello\config.json" (
  echo  Scarico il modello ^(2,7 GB^)...
  "%PY%" scarica_modello.py || goto errore
)
echo.
echo  Tutto pronto. Da ora usa AVVIA.bat (funziona anche senza internet).
pause
popd
exit /b 0
:errore
echo.
echo  Qualcosa e' andato storto: controlla internet e riprova.
pause
popd
exit /b 1
'''

AVVIA = COMUNE + r'''title Anonimizzatore personale: avvio...
if not exist "%PY%" (
  echo  Su questo PC manca l'installazione: parte INSTALLA.bat ^(una volta sola^).
  call "%~dp0INSTALLA.bat" || (popd & exit /b 1)
)
rem PyMuPDF: la versione provata (se manca o e' un'altra, la sistemo; se non c'e' internet si continua con quella che c'e')
"%PY%" -c "import pymupdf, docx; assert pymupdf.VersionBind == '2.3'" >nul 2>nul || (
  echo  Aggiorno la libreria dei PDF alla versione provata ^(una volta sola^)...
  "%PY%" -m pip install pymupdf==2.3 python-docx --quiet
)
rem Pillow serve alla compressione in JPEG 2000 (se manca si comprime lo stesso, ma meno): la aggiungo una volta sola
"%PY%" -c "import PIL" >nul 2>nul || (
  echo  Aggiungo la libreria per comprimere meglio le immagini ^(una volta sola^)...
  "%PY%" -m pip install pillow --quiet
)
rem Lettore delle scansioni (PP-OCRv6): se manca si usa Tesseract, meno preciso. Senza internet si riprova la volta dopo
"%PY%" -c "import importlib.metadata as m, importlib.util as u; assert m.version('rapidocr') == '3.10.1' and u.find_spec('onnxruntime') and u.find_spec('cv2')" >nul 2>nul || (
  echo  Installo il lettore nuovo delle scansioni ^(circa 80 MB, una volta sola^)...
  "%PY%" -m pip install rapidocr==3.10.1 onnxruntime opencv-python-headless --quiet
)
rem Se il programma e' sul NAS, il modello letto dalla rete e' lento (oltre 2 minuti):
rem lo copio su questo PC (solo la prima volta o se e' cambiato) e lo uso da qui.
set "CARTELLA=%~dp0"
if "%CARTELLA:~0,2%"=="\\" if exist "modello\config.json" (
  echo  Controllo la copia locale del modello ^(la prima volta la crea: circa 2,8 GB^)...
  robocopy "modello" "%LOCALAPPDATA%\Anonimizzatore_personale\modello" /E /NFL /NDL /NJH /NJS /NP >nul
  if exist "%LOCALAPPDATA%\Anonimizzatore_personale\modello\config.json" set "ANONIMIZZATORE_MODELLO=%LOCALAPPDATA%\Anonimizzatore_personale\modello"
)
'''

# AVVIA: senza finestra (pythonw). Il percorso completo (anche \\NAS\...) perche' popd toglie l'unita' temporanea.
AVVIA_SENZA = AVVIA + r'''set "PYW=%ANON_VENV%\Scripts\pythonw.exe"
if not exist "%PYW%" set "PYW=%PY%"
start "" /D "%CARTELLA%" "%PYW%" "%CARTELLA%app.py"
popd
exit /b 0
'''

# Per i problemi: stessa cosa ma con la finestra nera, che mostra i messaggi e gli errori
AVVIA_CON_FINESTRA = AVVIA + r'''echo  Versione con finestra (per vedere gli errori). Per chiudere: chiudi questa finestra.
rem una riga sola: cosi' questo file si puo' sostituire durante un aggiornamento
"%PY%" "%CARTELLA%app.py" & pause & popd & exit /b
'''
AVVIA = AVVIA_SENZA

AGGIORNA = COMUNE + r'''title Aggiornamenti Anonimizzatore personale
if not exist "%PY%" (echo  Su questo PC manca l'installazione: lancia prima AVVIA.bat. & pause & popd & exit /b 1)
rem una riga sola: cosi' questo file si puo' sostituire mentre lavora
"%PY%" -B aggiorna.py & pause & popd & exit /b
'''

CREA_ZIP = r'''@echo off
chcp 65001 >nul
pushd "%~dp0"
echo.
echo  Crea uno zip con il minimo indispensabile per spostare il programma.
echo.
echo   1 = SENZA modello: circa 20 MB. Sul nuovo PC il modello si riscarica (serve internet).
echo   2 = CON modello: circa 2,7 GB. Funziona anche su un PC senza internet.
echo.
choice /c 12 /n /m "  Scegli 1 o 2: "
set "PYZ=python"
if exist "%LOCALAPPDATA%\Anonimizzatore_personale\venv\Scripts\python.exe" set "PYZ=%LOCALAPPDATA%\Anonimizzatore_personale\venv\Scripts\python.exe"
if errorlevel 2 ("%PYZ%" crea_zip.py con_modello) else ("%PYZ%" crea_zip.py)
pause
popd
'''

PROVA_TUTTO = r'''@echo off
chcp 65001 >nul
pushd "%~dp0.."
cls
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
title Prova tutto l'Anonimizzatore
echo.
echo  Provo tutto il programma con documenti inventati: circa un minuto.
echo.
"%ANON_VENV%\Scripts\python.exe" -B test\prova_tutto.py
echo.
if not "%1"=="senza_pausa" pause
popd
'''

LEGGIMI = """ANONIMIZZATORE PERSONALE (copia del prof, fuori dal corso)

Doppio clic su AVVIA.bat. Si apre il browser su http://127.0.0.1:8771
(la prima volta su un PC nuovo parte da solo INSTALLA.bat: serve internet una volta).
Al primo avvio compare l'icona «Anonimizzatore» (lo scudo) sul Desktop e nel menu Start: da li' in poi
basta quella, senza entrare in questa cartella. Se la cancelli non torna da sola: la rimetti dal logo, in «Informazioni».
Il programma lavora senza finestre aperte. Per spegnerlo: pulsante «⏻ Chiudi il programma»
in alto a destra in ogni pagina. Il logo in alto a sinistra apre il menu con informazioni, novita',
guida e aggiornamenti. Se lo riapri mentre e' acceso, si apre solo il browser.
Se qualcosa non va: AVVIA_CON_FINESTRA.bat mostra i messaggi e gli errori
(che finiscono comunque anche in %LOCALAPPDATA%\\Anonimizzatore_personale\\registro.txt).

STRUMENTI, tutto su questo PC, nessun file va su internet:

1) 🕵️ ANONIMIZZA (pagina principale)
   - trascina un PDF (anche scansionato), un Word .docx o un .txt, oppure incolla un testo;
   - controlla l'elenco dei dati trovati: togli la spunta agli errori, aggiungi cio' che manca;
     con ⭐ e 🚫 li metti nelle liste «copri sempre» / «non coprire mai» (file liste_personali.json);
   - scegli pseudonimi («Persona A»...) o segnaposto ([PERSONA]);
     per i PDF: testo sostituito oppure riquadro nero;
   - Anteprima, poi «Crea e scarica»: il file va nella cartella Download.
   I dati vengono TOLTI davvero dal file (anche dai pixel delle scansioni).
   Rileggi sempre il file prima di condividerlo.

2) 🗜️ COMPRIMI PDF (http://127.0.0.1:8771/comprimi)
   - Senza perdita / Qualita' alta (consigliata) / Equilibrata / Massima;
   - riduce soprattutto le immagini; il testo resta testo, nitido e copiabile;
   - se il PDF e' gia' compresso al massimo, ti restituisce l'originale.

   Nell'anteprima dei PDF: «✏️ Copri una zona a mano» per firme, timbri e foto
   (trascini un rettangolo; quante zone vuoi; ognuna con la sua ✕).

3) 📑 PAGINE (http://127.0.0.1:8771/pagine)
   - trascina piu' PDF e foto: compaiono le miniature di tutte le pagine;
   - trascina le miniature per cambiare l'ordine, ↻ per girarle, ✕ per toglierle,
     «Tieni solo le pagine» (es. 3-5) per estrarne alcune, «Annulla» se sbagli;
   - «Salva tutto in un unico PDF» oppure «Dividi: un PDF per ogni pagina» (zip).

4) 🧹 DATI NASCOSTI (http://127.0.0.1:8771/pulisci)
   - per PDF e Word (.docx): mostra autore, programma, commenti, revisioni non accettate
     (anche il testo cancellato che resta dentro!), allegati, script;
   - «Togli tutto» scarica una copia pulita (nome_pulito.pdf/.docx) e la ricontrolla.
     Le revisioni vengono accettate. L'originale non si tocca.

5) 🖼️ IMMAGINI (http://127.0.0.1:8771/immagini)
   - FOTO -> PDF: trova da solo i 4 angoli del foglio e lo raddrizza; se sbaglia, sposti
     i pallini. «Effetto scanner»: sfondo bianco e scritta nera, anche con le ombre;
   - PDF -> IMMAGINI: ogni pagina diventa un JPG o PNG (zip se sono piu' pagine).
   Le foto .HEIC dell'iPhone vanno prima salvate come JPG.

6) 🔄 AGGIORNAMENTI (clic sul logo in alto, poi «Aggiornamenti»)
   - «Controlla adesso» cerca versioni nuove del programma e dei componenti
     (internet solo in quel momento, nessun documento esce dal PC);
   - «Aggiorna tutto» le installa: il programma si chiude, salva una copia dei file che
     cambiano (_vecchio_<data>), si riapre e controlla di funzionare. Se qualcosa va storto
     rimette la versione di prima. Liste, lingue e modello restano;
   - AGGIORNA.bat fa la stessa cosa dalla finestra nera;
   - PyMuPDF e' tenuta alla 2.3, l'ultima provata a fondo. Le 2.x hanno un difetto che fa
     scivolare il testo dopo le cancellazioni: il programma lo corregge da solo (spezza_testo.py).
     Le versioni nuove vanno provate prima di usarle.

7) 📝 MODULI (http://127.0.0.1:8771/moduli)
   - trascina un PDF: il programma trova da solo righe, puntini, caselle e celle delle tabelle
     e ci mette i campi da compilare (puoi spostarli, allargarli, toglierli, aggiungerne);
   - per ogni campo scegli carattere (Helvetica, Times, Courier), grassetto/corsivo, dimensione,
     colore e allineamento;
   - ¶ PARAGRAFO: piu' righe con l'INTERLINEA che vuoi (singola, 1,5, doppia o in punti);
     chi compila scrive e il testo va a capo da solo sulla riga sotto (nei lettori PDF con
     gli script; nel browser le righe si compilano una per una);
   - FORMATI: numero, euro, percentuale, CAP, telefono, data. CALCOLI: somma, media, prodotto,
     differenza, minimo e massimo dei campi che scegli; il risultato si aggiorna da solo;
   - AIUTO (la scritta che compare passando sul campo), SOLA LETTURA, e «Ripeti su altre pagine»:
     si scrive una volta e il campo si riempie dappertutto;
   - ✍ FIRMA: la disegni a mano o carichi una o piu' immagini, lo sfondo della foto si toglie da solo, sposti e
     ridimensioni. Oppure un campo vuoto: chi compila clicca e mette la sua immagine (serve un
     lettore PDF completo, nel browser puo' non funzionare) o la firma digitale;
   - «Crea il modulo PDF» scarica nome_compilabile.pdf. L'originale non si tocca.

   UN PDF PER OGNI ALUNNO (attestati, autorizzazioni...)
   1. apri l'attestato in Moduli e premi «Da elenco»;
   2. scegli l'Excel (.xlsx) o il CSV con i nomi;
   3. con «Metti sul foglio» aggiungi i campi che mancano: si chiude la finestra, trascini il campo
      al suo posto e scegli carattere, dimensione e colore a destra;
   4. riapri «Da elenco», controlla con «Anteprima» o «Vedi», togli la spunta a chi non serve;
   5. «Crea»: un PDF per ogni nome in una cartella nuova (in Download, sul Desktop o in Documenti),
      oppure gli stessi PDF in uno ZIP, oppure un solo PDF con tutti, da stampare.
   Meglio l'Excel del CSV: il CSV di Excel perde le lettere straniere (come s, l, d con i segni).

8) ✏️ MODIFICA (http://127.0.0.1:8771/modifica)
   - PARAGRAFI: clicca e scrivi, il testo va a capo da solo. Seleziona alcune parole per cambiare solo
     quelle (grassetto, colore, misura). Il pallino in basso a destra cambia la larghezza. Per correggere
     una riga sola: tasto destro, «Modifica solo questa riga»;
   - clicca una riga del PDF per riscriverla, trascinala per spostarla; le immagini del PDF si
     spostano, si ridimensionano e si tolgono. Quello che togli sparisce davvero dal file;
   - CARATTERI E COLORI ORIGINALI: a destra vedi quelli del PDF. Se un carattere manca su questo PC
     te lo dice col suo nome; «Cerca» lo cerca su Internet. Dopo averlo installato riapri il PDF;
   - aggiungi testo, LOGO o immagini (sfondo trasparente se vuoi), FILIGRANA (testo o immagine),
     numeri di pagina, evidenziature, riquadri; anche su tutte le pagine insieme;
   - PENNA: disegni a mano libera; a destra scegli colore e spessore. Esc per smettere;
   - ✍ FIRMA: la disegni col mouse, col dito o con la penna, oppure carichi la foto della tua firma
     (lo sfondo si toglie da solo). Poi clicchi sul foglio
     dove la vuoi e la ridimensioni. E' un'immagine, non una firma digitale con certificato;
   - PAGINE: «Pagine» mostra le miniature. Trascinale per cambiare l'ordine (Ctrl o Maiusc per
     sceglierne piu' di una), Canc le elimina, Ctrl + Z le rimette;
   - ESTRAI: salva solo le pagine che vuoi («2, 4-6») in un PDF, o uno per pagina in uno zip;
   - RITAGLIA: trascina i bordi o scrivi i millimetri, per una pagina o per tutte. Quello che resta
     fuori viene tolto davvero dal file, non solo nascosto;
   - ESPORTA in WORD (testo, immagini e tabelle da riscrivere) o in EXCEL (tabelle in celle, numeri
     veri) o come TESTO semplice (.txt). Le scansioni si leggono con l'OCR: ricontrolla il testo. Nelle scansioni colori e
     immagini non passano; nei PDF complicati l'impaginazione puo' chiedere un ritocco;
   - SELEZIONA qualsiasi cosa: clicca una linea, un disegno o un'immagine, oppure trascina un riquadro
     da un punto vuoto. Verso destra prende quello che sta tutto dentro, verso sinistra anche quello
     che tocca. Maiusc aggiunge o toglie, Ctrl + A sceglie tutto, Canc elimina, Ctrl + C copia
     il testo. Trascina quello che hai scelto, o usa le frecce, per spostarlo. Con il pulsante
     «Seleziona» prendi anche gli sfondi e le scansioni a tutta pagina;
   - CERCA (Ctrl + F): trova una parola in tutto il documento, senza badare a maiuscole e accenti.
     Con «Sostituisci» (Ctrl + H) la cambi, una alla volta o tutte insieme;
   - LEGGI IL TESTO: nelle scansioni riconosce le parole e te le mostra in risalto. Trascina sopra
     per sceglierle: poi le copi, le cerchi nel PDF o su Google (escono dal PC solo le parole scelte).
     Il foglio resta uguale. Ci vogliono circa 5 secondi a pagina;
   - ALTRO: qui trovi penna, forme, link, ritaglio, estrai, numeri di pagina, filigrana e password;
   - TASTO DESTRO sul foglio, su un oggetto o su una miniatura: i comandi adatti a quel punto
     (c'e' anche in «Moduli» e in «Pagine»);
   - PAGINE: con i pulsanti sopra le miniature, o col tasto destro, aggiungi una pagina bianca o le pagine
     di un altro PDF e giri le pagine. Quelle girate tengono dentro le modifiche già fatte;
   - In «Altro»: riquadri, ellissi, linee e frecce (Maiusc le tiene dritte). «Evidenzia»: sottolinea, barra e note;
   - «Link»: trascina sopra una scritta e scegli il sito, l'email o la pagina che si apre. Quelli che ci
     sono gia' si cambiano o si tolgono col tasto destro;
   - In «Altro» ci sono anche «Password» e «Titolo e autore». Una password dimenticata non si recupera;
   - se un paragrafo si allunga, quello che c'e' sotto scende da solo (a destra c'e' la spunta per
     spegnerlo). Non passa alla pagina dopo: se non ci sta piu', il programma te lo dice;
   - LIMITI: nelle tabelle le righe non si allargano da sole. Nelle scansioni il testo e' una foto:
     usa «Cancella» e poi «Testo».
   - «Salva PDF» scarica nome_modificato.pdf. L'originale non si tocca.

9) 🔓 SBLOCCA (http://127.0.0.1:8771/sblocca)
   - trascina uno o piu' PDF: ottieni una copia senza password, nome_senza_password.pdf;
   - se il PDF si apre da solo ma non lascia stampare, copiare o modificare, i blocchi si tolgono
     subito, senza chiederti niente;
   - se serve una password per aprirlo DEVI CONOSCERLA: il programma non la cerca. Non viene salvata;
   - una firma digitale nella copia non e' piu' valida: conserva l'originale;
   - usalo solo con documenti tuoi o che hai il diritto di modificare.
   I PDF con password si aprono anche negli altri strumenti: la password ti viene chiesta li'.

CONTINUARE CON LO STESSO PDF IN UN ALTRO STRUMENTO
   Con un PDF aperto clicca un'altra voce del menu (per esempio da Modifica a Moduli) e scegli
   «Continua con il PDF»: si apre una nuova scheda con una copia gia' aggiornata. Le due schede
   sono indipendenti: scarica la versione definitiva prima di chiudere il programma.

SALVATAGGIO AUTOMATICO (in Modifica e Moduli)
   Finche' ci sono modifiche non salvate, il programma ne tiene una copia su questo PC, aggiornata
   ogni pochi secondi. Se si chiude la scheda, il programma o il PC, riapri lo strumento e premi
   «Riprendi». La copia e' cifrata (la legge solo il tuo utente di Windows), comprende il PDF e le
   immagini messe, firme comprese, e sparisce quando salvi il PDF, quando la elimini o dopo 7 giorni.
   Per non tenerla togli la spunta «Salvataggio automatico» nella pagina iniziale dello strumento.
   Se il programma viene riavviato con la scheda aperta, la scheda continua da dove eri.

NUMERO DI VERSIONE
   E' accanto al titolo di ogni pagina (per esempio v1.0). «Aggiornamenti» lo confronta con quello
   pubblicato.

CALCOLI NEI MODULI
   I totali partono vuoti e li calcola il lettore PDF, se ha JavaScript attivo. Per un documento
   definitivo spunta «Fissa importi e risultati nel PDF»: i valori restano scritti e bloccati.

SPOSTARE IL PROGRAMMA: CREA_ZIP.bat
   Crea sul Desktop uno zip con il minimo indispensabile:
   1 = senza modello (circa 20 MB, sul nuovo PC il modello si riscarica);
   2 = con modello (circa 2,7 GB, funziona anche senza internet).
   Sul nuovo PC: estrai lo zip e fai doppio clic su AVVIA.bat.
   Lo zip e' PULITO (come la copia pubblica, con licenza e note legali): si puo' dare
   a chiunque. Le tue liste «copri sempre / non coprire mai» NON ci sono: restano qui.

SUL NAS
   Puoi tenere questa cartella sul NAS e avviare AVVIA.bat da qualsiasi PC di casa/scuola:
   l'ambiente Python si crea su ogni PC (in %LOCALAPPDATA%\\Anonimizzatore_personale),
   il programma e il modello restano sul NAS. All'avvio il modello (2,7 GB) viene letto
   dal NAS: con la rete via cavo ci mette circa mezzo minuto in piu'.
   Il programma gira sul PC che lo avvia (non sul NAS) e risponde solo a quel PC.

CARTELLE
   modello\\        il modello di OpenAI Privacy Filter (2,7 GB)
   privacy-filter\\ il codice open source del filtro
   tessdata\\       lettore di riserva delle scansioni: italiano e inglese
"""

for nome, testo in (("INSTALLA.bat", INSTALLA), ("AVVIA.bat", AVVIA), ("AVVIA_CON_FINESTRA.bat", AVVIA_CON_FINESTRA), ("AGGIORNA.bat", AGGIORNA),
                    ("CREA_ZIP.bat", CREA_ZIP), ("test/PROVA_TUTTO.bat", PROVA_TUTTO), ("LEGGIMI.txt", LEGGIMI)):
    with open(QUI / nome, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(testo)
print("ok")
