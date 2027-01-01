@echo off
setlocal EnableExtensions EnableDelayedExpansion
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
title Tela x ComfyUI Wallpaper - Health Check

set "BASE_DIR=%~dp0"
if "!BASE_DIR:~-1!"=="\" set "BASE_DIR=!BASE_DIR:~0,-1!"
set "SCRIPT=!BASE_DIR!\scripts\setup_and_pull.py"
set "PY="
set "COMFY_DIR="
set "CLI_MODE="

if not exist "!SCRIPT!" goto :err_missing_script

set "FIRST_ARG=%~1"
if not defined FIRST_ARG goto :scan_relative
if "!FIRST_ARG:~0,1!"=="-" (
    set "CLI_MODE=1"
    goto :scan_relative
)
set "COMFY_DIR=%~1"
if "!COMFY_DIR:~-1!"=="\" set "COMFY_DIR=!COMFY_DIR:~0,-1!"
call :scan_dir_for_py "!COMFY_DIR!"
if defined PY goto :run_script

:scan_relative
call :try_python "!BASE_DIR!\..\python_embeded\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\..\..\python_embeded\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\python_embeded\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\..\python\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\..\..\python\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\python\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\..\venv\Scripts\python.exe"
if defined PY goto :run_script
call :try_python "!BASE_DIR!\..\..\venv\Scripts\python.exe"
if defined PY goto :run_script

rem 1) Auto-detect running ComfyUI python.exe (zero-click even with no system Python!)
chcp 65001 >nul
for /f "usebackq tokens=1,2 delims=|" %%A in (`powershell -NoProfile -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnADsAWwBDAG8AbgBzAG8AbABlAF0AOgA6AE8AdQB0AHAAdQB0AEUAbgBjAG8AZABpAG4AZwA9AFsAUwB5AHMAdABlAG0ALgBUAGUAeAB0AC4ARQBuAGMAbwBkAGkAbgBnAF0AOgA6AFUAVABGADgAOwBHAGUAdAAtAEMAaQBtAEkAbgBzAHQAYQBuAGMAZQAgAFcAaQBuADMAMgBfAFAAcgBvAGMAZQBzAHMAIAAtAEYAaQBsAHQAZQByACAAIgBOAGEAbQBlAD0AJwBwAHkAdABoAG8AbgAuAGUAeABlACcAIgAgAHwAIABXAGgAZQByAGUALQBPAGIAagBlAGMAdAAgAHsAIAAkAF8ALgBDAG8AbQBtAGEAbgBkAEwAaQBuAGUAIAAtAG0AYQB0AGMAaAAgACcAQwBvAG0AZgB5AFUASQB8AG0AYQBpAG4AXAAuAHAAeQAnACAALQBhAG4AZAAgACQAXwAuAEUAeABlAGMAdQB0AGEAYgBsAGUAUABhAHQAaAAgAC0AYQBuAGQAIAAkAF8ALgBFAHgAZQBjAHUAdABhAGIAbABlAFAAYQB0AGgAIAAtAG4AbwB0AG0AYQB0AGMAaAAgACcAVwBpAG4AZABvAHcAcwBBAHAAcABzACcAIAB9ACAAfAAgAFMAZQBsAGUAYwB0AC0ATwBiAGoAZQBjAHQAIAAtAEYAaQByAHMAdAAgADEAIAB8ACAARgBvAHIARQBhAGMAaAAtAE8AYgBqAGUAYwB0ACAAewAgACQAcAA9ACQAXwAuAEUAeABlAGMAdQB0AGEAYgBsAGUAUABhAHQAaAA7ACAAJABkAD0AKABTAHAAbABpAHQALQBQAGEAdABoACAAKABTAHAAbABpAHQALQBQAGEAdABoACAAJABwACAALQBQAGEAcgBlAG4AdAApACAALQBQAGEAcgBlAG4AdAApADsAIABpAGYAKABUAGUAcwB0AC0AUABhAHQAaAAgACgASgBvAGkAbgAtAFAAYQB0AGgAIAAkAGQAIAAnAEMAbwBtAGYAeQBVAEkAXABtAGEAaQBuAC4AcAB5ACcAKQApAHsAJABjAD0ASgBvAGkAbgAtAFAAYQB0AGgAIAAkAGQAIAAnAEMAbwBtAGYAeQBVAEkAJwB9AGUAbABzAGUAewAkAGMAPQAkAGQAfQA7ACAAVwByAGkAdABlAC0ATwB1AHQAcAB1AHQAIAAoACQAcAAgACsAIAAnAHwAJwAgACsAIAAkAGMAKQAgAH0A 2^>nul`) do (
    if not defined PY call :try_python "%%A"
    if defined PY if not defined COMFY_DIR set "COMFY_DIR=%%B"
)
if defined PY goto :run_script

rem 2) Scan system Python in PATH (skip Microsoft Store WindowsApps fake stub)
for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PY call :try_python "%%P"
)
if defined PY goto :run_script

for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do (
    if not defined PY call :try_python "%%P"
)
if defined PY goto :run_script

