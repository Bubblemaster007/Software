@echo off
"%~dp0.venv\Scripts\python.exe" "%~dp0examples\open_demo.py"
if errorlevel 1 pause
