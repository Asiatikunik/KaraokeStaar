@echo off
rem Double-clic : convertit toutes les chansons du dossier d'entree (config/local.toml)
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
"%~dp0.venv\Scripts\karaoke.exe" run
echo.
pause
