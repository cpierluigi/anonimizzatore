# Anonimizzatore

Programma per Windows, in italiano, che lavora **tutto sul tuo computer** (nessun documento va su internet):

- 🕵️ **Anonimizza** PDF (anche scansionati), Word e testi: trova nomi, indirizzi, email, telefoni, codici fiscali,
  IBAN… con un modello di intelligenza artificiale open source ([OpenAI Privacy Filter](https://github.com/openai/privacy-filter))
  e un filtro a regole; tu controlli l'elenco e scegli pseudonimi, segnaposto o riquadri neri.
- 🗜️ **Comprimi** PDF (immagini in JPEG 2000).
- 📑 **Pagine**: unisci, dividi, riordina, ruota, togli pagine di PDF e foto.
- 🧹 **Dati nascosti**: togli autore, commenti, revisioni, allegati e script da PDF e Word.
- 🖼️ **Immagini**: foto raddrizzate in PDF, PDF in immagini.
- 🔓 **Sblocca**: salva una copia del PDF senza password e senza blocchi su stampa, copia e modifica. Se il PDF chiede una password per aprirsi, devi conoscerla: il programma non la cerca.
- ✏️ **Modifica**: riscrive i paragrafi di un PDF andando a capo da solo e facendo scendere quello che c'è sotto, trova e sostituisce le parole, sposta, allinea o elimina qualsiasi oggetto (linee, disegni, immagini, sfondi) con un clic o un riquadro, cerca nel documento, legge le scansioni e mette in risalto il testo, da copiare e cercare, aggiungi testo, logo, firma, disegni a penna, filigrana e numeri di pagina; riordina, aggiungi, gira, estrai e ritaglia le pagine; metti, cambia o togli i link, aggiungi frecce, note e una password; esporta in Word, Excel o testo.
- 📝 **Moduli**: trasforma un PDF in un modulo compilabile, con formati, calcoli automatici e firme.
- 🎓 **Da elenco**: un Excel o un CSV e un PDF, e ottieni un documento compilato per ogni riga (attestati, autorizzazioni).
- 💾 **Salvataggio automatico** in Modifica e Moduli: il lavoro non salvato si riprende, da una copia cifrata che resta sul PC.
- 🔄 **Aggiornamenti** del programma, delle librerie e del modello, con un pulsante.

## Installazione veloce (consigliata)

**Con un doppio clic:** scarica [`SCARICA_E_INSTALLA.bat`](https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/SCARICA_E_INSTALLA.bat)
(tasto destro → «Salva link con nome») e aprilo. Per toglierlo, nella cartella del programma c'è **`DISINSTALLA.bat`**.

**Oppure con un comando:** apri **PowerShell** (tasto Start, scrivi «PowerShell», Invio), incolla questo comando e premi Invio:

```powershell
irm https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/installa.ps1 | iex
```

Il programma va nella cartella `Anonimizzatore` del tuo utente, compare l'icona **Anonimizzatore** (lo scudo) sul Desktop e nel menu Start
e parte da solo. La prima volta installa Python (se manca), le librerie e il modello: serve internet, 5-15 minuti.

**Per aggiornare** clicca il logo in alto, apri *Aggiornamenti* e premi «Aggiorna tutto». Se hai una versione vecchia, senza quel pulsante, rilancia lo stesso comando: i file del programma vengono sostituiti (quelli vecchi restano in
una cartella `_vecchio_<data>`), mentre le tue liste personali, il modello e le lingue OCR restano.

**Per disinstallare** (toglie il programma, le tue liste, l'ambiente Python, il modello e le icone sul Desktop e nel menu Start;
chiede conferma prima di cancellare):

```powershell
irm https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/disinstalla.ps1 | iex
```

Python resta installato: se non ti serve più, toglilo da Impostazioni → App. I documenti creati con il programma
(nella cartella Download) non vengono toccati.

## Installazione a mano

1. Serve Windows 10/11 (se manca Python, `INSTALLA.bat` prova a installarlo da solo).
2. Scarica questa repository (pulsante verde **Code → Download ZIP**) ed estraila in una cartella.
3. Doppio clic su **`AVVIA.bat`**: la prima volta parte da solo `INSTALLA.bat`, che installa le librerie e scarica
   il modello (circa 3 GB, serve internet una volta sola).
4. Si apre il browser su `http://127.0.0.1:8771`. Da qui in poi basta l'icona **Anonimizzatore** (lo scudo) sul Desktop o nel menu Start.

Le istruzioni complete sono in [`LEGGIMI.txt`](LEGGIMI.txt).

## ⚠️ Importante

L'anonimizzazione automatica **non è mai perfetta**: controlla sempre il risultato prima di condividere un documento.
Il programma è fornito **senza alcuna garanzia**. Leggi [`AVVISI_LEGALI.md`](AVVISI_LEGALI.md).

## Licenza

[GNU Affero General Public License v3.0](LICENSE) — vedi [`AVVISI_LEGALI.md`](AVVISI_LEGALI.md) per i componenti di terze parti.

## Per chi modifica il programma

`test\PROVA_TUTTO.bat` prova in circa un minuto il motore, il server e le pagine (con Chrome o Edge) usando documenti inventati.
Non prova il modello di intelligenza artificiale e l'OCR. Il numero di versione è in `versione.py`.
