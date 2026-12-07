@echo off
cd /d "%~dp0"
py -3.12 -m venv .venv || goto erro
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto erro
.venv\Scripts\python.exe server.py
pause
exit /b
:erro
echo Verifique se Python 3.12 esta instalado e se ha acesso a internet.
pause
