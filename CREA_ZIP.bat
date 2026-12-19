@echo off
chcp 65001 >nul
pushd "%~dp0"
echo.
echo  Crea uno zip con il minimo indispensabile per spostare il programma.
echo.
echo   1 = SENZA modello: circa 20 MB. Sul nuovo PC il modello si riscarica (serve internet).
echo   2 = CON modello: circa 2,7 GB. Funziona anche su un PC senza internet.
echo.
choice /c 12 /n /m "  Scegli 1 o 2: "
set "PYZ=python"
if exist "%LOCALAPPDATA%\Anonimizzatore_personale\venv\Scripts\python.exe" set "PYZ=%LOCALAPPDATA%\Anonimizzatore_personale\venv\Scripts\python.exe"
if errorlevel 2 ("%PYZ%" crea_zip.py con_modello) else ("%PYZ%" crea_zip.py)
pause
popd
