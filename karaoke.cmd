@echo off
rem Lanceur : karaoke run | apercu | modeles | verifier  (voir docs\UTILISATION.md)
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
"%~dp0.venv\Scripts\karaoke.exe" %*
