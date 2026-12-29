@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PY="

if defined SMART_MICROBREAK_PYTHON if exist "%SMART_MICROBREAK_PYTHON%" set "PY=%SMART_MICROBREAK_PYTHON%"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" set "PY=%CONDA_PREFIX%\python.exe"
if not defined PY if exist "%USERPROFILE%\.conda\environments.txt" (
  for /f "usebackq delims=" %%E in ("%USERPROFILE%\.conda\environments.txt") do (
    if not defined PY if exist "%%~E\python.exe" set "PY=%%~E\python.exe"
  )
)
if not defined PY if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"

if not defined PY (
  where py >nul 2>nul && (
    py -3 "%~dp0hook_handler.py" %*
    exit /b %ERRORLEVEL%
  )
  echo {}
  exit /b 0
)

"%PY%" "%~dp0hook_handler.py" %*
exit /b %ERRORLEVEL%
