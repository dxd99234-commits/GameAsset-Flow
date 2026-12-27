@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
set "REPO_ROOT=%SCRIPT_DIR%..\.."
set "PYTHON_EXE=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"
set "STUDIO_SCRIPT=%SCRIPT_DIR%prop3d_studio.py"

echo ============================================================
echo   3D 道具自动生产工作台（零 ComfyUI · 100%% 本地离线）
echo   Hunyuan3D-2.1 (几何+6视角PBR) x Blender 4.2 多档LOD x Qwen3.5-9B
echo   访问地址: http://127.0.0.1:8095
echo ============================================================
echo.

"%PYTHON_EXE%" -u "%STUDIO_SCRIPT%" --host 127.0.0.1 --port 8095 --open-browser

pause
endlocal
