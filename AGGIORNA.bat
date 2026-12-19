@echo off
chcp 65001 >nul
rem pushd funziona anche se la cartella e' sul NAS (\\NAS\cartella)
pushd "%~dp0"
rem dal NAS Windows stampa un avviso sui "percorsi UNC": e' innocuo, pushd lo risolve. Pulisco lo schermo.
cls
rem L'ambiente Python sta su QUESTO PC (piu' veloce, anche se il programma e' sul NAS)
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
set "PY=%ANON_VENV%\Scripts\python.exe"
title Aggiornamenti Anonimizzatore personale
echo.
echo  Chiudi prima il programma (pulsante "Chiudi il programma" nella pagina), se e' aperto.
echo.
if not exist "%PY%" (echo  Su questo PC manca l'installazione: lancia prima AVVIA.bat. & pause & popd & exit /b 1)
"%PY%" aggiorna.py
pause
popd
