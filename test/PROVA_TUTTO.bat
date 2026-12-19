@echo off
chcp 65001 >nul
pushd "%~dp0.."
cls
if not defined ANON_VENV set "ANON_VENV=%LOCALAPPDATA%\Anonimizzatore_personale\venv"
title Prova tutto l'Anonimizzatore
echo.
echo  Provo tutto il programma con documenti inventati: circa un minuto.
echo.
"%ANON_VENV%\Scripts\python.exe" -B test\prova_tutto.py
echo.
if not "%1"=="senza_pausa" pause
popd
