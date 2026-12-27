@echo off
chcp 65001 >nul
setlocal

if "%~1"=="" (
    echo 用法:
    echo   run_prop2d_to_3d_hy3d.bat "输入2D道具PNG路径" [道具名称] [输出根目录]
    echo.
    echo 示例:
    echo   run_prop2d_to_3d_hy3d.bat ".\examples\outputs\props\common\PROP_KEY_001_v01.png" PROP_KEY_001
    echo.
    echo 可通过环境变量 GAMEASSET_3D_ROOT 指定 3D_Tools 目录。
    exit /b 1
)

set "INPUT_PNG=%~1"
set "PROP_NAME=%~2"
if "%PROP_NAME%"=="" set "PROP_NAME=%~n1"

set "SCRIPT_DIR=%~dp0"
set "REPO_ROOT=%SCRIPT_DIR%..\.."

set "OUT_ROOT=%~3"
if "%OUT_ROOT%"=="" set "OUT_ROOT=%REPO_ROOT%\outputs\prop3d_runs"
set "OUT_DIR=%OUT_ROOT%\%PROP_NAME%"

set "PYTHON_EXE=%REPO_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"
set "SCRIPT=%SCRIPT_DIR%prop2d_to_3d_hy3d.py"

echo [3D Prop Pipeline] Input : %INPUT_PNG%
echo [3D Prop Pipeline] Name  : %PROP_NAME%
echo [3D Prop Pipeline] Output: %OUT_DIR%
echo [3D Prop Pipeline] LODs  : 16000,6000,2500,1000
echo.

"%PYTHON_EXE%" -u "%SCRIPT%" ^
  --image "%INPUT_PNG%" ^
  --out-dir "%OUT_DIR%" ^
  --name "%PROP_NAME%" ^
  --max-tris 16000 ^
  --lods "16000,6000,2500,1000"

endlocal
