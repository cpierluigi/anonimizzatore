"""Crea uno zip PULITO del programma, uguale alla copia pubblica: si puo' dare a chiunque.
Mette la licenza e le note legali (cartella «pubblico»). Non mette nulla di personale: niente
liste_personali.json, note interne, registri, lingue OCR scaricate in piu'; e nemmeno l'ambiente
Python (si ricrea con INSTALLA.bat), le cache, le cartelle «_vecchio».
Uso: python crea_zip.py [con_modello]"""
import datetime
import os
import sys
import zipfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
con_modello = len(sys.argv) > 1 and sys.argv[1] == "con_modello"
desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
cartella = desktop if desktop.exists() else QUI.parent
nome = f"Anonimizzatore_{datetime.datetime.now():%Y-%m-%d_%H%M%S}{'_con_modello' if con_modello else ''}.zip"
destinazione = cartella / nome
n = 2
while destinazione.exists():                      # mai sopra uno zip che c'e' gia'
    destinazione = cartella / nome.replace(".zip", f"_{n}.zip"); n += 1

ESCLUDI_CARTELLE = {"__pycache__", ".venv", ".git", "modello_scaricamento", "privacy-filter_scaricamento", "build"}
FILE_PRINCIPALI = ["app.py", "documenti.py", "comprimi.py", "aggiornamenti.py", "aggiorna.py", "crea_zip.py",
                   "regole_privacy.py", "scarica_modello.py", "anonimizza.html", "comprimi.html", "aggiornamenti.html",
                   "unisci.py", "pulisci.py", "immagini.py", "spezza_testo.py", "lingue_ocr.py", "salva_pdf.py", "moduli.py", "moduli.html", "unisci.html", "pulisci.html", "immagini.html",
                   "AVVIA.bat", "AVVIA_CON_FINESTRA.bat", "INSTALLA.bat", "AGGIORNA.bat", "CREA_ZIP.bat", "LEGGIMI.txt", "crea_bat.py"]
LEGALI = ["LICENSE", "AVVISI_LEGALI.md", "README.md",          # dalla cartella «pubblico»
          "installa.ps1", "disinstalla.ps1", "SCARICA_E_INSTALLA.bat", "DISINSTALLA.bat"]
TESSDATA = ["ita.traineddata", "eng.traineddata"]               # le altre lingue si scaricano dalla pagina
CARTELLE = ["privacy-filter"] + (["modello"] if con_modello else [])

totale = 0
with zipfile.ZipFile(destinazione, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    radice = "Anonimizzatore"
    for f in LEGALI:
        p = QUI / "pubblico" / f
        if not p.exists():
            p = QUI / f                     # copia pubblica o zip: i file legali stanno in cima
        if not p.exists():
            raise SystemExit(f"Manca pubblico/{f}: lo zip pulito deve avere licenza, note legali e installazione.")
        z.write(p, f"{radice}/{f}"); totale += p.stat().st_size
    for f in TESSDATA:
        p = QUI / "tessdata" / f
        if p.exists():
            z.write(p, f"{radice}/tessdata/{f}"); totale += p.stat().st_size
    mancano = [f for f in FILE_PRINCIPALI if not (QUI / f).exists()]
    if mancano:
        raise SystemExit("Mancano file del programma: " + ", ".join(mancano) + ". Lo zip non sarebbe completo.")
    for f in FILE_PRINCIPALI:
        p = QUI / f
        z.write(p, f"{radice}/{f}"); totale += p.stat().st_size
    for c in CARTELLE:
        for dirpath, dirnames, filenames in os.walk(QUI / c):
            dirnames[:] = [d for d in dirnames if d not in ESCLUDI_CARTELLE and "_vecchio" not in d
                           and not d.endswith(".egg-info")]
            for f in filenames:
                p = Path(dirpath) / f
                arc = f"{radice}/{p.relative_to(QUI).as_posix()}"
                # il modello e' gia' compresso: lo metto cosi' com'e' (molto piu' veloce)
                metodo = zipfile.ZIP_STORED if p.suffix == ".safetensors" else zipfile.ZIP_DEFLATED
                print("  aggiungo", arc, flush=True) if p.stat().st_size > 50e6 else None
                z.write(p, arc, compress_type=metodo); totale += p.stat().st_size
print(f"\n  Creato: {destinazione}")
print(f"  Dimensione: {destinazione.stat().st_size / 1e6:.1f} MB (file originali {totale / 1e6:.1f} MB)")
print("  Sul nuovo PC: estrai lo zip e fai doppio clic su AVVIA.bat"
      + ("" if con_modello else " (la prima volta riscarica il modello, serve internet)."))
