@echo off
chcp 65001 >nul
title Anonimizzatore - disinstallazione
rem Toglie il programma che sta in QUESTA cartella, l'ambiente Python, il modello e l'icona sul Desktop e nel menu Start.
rem Prima di cancellare mostra l'elenco e chiede di scrivere SI.
set "ANONIMIZZATORE_CARTELLA=%~dp0"
if "%ANONIMIZZATORE_CARTELLA:~-1%"=="\" set "ANONIMIZZATORE_CARTELLA=%ANONIMIZZATORE_CARTELLA:~0,-1%"
set "COPIA=%TEMP%\anonimizzatore_disinstalla.ps1"
if exist "%~dp0disinstalla.ps1" (copy /y "%~dp0disinstalla.ps1" "%COPIA%" >nul) else (
  powershell -NoProfile -Command "irm https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/disinstalla.ps1 -OutFile '%COPIA%'"
)
cd /d "%USERPROFILE%"
rem (goto) chiude subito questo file .bat: cosi' la sua cartella si puo' cancellare
(goto) 2>nul & powershell -NoProfile -ExecutionPolicy Bypass -File "%COPIA%" & del "%COPIA%" 2>nul & pause
