@echo off
chcp 65001 > nul
title Tela × ComfyUI 3s 零虚化真循环壁纸 — 一键配置与拉取模型

set "SCRIPT=%~dp0scripts\setup_and_pull.py"
set "PY="
set "EXTRA_ARGS=%*"

if not "%~1"=="" (
    if exist "%~1\python_embeded\python.exe" (
        set "PY=%~1\python_embeded\python.exe"
        set "EXTRA_ARGS=--comfy-dir ""%~1"""
    ) else if exist "%~1\..\python_embeded\python.exe" (
        set "PY=%~1\..\python_embeded\python.exe"
        set "EXTRA_ARGS=--comfy-dir ""%~1"""
    )
)

if "%PY%"=="" if exist "%~dp0..\python_embeded\python.exe" set "PY=%~dp0..\python_embeded\python.exe"
if "%PY%"=="" if exist "%~dp0..\..\python_embeded\python.exe" set "PY=%~dp0..\..\python_embeded\python.exe"
if "%PY%"=="" if exist "%~dp0python_embeded\python.exe" set "PY=%~dp0python_embeded\python.exe"
if "%PY%"=="" (
    where python >nul 2>nul && set "PY=python"
)

if "%PY%"=="" (
    echo [提示] 未在系统 PATH 找到 Python。
    echo 请把你的 ComfyUI 整合包文件夹拖到本窗口后按回车：
    set /p "USER_DIR="
    set "USER_DIR=%USER_DIR:"=%"
    if exist "%USER_DIR%\python_embeded\python.exe" set "PY=%USER_DIR%\python_embeded\python.exe"
    if exist "%USER_DIR%\..\python_embeded\python.exe" set "PY=%USER_DIR%\..\python_embeded\python.exe"
    if not "%USER_DIR%"=="" set "EXTRA_ARGS=--comfy-dir ""%USER_DIR%"""
)

if "%PY%"=="" (
    echo [错误] 未找到 Python 环境，请先安装 Python 3.10+ 或使用 ComfyUI 内置 python_embeded 运行。
    pause
    exit /b 1
)

"%PY%" "%SCRIPT%" %EXTRA_ARGS%
echo.
pause
