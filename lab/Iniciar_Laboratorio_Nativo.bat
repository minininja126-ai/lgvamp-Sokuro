@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0Iniciar_Laboratorio_Nativo.ps1"
pause
