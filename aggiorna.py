"""Aggiorna i componenti dell'Anonimizzatore personale, chiedendo conferma uno per uno.
Si lancia con AGGIORNA.bat, a programma CHIUSO. Le versioni vecchie del codice e del
modello non vengono cancellate: vengono rinominate con la data, cosi' puoi tornare indietro."""
import datetime
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import aggiornamenti

QUI = Path(__file__).resolve().parent
OGGI = datetime.date.today().isoformat()


def chiedi(domanda):
    return input(f"  {domanda} (s/n) ").strip().lower().startswith("s")


def pip(*argomenti):
    return subprocess.call([sys.executable, "-m", "pip", "install", *argomenti]) == 0


def aggiorna_privacy_filter():
    print("  Scarico il codice da GitHub...")
    req = urllib.request.Request("https://github.com/openai/privacy-filter/archive/refs/heads/main.zip",
                                 headers={"User-Agent": "anonimizzatore-locale"})
    dati = urllib.request.urlopen(req, timeout=120).read()
    tmp = QUI / "privacy-filter_scaricamento"
    shutil.rmtree(tmp, ignore_errors=True)
    zipfile.ZipFile(io.BytesIO(dati)).extractall(tmp)
    nuovo = next(tmp.iterdir())
    vecchio = QUI / f"privacy-filter_vecchio_{OGGI}"
    (QUI / "privacy-filter").rename(vecchio)
    shutil.move(str(nuovo), str(QUI / "privacy-filter"))
    shutil.rmtree(tmp, ignore_errors=True)
    if pip(str(QUI / "privacy-filter")):
        print(f"  Fatto. La versione precedente e' in {vecchio.name}")
    else:
        print("  Installazione fallita: rimetto la versione precedente.")
        shutil.rmtree(QUI / "privacy-filter", ignore_errors=True)
        vecchio.rename(QUI / "privacy-filter")


def aggiorna_modello():
    from huggingface_hub import snapshot_download
    print("  Scarico il modello nuovo (2,7 GB)...")
    tmp = QUI / "modello_scaricamento"
    snapshot_download(repo_id="openai/privacy-filter", local_dir=str(tmp), allow_patterns=["original/*"])
    vecchio = QUI / f"modello_vecchio_{OGGI}"
    (QUI / "modello").rename(vecchio)
    shutil.move(str(tmp / "original"), str(QUI / "modello"))
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"  Fatto. Il modello precedente e' in {vecchio.name} (cancellalo tu quando hai provato il nuovo).")


def main():
    print("\n  Controllo le versioni (serve internet)...\n")
    risultati = aggiornamenti.controlla()
    for r in risultati:
        print(f"  [{r['stato']:<12}] {r['nome']}: installata {r['installata']} · ultima {r['ultima']}\n                 {r['nota']}")
        if r.get("programma"):
            for nota in r.get("novita", []):
                print("    -", nota)
            if r.get("stato") == "aggiornabile":
                print("  Per il programma usa SCARICA_E_INSTALLA.bat sulla normale copia locale.")
            print("  Dettagli: https://github.com/cpierluigi/anonimizzatore/commits/main/")
    print()
    fatti = 0
    for r in risultati:
        n = r["nome"]
        if r["stato"] == "aggiornabile":
            if n.startswith("Modello") and chiedi("Aggiornare il MODELLO (2,7 GB)?"):
                aggiorna_modello(); fatti += 1
            elif n.startswith("OpenAI") and chiedi("Aggiornare il codice di OpenAI Privacy Filter?"):
                aggiorna_privacy_filter(); fatti += 1
            elif n.startswith("PyTorch") and chiedi("Aggiornare PyTorch?"):
                pip("--upgrade", "torch", "--index-url", "https://download.pytorch.org/whl/cpu"); fatti += 1
            elif n.startswith("python-docx") and chiedi("Aggiornare python-docx?"):
                pip("--upgrade", "python-docx"); fatti += 1
        elif r["stato"] == "bloccata":
            print(f"  ⚠ {r['nota']}")
            if chiedi("Vuoi aggiornare lo stesso PyMuPDF? (SCONSIGLIATO)"):
                pip("--upgrade", "pymupdf"); fatti += 1
                print(f"  Per tornare indietro: AVVIA.bat rimette da solo la {aggiornamenti.PYMUPDF_SICURA}.")
                print("  (Per tenerla davvero dovresti cambiare la riga in AVVIA.bat.)")
    print(f"\n  Finito: {fatti} aggiornamenti fatti." if fatti else "\n  Nessun componente modificato.")
    print("  Dopo un aggiornamento, prova il programma con un documento inventato prima di usarlo sul serio.")


if __name__ == "__main__":
    main()
