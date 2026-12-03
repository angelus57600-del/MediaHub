@echo off
title MediaHub
cd /d "%~dp0"
set "PY="
where pythonw >nul 2>&1 && set "PY=pythonw"
if not defined PY where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY goto NOPYTHON
%PY% -c "import PySide6" >nul 2>&1
if errorlevel 1 (
  echo   Premiere utilisation : installation de la bibliotheque graphique.
  %PY% -m pip install PySide6
)
start "" %PY% "%~dp0MediaHub.pyw"
exit /b
:NOPYTHON
echo   Python n'est pas installe. Utilisez plutot Installer-MediaHub.bat
pause
start "" https://www.python.org/downloads/windows/
