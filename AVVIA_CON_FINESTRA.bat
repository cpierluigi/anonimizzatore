@echo off
chcp 65001 >nul
rem pushd funziona anche se la cartella e' sul NAS (\\NAS\cartella)
pushd "%~dp0"
rem dal NAS Windows stampa un avviso sui "percorsi UNC": e' innocuo, pushd lo risolve. Pulisco lo schermo.
cls
rem L'ambiente Python sta su QUESTO PC (piu' veloce, anche se il programma e' sul NAS)
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
set "PY=%ANON_VENV%\Scripts\python.exe"
title Anonimizzatore personale: avvio...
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
echo  Versione con finestra (per vedere gli errori). Per chiudere: chiudi questa finestra.
rem una riga sola: cosi' questo file si puo' sostituire durante un aggiornamento
"%PY%" "%CARTELLA%app.py" & pause & popd & exit /b
