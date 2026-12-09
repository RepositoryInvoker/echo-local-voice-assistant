@echo off
cd /d "%~dp0"
set ECHO_TTS_THREADS=6
set ECHO_TTS_LOW_PRIORITY=1
set ECHO_TTS_FADE_MS=250
start "" "%~dp0venv\Scripts\pythonw.exe" "%~dp0echo_desktop.py"
