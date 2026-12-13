@echo off
rem Abre o REMUSIC Desktop (limpa ELECTRON_RUN_AS_NODE do ambiente)
set "ELECTRON_RUN_AS_NODE="
start "" "%~dp0REMUSIC\REMUSIC.exe"
