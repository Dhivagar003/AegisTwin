@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>nul
if errorlevel 1 (
 python -m venv .venv
) else (
 py -3 -m venv .venv
)
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -c "import fastapi,uvicorn,reportlab" >nul 2>nul
if errorlevel 1 (
 ".venv\Scripts\python.exe" -m pip install -r requirements.txt
 if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" start.py --windows %*
pause
exit /b
:fail
echo Check Python 3.12 and internet access for first-time installation.
pause
