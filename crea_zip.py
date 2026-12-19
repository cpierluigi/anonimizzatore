"""Crea uno zip con il minimo indispensabile per spostare l'Anonimizzatore personale.
Non mette: l'ambiente Python (si ricrea con INSTALLA.bat), le cache, le cartelle «_vecchio».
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
nome = f"Anonimizzatore_personale_{datetime.date.today().isoformat()}{'_con_modello' if con_modello else ''}.zip"
destinazione = cartella / nome

ESCLUDI_CARTELLE = {"__pycache__", ".venv", ".git", "modello_scaricamento", "privacy-filter_scaricamento"}
FILE_PRINCIPALI = ["app.py", "documenti.py", "comprimi.py", "aggiornamenti.py", "aggiorna.py", "crea_zip.py",
                   "regole_privacy.py", "scarica_modello.py", "anonimizza.html", "comprimi.html", "aggiornamenti.html",
                   "unisci.py", "pulisci.py", "immagini.py", "spezza_testo.py", "lingue_ocr.py", "salva_pdf.py","unisci.html", "pulisci.html", "immagini.html",
                   "AVVIA.bat", "AVVIA_CON_FINESTRA.bat", "INSTALLA.bat", "AGGIORNA.bat", "CREA_ZIP.bat", "LEGGIMI.txt", "PROGETTO_PER_CLAUDE.md", "crea_bat.py", "liste_personali.json"]
CARTELLE = ["privacy-filter", "tessdata"] + (["modello"] if con_modello else [])

totale = 0
with zipfile.ZipFile(destinazione, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    radice = "Anonimizzatore_personale"
    for f in FILE_PRINCIPALI:
        p = QUI / f
        if p.exists():
            z.write(p, f"{radice}/{f}"); totale += p.stat().st_size
    for c in CARTELLE:
        for dirpath, dirnames, filenames in os.walk(QUI / c):
            dirnames[:] = [d for d in dirnames if d not in ESCLUDI_CARTELLE and "_vecchio" not in d]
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
