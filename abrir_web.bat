@echo off
cd /d "%~dp0"
if not exist ".venv" (
  echo Instalando dependencias la primera vez...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
streamlit run app\app.py
pause
