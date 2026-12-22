"""Prova tutto il programma con documenti inventati: motore, server e pagine nel browser.

Uso:  PROVA_TUTTO.bat   (oppure: python test/prova_tutto.py [nome di un test])
Lavora in cartelle temporanee, che cancella alla fine, e su una porta libera: il programma aperto, le liste e le
bozze vere non vengono toccati. Servono Chrome o Edge per le prove delle pagine. Non prova il modello di IA.
Codice di uscita: 0 = tutto bene, 1 = qualcosa non va.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

QUI = Path(__file__).resolve().parent


class Esito(unittest.TextTestResult):
    def getDescription(self, test):
        if not hasattr(test, "_testMethodName"):             # errore nella preparazione o nella pulizia finale
            return str(test)
        return f"{type(test).__name__}: {test._testMethodName.removeprefix('test_').replace('_', ' ')}"


def main():
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(QUI), str(QUI.parent)]
    for flusso in (sys.stdout, sys.stderr):
        flusso.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    # prima di cambiare LOCALAPPDATA: il browser puo' essere installato li'
    import browser
    with tempfile.TemporaryDirectory(prefix="anonimizzatore_test_", ignore_cleanup_errors=True) as dati:
        os.environ["LOCALAPPDATA"] = dati
        carica = unittest.defaultTestLoader
        prove = carica.loadTestsFromNames(sys.argv[1:]) if len(sys.argv) > 1 else carica.discover(str(QUI), "test_*.py")
        r = unittest.TextTestRunner(stream=sys.stdout, verbosity=2, resultclass=Esito).run(prove)
    if not browser.trova():
        print("\n⚠ Chrome o Edge non trovati: le pagine NON sono state provate.")
    print(f"\n{'✅ TUTTO BENE' if r.wasSuccessful() else '❌ QUALCOSA NON VA'}: {r.testsRun} prove in {time.time() - t0:.0f} secondi"
          + (f", {len(r.skipped)} saltate" if r.skipped else "") + ".")
    return 0 if r.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
