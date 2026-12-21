@echo off
cd /d "%~dp0"
py -3.11 demarrer.py --android-usb --identity
if errorlevel 1 pause
