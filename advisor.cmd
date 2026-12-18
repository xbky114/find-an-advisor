@echo off
setlocal DisableDelayedExpansion
set "PY="
set "REC_PY="

if defined FAA_PYTHON if exist "%FAA_PYTHON%" if not exist "%FAA_PYTHON%\" set "PY=%FAA_PYTHON%"
if defined PY goto :launch

if exist "%~dp0.python" for /f "usebackq delims=" %%P in ("%~dp0.python") do if not defined REC_PY set "REC_PY=%%P"
if defined REC_PY if exist "%REC_PY%" if not exist "%REC_PY%\" set "PY=%REC_PY%"
if defined PY goto :launch

if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if defined PY goto :launch

if defined VIRTUAL_ENV if exist "%VIRTUAL_ENV%\Scripts\python.exe" set "PY=%VIRTUAL_ENV%\Scripts\python.exe"
if defined PY goto :launch

if defined CONDA_PREFIX if exist "%CONDA_PREFIX%\python.exe" set "PY=%CONDA_PREFIX%\python.exe"
if defined PY goto :launch

echo Python interpreter not found. Set FAA_PYTHON to the full path of python.exe, or run install.py in your Python environment. 1>&2
if "%~1"=="" pause
exit /b 1

:launch
for %%P in ("%PY%") do set "PATH=%%~dpP;%%~dpPScripts;%%~dpPLibrary\bin;%PATH%"
"%PY%" "%~dp0run.py" %*
exit /b %errorlevel%
