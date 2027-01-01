@echo off
chcp 65001 > nul
title Tela × ComfyUI 动态壁纸扩展包 — 一键全量质检（模型·插件·环境）

set "SCRIPT=%~dp0scripts\setup_and_pull.py"
set "PY="
set "COMFY_ARG="

if not "%~1"=="" (
    if exist "%~1\python_embeded\python.exe" set "PY=%~1\python_embeded\python.exe"
    if exist "%~1\..\python_embeded\python.exe" set "PY=%~1\..\python_embeded\python.exe"
    set "COMFY_ARG=--comfy-dir ""%~1"""
)

if "%PY%"=="" if exist "%~dp0..\python_embeded\python.exe" set "PY=%~dp0..\python_embeded\python.exe"
if "%PY%"=="" if exist "%~dp0..\..\python_embeded\python.exe" set "PY=%~dp0..\..\python_embeded\python.exe"
if "%PY%"=="" if exist "%~dp0python_embeded\python.exe" set "PY=%~dp0python_embeded\python.exe"
if "%PY%"=="" (
    where python >nul 2>nul && set "PY=python"
)

if "%PY%"=="" (
    echo [提示] 未在系统 PATH 找到 Python。
    echo 请把你的 ComfyUI 整合包文件夹（包含 python_embeded 或 ComfyUI 的目录）直接拖到本窗口后按回车：
    set /p "USER_DIR="
    set "USER_DIR=%USER_DIR:"=%"
    if exist "%USER_DIR%\python_embeded\python.exe" set "PY=%USER_DIR%\python_embeded\python.exe"
    if exist "%USER_DIR%\..\python_embeded\python.exe" set "PY=%USER_DIR%\..\python_embeded\python.exe"
    if not "%USER_DIR%"=="" set "COMFY_ARG=--comfy-dir ""%USER_DIR%"""
)

if "%PY%"=="" (
    echo [错误] 仍未找到 Python 环境，请先安装 Python 3.10+ 或直接把 ComfyUI 文件夹拖到本 bat 图标上运行。
    pause
    exit /b 1
)

"%PY%" "%SCRIPT%" --check-interactive %COMFY_ARG%
echo.
pause
