@echo off
setlocal
cd /d "%~dp0"
title ChatLedger

where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py"
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set "PY=python"
  ) else (
    echo Python nahi mila. Pehle python.org se Python install karein, phir is file ko dobara chalain.
    pause
    exit /b 1
  )
)

if not exist ".venv\Scripts\python.exe" (
  echo Pehli dafa setup ho raha hai, thodi der lagegi...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Setup mein masla aaya. Upar wala error screenshot bhej dein.
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo Zaroori files install nahi ho sakin. Internet check karke dobara chalain.
  pause
  exit /b 1
)

echo ChatLedger khul raha hai...
python main.py
if errorlevel 1 (
  echo App band ho gayi. Upar wala error screenshot bhej dein.
  pause
)
endlocal
