@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
for %%v in (3.13 3.12 3.14 3.11) do if not defined PY (
  py -%%v -c "import sys" >nul 2>nul && set "PY=py -%%v"
)
if defined PY goto run
python -c "import sys;sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,14) else 1)" >nul 2>nul && set "PY=python"
if defined PY goto run
for %%d in (313 312 314 311) do if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%d\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python%%d\python.exe"
if defined PY goto run
echo.
echo   Python 3.11 - 3.14 is required. / Xu yao xian an zhuang Python.
echo   Install Python 3.13 (64-bit) from the page that opens, then double-click this file again.
echo.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1
:run
%PY% app\launch.py
if errorlevel 1 pause
