@echo off
chcp 65001 >nul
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
echo [提示] 未在系统 PATH 找到可用的 Python 3.10+（已自动跳过微软商店占位假 Python）。
echo 请把你的 ComfyUI 整合包文件夹（内含 python_embeded 或 python 目录）直接拖到本窗口后按回车：
echo （也可以直接把 python.exe 拖进来）
echo.
set "USER_DIR="
set /p "USER_DIR=ComfyUI 文件夹路径: "
if not defined USER_DIR goto :err_no_py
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
echo [错误] 仍未找到可用的 Python 3.10+ 环境！
echo 解决方法（二选一）：
echo   1. 把你的 ComfyUI 整合包根目录（含 python_embeded 或 python 文件夹）直接拖到本 .bat 图标上运行；
echo   2. 或把整个 TelaWallpaperPack 文件夹放进 ComfyUI 整合包目录后再双击运行。
echo.
pause
exit /b 1

:err_missing_script
echo [错误] 找不到核心脚本：!SCRIPT!
echo 请务必先把压缩包【完整解压】到本地文件夹后再双击运行，不要在压缩包预览窗口里直接双击！
echo.
pause
exit /b 1

:run_script
echo [启动] Python: !PY!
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
if not "!EXIT_CODE!"=="0" echo [提示] 脚本退出码: !EXIT_CODE!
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
