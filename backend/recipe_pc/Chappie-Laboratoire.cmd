@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\installe" (
  echo Installe d'abord le paquet Windows avec 1-Installer-hors-ligne.cmd.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -X utf8 laboratoire.py
if errorlevel 1 echo Exercice interrompu. Ne pas enregistrer de reussite.
pause
