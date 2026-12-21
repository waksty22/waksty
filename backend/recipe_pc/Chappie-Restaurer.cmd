@echo off
cd /d "%~dp0"
py -3.11 demarrer.py --restaurer
if errorlevel 1 pause
