@echo off
chcp 65001 >nul
title Anonimizzatore - installazione
echo.
echo  Scarico e installo (o aggiorno) l'Anonimizzatore da GitHub.
echo  Va nella cartella %USERPROFILE%\Anonimizzatore; le tue liste e il modello restano.
echo  La prima volta servono internet e 5-15 minuti.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/cpierluigi/anonimizzatore/main/installa.ps1 | iex"
if errorlevel 1 (
  echo.
  echo  Qualcosa non e' andato: controlla la connessione a internet e riprova.
)
echo.
pause
