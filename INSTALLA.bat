@echo off
chcp 65001 >nul
rem pushd funziona anche se la cartella e' sul NAS (\\NAS\cartella)
pushd "%~dp0"
rem dal NAS Windows stampa un avviso sui "percorsi UNC": e' innocuo, pushd lo risolve. Pulisco lo schermo.
cls
rem L'ambiente Python sta su QUESTO PC (piu' veloce, anche se il programma e' sul NAS)
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
set "PY=%ANON_VENV%\Scripts\python.exe"
echo.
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
