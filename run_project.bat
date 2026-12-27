@echo off
title Beauty Matters Project

echo Checking project folder...
if not exist app.py (
    echo ERROR: app.py not found.
    echo Put this file next to app.py.
    pause
    exit
)

if not exist requirements.txt (
    echo ERROR: requirements.txt not found.
    pause
    exit
)

echo Creating virtual environment if needed...
if not exist .venv (
    python -m venv .venv
)

echo Activating virtual environment...
call .venv\Scripts\activate.bat

echo Installing requirements...
python -m pip install -r requirements.txt

if not exist .env (
    echo ERROR: Copy .env.example to .env and fill in your local settings first.
    pause
    exit /b 1
)

echo Setting up database...
python database.py
if errorlevel 1 (
    pause
    exit /b 1
)

echo Starting Beauty Matters...
python app.py

pause