:ask_user_dir
echo.
echo ========================================================================
echo  [INFO] No system Python 3.10+ found in PATH (WindowsApps stub skipped).
echo  [TIP]  Please select your ComfyUI folder (containing python_embeded
echo         or python) in the popup window, OR drag it here and press Enter.
echo ========================================================================
echo.
set "USER_DIR="
for /f "usebackq delims=" %%D in (`powershell -NoProfile -STA -EncodedCommand JABFAHIAcgBvAHIAQQBjAHQAaQBvAG4AUAByAGUAZgBlAHIAZQBuAGMAZQA9ACcAUwBpAGwAZQBuAHQAbAB5AEMAbwBuAHQAaQBuAHUAZQAnADsAWwBDAG8AbgBzAG8AbABlAF0AOgA6AE8AdQB0AHAAdQB0AEUAbgBjAG8AZABpAG4AZwA9AFsAUwB5AHMAdABlAG0ALgBUAGUAeAB0AC4ARQBuAGMAbwBkAGkAbgBnAF0AOgA6AFUAVABGADgAOwBBAGQAZAAtAFQAeQBwAGUAIAAtAEEAcwBzAGUAbQBiAGwAeQBOAGEAbQBlACAAUwB5AHMAdABlAG0ALgBXAGkAbgBkAG8AdwBzAC4ARgBvAHIAbQBzADsAJABmAD0ATgBlAHcALQBPAGIAagBlAGMAdAAgAFMAeQBzAHQAZQBtAC4AVwBpAG4AZABvAHcAcwAuAEYAbwByAG0AcwAuAEYAbwBsAGQAZQByAEIAcgBvAHcAcwBlAHIARABpAGEAbABvAGcAOwAkAGYALgBEAGUAcwBjAHIAaQBwAHQAaQBvAG4APQAnAFMAZQBsAGUAYwB0ACAAeQBvAHUAcgAgAEMAbwBtAGYAeQBVAEkAIAByAG8AbwB0ACAAZgBvAGwAZABlAHIAIAAoAGMAbwBuAHQAYQBpAG4AaQBuAGcAIABwAHkAdABoAG8AbgBfAGUAbQBiAGUAZABlAGQAIABvAHIAIABwAHkAdABoAG8AbgApACcAOwBpAGYAKAAkAGYALgBTAGgAbwB3AEQAaQBhAGwAbwBnACgAKQAgAC0AZQBxACAAJwBPAEsAJwApAHsAIABXAHIAaQB0AGUALQBPAHUAdABwAHUAdAAgACQAZgAuAFMAZQBsAGUAYwB0AGUAZABQAGEAdABoACAAfQA= 2^>nul`) do (
    set "USER_DIR=%%D"
)
if defined USER_DIR goto :use_user_dir
echo Drag and drop your ComfyUI folder here and press Enter (or python.exe):
set /p "USER_DIR=ComfyUI folder: "
if not defined USER_DIR goto :err_no_py

:use_user_dir
set USER_DIR=!USER_DIR:"=!
if not defined USER_DIR goto :err_no_py
:trim_user_dir
if "!USER_DIR:~-1!"==" " set "USER_DIR=!USER_DIR:~0,-1!" & goto :trim_user_dir
if "!USER_DIR:~-1!"=="\" set "USER_DIR=!USER_DIR:~0,-1!" & goto :trim_user_dir

call :try_python "!USER_DIR!"
if defined PY goto :run_script
set "COMFY_DIR=!USER_DIR!"
call :scan_dir_for_py "!USER_DIR!"
if defined PY goto :run_script

:err_no_py
echo.
echo [ERROR] Could not find Python 3.10+ in the selected folder!
echo How to fix (choose any one):
echo   1. Start ComfyUI first, then double-click this .bat (auto-detected!).
echo   2. Drag your ComfyUI root folder (with python_embeded or python) onto this .bat.
echo   3. Put TelaWallpaperPack inside your ComfyUI root folder and double-click.
echo.
pause
exit /b 1

:err_missing_script
echo [ERROR] Missing script: !SCRIPT!
echo Please EXTRACT the entire .zip archive first! Do NOT run inside ZIP preview.
echo.
pause
exit /b 1

:run_script
chcp 65001 >nul
echo [OK] Python: !PY!
if defined CLI_MODE goto :run_cli
if defined COMFY_DIR goto :run_with_dir
"!PY!" -u "!SCRIPT!" --check-interactive
goto :after_run
:run_with_dir
"!PY!" -u "!SCRIPT!" --check-interactive --comfy-dir "!COMFY_DIR!"
goto :after_run
:run_cli
"!PY!" -u "!SCRIPT!" %*
:after_run
set "EXIT_CODE=!ERRORLEVEL!"
echo.
if not "!EXIT_CODE!"=="0" echo [INFO] Script exited with code: !EXIT_CODE!
pause
exit /b !EXIT_CODE!

:scan_dir_for_py
set "D=%~1"
if not defined D exit /b 0
call :try_python "!D!\python_embeded\python.exe"
if defined PY exit /b 0
call :try_python "!D!\..\python_embeded\python.exe"
if defined PY exit /b 0
call :try_python "!D!\python\python.exe"
if defined PY exit /b 0
call :try_python "!D!\..\python\python.exe"
if defined PY exit /b 0
call :try_python "!D!\venv\Scripts\python.exe"
if defined PY exit /b 0
call :try_python "!D!\..\venv\Scripts\python.exe"
exit /b 0

:try_python
set "CAND=%~1"
if not defined CAND exit /b 0
if not exist "!CAND!" exit /b 0
if exist "!CAND!\*" exit /b 0
echo(!CAND!| findstr /i "WindowsApps" >nul && exit /b 0
"!CAND!" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=!CAND!"
exit /b 0
