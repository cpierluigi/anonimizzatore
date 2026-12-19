# Avvisi legali

## Licenza di questo programma

Copyright (C) 2026 cpierluigi

Questo programma è software libero: puoi ridistribuirlo e/o modificarlo secondo i termini della
**GNU Affero General Public License versione 3** (AGPL-3.0), come pubblicata dalla Free Software Foundation.
Il testo completo è nel file [`LICENSE`](LICENSE).

In breve (il testo che vale è quello della licenza):
- puoi usarlo, copiarlo, modificarlo e darlo ad altri, anche a scuola o al lavoro;
- se lo dai ad altri (o lo fai usare via rete) modificato, devi rendere disponibile il codice sorgente
  delle tue modifiche con la stessa licenza e lasciare questi avvisi.

La licenza AGPL è obbligatoria perché il programma usa **PyMuPDF / MuPDF**, distribuite da Artifex
con licenza AGPL-3.0 (oppure con licenza commerciale di Artifex).

## Nessuna garanzia

Questo programma è distribuito nella speranza che sia utile, ma **SENZA ALCUNA GARANZIA**, nemmeno
quella implicita di COMMERCIABILITÀ o di IDONEITÀ A UNO SCOPO PARTICOLARE (sezioni 15 e 16 della licenza).
L'autore non risponde di danni, perdite di dati o violazioni derivanti dall'uso del programma.

## Dati personali (GDPR)

- Il programma lavora **solo sul tuo computer**: i documenti non vengono inviati a nessun server.
  Internet serve solo per installare/aggiornare il programma, scaricare il modello e le lingue OCR,
  o quando premi «Controlla adesso» nella pagina Aggiornamenti.
- **L'anonimizzazione automatica non è mai perfetta.** Il programma *aiuta* a trovare i dati personali,
  ma può non trovarne alcuni o trovarne di sbagliati. **Controlla sempre il risultato prima di
  condividere un documento.** La responsabilità del trattamento dei dati resta di chi usa il programma
  (titolare o incaricato del trattamento secondo il Regolamento UE 2016/679).
- I dati sostituiti con pseudonimi («Persona A») possono restare dati personali se una persona è
  comunque riconoscibile dal contesto.
- Le liste personali («copri sempre» / «non coprire mai») restano nel file `liste_personali.json` sul tuo
  computer e non fanno parte di questa repository.

## Componenti di terze parti

| Componente | Autore | Licenza | Come è incluso |
|---|---|---|---|
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) / MuPDF | Artifex Software | AGPL-3.0 (o commerciale) | installato con `pip` da INSTALLA.bat |
| [OpenAI Privacy Filter](https://github.com/openai/privacy-filter) (codice `opf`) | OpenAI | Apache 2.0 | copia **non modificata** nella cartella `privacy-filter/` (licenza in `privacy-filter/LICENSE`) |
| Modello OpenAI Privacy Filter | OpenAI | Apache 2.0 (come indicato dal produttore) | scaricato da Hugging Face (`openai/privacy-filter`) all'installazione, **non** incluso qui |
| [Tesseract tessdata_best](https://github.com/tesseract-ocr/tessdata_best) (`ita`, `eng`) | Google / Tesseract OCR | Apache 2.0 | file `tessdata/*.traineddata`; altre lingue si scaricano dalla pagina |
| [PyTorch](https://pytorch.org) | Linux Foundation e contributori | BSD 3-Clause | installato con `pip` |
| [python-docx](https://github.com/python-openxml/python-docx) | Steve Canny e contributori | MIT | installato con `pip` |
| [Pillow](https://python-pillow.org) | Jeffrey A. Clark e contributori | MIT-CMU (HPND) | installato con `pip` |
| [huggingface_hub](https://github.com/huggingface/huggingface_hub) | Hugging Face | Apache 2.0 | installato con `pip` |

Le licenze Apache 2.0 sono disponibili su <https://www.apache.org/licenses/LICENSE-2.0>.

## Marchi

Microsoft Word è un marchio di Microsoft
Corporation; OpenAI è un marchio di OpenAI. Sono citati solo per descrivere o confrontare le funzioni.
Questo progetto non è affiliato, approvato o sponsorizzato da nessuna di queste aziende.
