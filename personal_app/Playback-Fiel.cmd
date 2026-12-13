@echo off
rem Extrai o playback instrumental fiel de uma musica real usando Demucs.
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0Playback-Fiel.ps1"
echo.
pause
